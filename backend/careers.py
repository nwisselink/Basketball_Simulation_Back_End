"""Careers that are open in the API, and the long things they do in the background.

A career lives in its file (data/cbb/careers/<slug>/career.pkl), shared with the Streamlit dashboard.
It is read again whenever that file changed since the last time, so the API never plays on from an
older state than the one on disk. Each career does one thing at a time.
"""
import uuid
from collections import OrderedDict
from threading import Event, Lock, RLock, Thread

from backend.common import NotFound
from basketball_sim.simulation.career import Career, list_careers

MOST_OPEN, MOST_JOBS = 2, 50


class UnknownCareer(NotFound):
    pass


class UnknownJob(NotFound):
    pass


class Busy(RuntimeError):
    pass


class Job:
    """Something slow. It runs in a thread, and the page asks how it is going."""

    def __init__(self, label, slug, work):
        self.id, self.label, self.slug = uuid.uuid4().hex, label, slug
        self.progress, self.watch = None, None  # 0 to 1 if anybody knows, or a function that says it
        self.result = self.error = None
        self.finished = Event()
        Thread(target=self._run, args=(work,), daemon=True).start()

    def _run(self, work):
        try:
            self.result = work(self)
        except (ValueError, RuntimeError, FileExistsError, NotFound) as e:
            self.error = str(e)
        except Exception:
            self.error = "Something went wrong in the simulation. The career is as it was when it was last saved."
            raise  # into the server's log
        finally:
            self.finished.set()

    def view(self, wait=0.0):
        self.finished.wait(wait)
        done = self.finished.is_set()
        progress = self.watch() if self.watch and not done else self.progress
        return {"job": self.id, "label": self.label, "progress": progress, "done": done,
                "error": self.error if done else None, "result": self.result if done else None}


class _Open:
    def __init__(self, path):
        self.path, self.lock, self.lab = path, RLock(), None
        self.career = self.stamp = None

    def disk(self):
        s = self.path.stat()
        return s.st_mtime_ns, s.st_size

    def fresh(self):
        stamp = self.disk()
        if self.career is None or stamp != self.stamp:
            self.career, self.stamp, self.lab = Career.load(self.path), stamp, None
        return self.career


class Careers:
    def __init__(self):
        self._open, self._jobs, self._lock = OrderedDict(), OrderedDict(), Lock()

    def _entry(self, slug):
        path = dict(list_careers()).get(slug)  # only careers that exist, never a path from the address
        if not path:
            raise UnknownCareer(f"There is no career called {slug!r}.")
        with self._lock:
            entry = self._open.get(slug)
            if entry is None or entry.path != path:
                entry = self._open[slug] = _Open(path)
            self._open.move_to_end(slug)
            for old in list(self._open)[:-MOST_OPEN]:
                if old not in self._working():
                    del self._open[old]
            return entry

    def _working(self):
        return {j.slug for j in self._jobs.values() if not j.finished.is_set()}

    def forget(self, slug):
        with self._lock:
            self._open.pop(slug, None)

    # -----------------------
    # Quick things
    # -----------------------
    def running(self, slug):
        """The job this career is busy with, or None."""
        with self._lock:
            return next((j for j in self._jobs.values() if j.slug == slug and not j.finished.is_set()), None)

    def _free(self, slug):
        job = self.running(slug)
        if job:
            raise Busy(f"This career is busy: {job.label}")

    def entry(self, slug, look):
        """look(entry), with the career as it is on disk."""
        self._free(slug)
        entry = self._entry(slug)
        with entry.lock:
            entry.fresh()
            return look(entry)

    def view(self, slug, look):
        """look(career). It may only read."""
        return self.entry(slug, lambda e: look(e.career))

    def change(self, slug, action, save=False):
        """action(career), which saves by itself unless save is set."""
        def act(entry):
            try:
                out = action(entry.career)
                if save:
                    entry.career.save()
                return out
            except (ValueError, RuntimeError, NotFound):
                raise  # refused, nothing changed
            except Exception:
                self.forget(slug)  # back to what is on disk
                raise
            finally:
                entry.stamp = entry.disk()
        return self.entry(slug, act)

    # -----------------------
    # Slow things
    # -----------------------
    def _start(self, label, slug, work):
        with self._lock:
            if slug in self._working():
                raise Busy("This career is busy. Wait until it's done.")
            job = Job(label, slug, work)
            self._jobs[job.id] = job
            for old in [i for i, j in self._jobs.items() if j.finished.is_set()][:-MOST_JOBS]:
                del self._jobs[old]
            return job

    def start(self, slug, label, action):
        """action(career, job) in the background."""
        entry = self._entry(slug)

        def work(job):
            with entry.lock:
                try:
                    out = action(entry.fresh(), job)
                except BaseException:
                    self.forget(slug)  # it may have stopped halfway
                    raise
                entry.stamp = entry.disk()
                return out
        return self._start(label, slug, work)

    def create(self, slug, label, build):
        """build() makes a new career."""
        def work(job):
            self.forget(slug)
            return build()
        return self._start(label, slug, work)

    def job(self, job_id):
        with self._lock:
            if job_id not in self._jobs:
                raise UnknownJob("That job is unknown. The server may have been restarted.")
            return self._jobs[job_id]
