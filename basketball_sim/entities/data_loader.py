from functools import lru_cache
from pathlib import Path
import json
import os

# basketball_sim/entities/data_loader.py -> parents[2] is the project root
BASE_DIR = Path(__file__).resolve().parents[2]
DATA_DIR = BASE_DIR / "data"
CBB_DIR = DATA_DIR / "cbb"


def saves_dir():
    """Where careers, lab data and uploaded names are kept: the environment variable SAVES_DIR, for a server whose own
    files are gone after an update, or else next to the rest of the data."""
    return Path(os.environ.get("SAVES_DIR") or CBB_DIR)


def _read(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


# ---------------------------
# College basketball
# ---------------------------

@lru_cache(maxsize=None)
def load_cbb_names():
    return _read(CBB_DIR / "names.json")


def load_cbb_teams():
    return _read(CBB_DIR / "teams" / "teams.json")["teams"]


def load_cbb_colors():
    """{team id: [primary, secondary]} as hex colors."""
    path = CBB_DIR / "teams" / "colors.json"
    return _read(path)["colors"] if path.exists() else {}


def load_current_success():
    """How good every program really was lately, or {} without the file. See league/success.py."""
    path = CBB_DIR / "teams" / "current_success.json"
    return _read(path) if path.exists() else {}


def load_old_ids():
    """What teams were called before, see league/old_ids.py. {} without the file."""
    path = CBB_DIR / "teams" / "old_ids.json"
    return _read(path) if path.exists() else {}


def load_default_names():
    return _read(CBB_DIR / "league_names" / "default.json")


def load_cbb_aliases():
    return _read(CBB_DIR / "teams" / "aliases.json")


def load_cbb_conferences():
    return {c["id"]: c for c in _read(CBB_DIR / "conferences" / "conferences.json")["conferences"]}


def load_cbb_rules():
    return _read(CBB_DIR / "rules" / "ncaa_rules.json")


def load_cbb_settings():
    return _read(CBB_DIR / "rules" / "sim_settings.json")


def load_ncaa_tournament():
    return _read(CBB_DIR / "postseason" / "ncaa_tournament.json")


def cbb_season_dir(season):
    return CBB_DIR / "seasons" / season


def load_cbb_season(season):
    return _read(cbb_season_dir(season) / "season.json")


def load_cbb_season_conferences(season):
    return _read(cbb_season_dir(season) / "conferences.json")["conferences"]


def write_json(path, obj):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, indent=2, ensure_ascii=False)
        f.write("\n")
