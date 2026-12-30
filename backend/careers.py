"""Careers that are open in the API, and the long things they do in the background.

A career is known by its auth.Key: whose it is, and its name. It is kept in its store (basketball_sim/storage). It is read again
whenever it was saved by something else since the last time, so the API never plays on from an older state than the one there. Each
career does one thing at a time.

Everything saves right away, except playing on in a live game, where every possession would save the whole career again: that waits
for the next stop in the game, for what the coach does next, or SAVE_AFTER seconds.
"""
import logging
import os
import uuid
from collections import OrderedDict
from threading import Event, Lock, RLock, Thread, Timer

from backend.common import NotFound
from basketball_sim import storage
from basketball_sim.simulation.career import Career

MOST_OPEN = int(os.environ.get("MOST_OPEN_CAREERS", 2))  # in memory. The others are read from their store again at every request
MOST_JOBS = 50
MOST_RUNNING = 2  # jobs at the same time, of all careers together: they share one small processor
SAVE_AFTER = 15
log = logging.getLogger("uvicorn.error")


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
        except (ValueError, RuntimeError, FileExistsError, NotFound, storage.Stale) as e:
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
    def __init__(self, store):
        self.store, self.lock, self.lab = store, RLock(), None
        self.career = self.version = None
        self.unsaved = False  # a live game went on since the last save

    def fresh(self):
        version = self.store.version()
        if self.career is None or version != self.version:
            self.career, self.version, self.lab, self.unsaved = Career.load(self.store), version, None, False
        return self.career

    def settle(self):
        """After the career did something: leave nothing half written, and see whether it saved."""
        self.store.rollback()
        version = self.store.version()
        if version != self.version:
            self.version, self.unsaved = version, False

    def save(self):
        self.career.save()
        self.settle()


class Careers:
    def __init__(self):
        self._open, self._jobs, self._lock = OrderedDict(), OrderedDict(), Lock()

    def _entry(self, slug):
        owner, name = slug
        if name not in dict(storage.list_careers(owner)):  # so the address can't lead anywhere else
            raise UnknownCareer(f"There is no career called {name!r}.")
        store = storage.career(name, owner)
        with self._lock:
            entry = self._open.get(slug)
            if entry is None or entry.store != store:
                entry = self._open[slug] = _Open(store)
            self._open.move_to_end(slug)
            for old in list(self._open)[:-MOST_OPEN]:
                if old not in self._working() and not self._open[old].unsaved:
                    del self._open[old]
            return entry

    def _working(self):
        return {j.slug for j in self._jobs.values() if not j.finished.is_set()}

    def forget(self, slug):
        with self._lock:
            entry = self._open.pop(slug, None)
        if entry:
            entry.unsaved = False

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

    def change(self, slug, action):
        """action(career), which saves by itself."""
        def act(entry):
            try:
                return action(entry.career)
            except (ValueError, RuntimeError, NotFound):
                raise  # refused, nothing changed
            except Exception:
                self.forget(slug)  # back to what is on disk
                raise
            finally:
                entry.settle()
        return self.entry(slug, act)

    def step(self, slug, action, wait=False):
        """action(career) in a live game, which doesn't save by itself. With wait, saving can wait while the game goes on."""
        def act(entry):
            try:
                out = action(entry.career)
                live = entry.career.live
                if not wait or not live or live.finished or live.stop_reason:
                    entry.save()
                elif not entry.unsaved:
                    entry.unsaved = True
                    timer = Timer(SAVE_AFTER, self._save, [slug, entry])
                    timer.daemon = True
                    timer.start()
                return out
            except (ValueError, RuntimeError, NotFound):
                raise
            except Exception:
                self.forget(slug)
                raise
        return self.entry(slug, act)

    def _save(self, slug, entry):
        with entry.lock:
            if entry.unsaved:
                try:
                    entry.save()
                except Exception:
                    self.forget(slug)
                    log.exception("Could not save the live game of %s", slug)

    def close(self):
        """The server stops: save what is still waiting."""
        for slug, entry in list(self._open.items()):
            self._save(slug, entry)

    # -----------------------
    # Slow things
    # -----------------------
    def _start(self, label, slug, work, check=None):
        with self._lock:
            if check:
                check()
            if slug in self._working():
                raise Busy("This career is busy. Wait until it's done.")
            if len(self._working()) >= MOST_RUNNING:
                raise Busy("The server is busy with other careers. Try again in a minute.")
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
                    entry.store.rollback()
                    raise
                entry.settle()
                return out
        return self._start(label, slug, work)

    def create(self, slug, label, build, most=0):
        """build() makes a new career. most: how many somebody can have, 0: any number."""
        def check():
            owner, name = slug
            have = set(dict(storage.list_careers(owner))) | {k.slug for k in self._working() if k.owner == owner}
            if most and name not in have and len(have) >= most:
                raise Busy(f"You can have {most} career{'s' if most > 1 else ''}. Delete one before you start another.")

        def work(job):
            self.forget(slug)
            return build()
        return self._start(label, slug, work, check)

    def delete(self, slug):
        """Everything about it, for good."""
        self._free(slug)
        entry = self._entry(slug)
        with entry.lock:
            self.forget(slug)
            entry.store.delete()

    def job(self, job_id, owner):
        with self._lock:
            if job_id not in self._jobs or self._jobs[job_id].slug.owner != owner:
                raise UnknownJob("That job is unknown. The server may have been restarted.")
            return self._jobs[job_id]
