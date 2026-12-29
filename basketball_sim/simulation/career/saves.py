"""Names of careers, and reading their pickles."""
import io
import pickle
import re


def slugify(name):
    slug = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
    if not slug:
        raise ValueError("Career name needs at least one letter or digit.")
    return slug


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


def read_pickle(data):
    """A saved career, also from before the code was split into folders."""
    return _Unpickler(io.BytesIO(data)).load()
