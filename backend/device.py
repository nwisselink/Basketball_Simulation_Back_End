"""Exhibition games on the player's own device: the same Python and data as here, in a zip for Python in the browser
(Pyodide, src/device/ in the front end). Everything in the zip runs on the standard library alone. An experiment so far.
"""
import io
import json
import zipfile
from functools import lru_cache
from pathlib import Path
from types import SimpleNamespace

from backend import games, league
from basketball_sim.entities import data_loader as dl

CODE = ("common", "device", "games", "league", "__init__")
DATA = ("conferences/conferences.json", "league_names/default.json", "rules/ncaa_rules.json", "rules/sim_settings.json",
        "teams/colors.json", "teams/teams.json", f"seasons/{league.SEASON}/conferences.json", f"seasons/{league.SEASON}/rosters/*/*.json")


@lru_cache(maxsize=1)
def bundle():
    """The zip file, as bytes."""
    root, out = Path(__file__).resolve().parents[1], io.BytesIO()
    names = dl.load_default_names()  # the made-up ones, in every file
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for path in [*(root / "backend" / f"{name}.py" for name in CODE), *sorted((root / "basketball_sim").rglob("*.py"))]:
            if path.name == "postgres.py":
                continue  # the browser has no database, and needn't see how ours works
            z.write(path, path.relative_to(root).as_posix())
        for pattern in DATA:
            for path in sorted(dl.CBB_DIR.glob(pattern)):
                data = json.loads(path.read_text("utf-8"))
                if path.name in ("teams.json", "conferences.json") and path.parent.name == path.stem:
                    for x in data[path.stem]:
                        x.update(names[path.stem][x["id"]])
                        x.pop("full_name", None)
                z.writestr(f"data/cbb/{path.relative_to(dl.CBB_DIR).as_posix()}",
                           json.dumps(data, ensure_ascii=False, separators=(",", ":")))
    return out.getvalue()


def play(matchup):
    """One game between two teams without any calls, from JSON to JSON. It is the one POST /api/games plays with the same seed."""
    calls = SimpleNamespace(**dict.fromkeys(("play", "defense", "switching", "coverage")), model_dump=lambda **_: {})
    return json.dumps(games.simulate(SimpleNamespace(**{"neutral": False, **json.loads(matchup)}, home_scheme=calls, away_scheme=calls)))
