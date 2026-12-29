"""Career folders on disk: finding, clearing and reading them."""
import pickle
import re
import time
from pathlib import Path

from basketball_sim.entities import data_loader as dl


def careers_dir():
    return dl.saves_dir() / "careers"


def slugify(name):
    slug = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
    if not slug:
        raise ValueError("Career name needs at least one letter or digit.")
    return slug


def list_careers():
    """[(slug, path to career.pkl)] newest first."""
    folder = careers_dir()
    if not folder.exists():
        return []
    saves = [(p.parent.name, p) for p in folder.glob("*/career.pkl")]
    return sorted(saves, key=lambda x: -x[1].stat().st_mtime)


def _retry(fn, *args, attempts=20):
    """Run fn, retrying on PermissionError (OneDrive / antivirus / indexer locks on Windows)."""
    for attempt in range(attempts):
        try:
            return fn(*args)
        except PermissionError:
            if attempt == attempts - 1:
                raise
            time.sleep(0.05 * (attempt + 1))


def clear_folder(path):
    """Delete everything under path. Files are removed (with retries); folders that
    OneDrive is holding open are left in place empty instead of failing, since an empty
    folder is harmless and gets reused."""
    path = Path(path)
    if not path.exists():
        return
    for f in sorted(path.rglob("*"), key=lambda x: -len(x.parts)):
        if f.is_dir():
            try:
                f.rmdir()
            except OSError:
                pass
        else:
            try:
                f.chmod(0o666)
            except OSError:
                pass
            _retry(f.unlink)
    try:
        path.rmdir()
    except OSError:
        pass


def _add_missing(old, new):
    """Copy settings an older save doesn't have yet, keeping the ones it does."""
    for k, v in new.items():
        if k not in old:
            old[k] = v
        elif isinstance(v, dict) and isinstance(old[k], dict):
            _add_missing(old[k], v)


# Where the classes in older saves live now: {old module: new module, or {name: new module}}
MOVED = {
    "basketball_sim.simulation.career": "basketball_sim.simulation.career.core",
    "basketball_sim.simulation.season": "basketball_sim.simulation.league.season",
    "basketball_sim.simulation.season_recruiting": "basketball_sim.simulation.recruiting.season_recruiting",
    "basketball_sim.simulation.nil": "basketball_sim.simulation.recruiting.nil",
    "basketball_sim.simulation.media": "basketball_sim.simulation.media.media",
    "basketball_sim.simulation.difficulty": "basketball_sim.simulation.coaching.difficulty",
    "basketball_sim.simulation.live_game": "basketball_sim.simulation.coaching.live_game",
}
MOVED_NAMES = {
    ("basketball_sim.engine.game_engine", "DataManager"): "basketball_sim.engine.boxscore",
    ("basketball_sim.engine.game_engine", "_blank_line"): "basketball_sim.engine.boxscore",
}


class _Unpickler(pickle.Unpickler):
    def find_class(self, module, name):
        return super().find_class(MOVED_NAMES.get((module, name), MOVED.get(module, module)), name)


def read_pickle(path):
    """A career.pkl, also from before the code was split into folders."""
    with open(path, "rb") as f:
        return _Unpickler(f).load()
