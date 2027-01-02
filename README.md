# Basketball Simulation: back end
Basketball Simulation with ultimate goal of creating AI agents that own franchises and learn over time how to run a team.

## Quick start

```
pip install -r requirements.txt
python scripts/run_season.py --seasons 3      # batch-sim seasons, stats to data/cbb/stats/
```

The game itself is a React app: careers, single games and the analytics lab. It has its own repository, [Basketball_Simulation_Front_End](https://github.com/nwisselink/Basketball_Simulation_Front_End).
This one has the API it calls:

```
pip install -r backend/requirements.txt
python -m uvicorn backend.main:app               # http://127.0.0.1:8000, API docs at /docs
```

[backend/README.md](backend/README.md) says how to host the API on Render.

Schools and conferences have made-up names by default. Pick another set, or upload your own, under Preferences, when you start a career or in Settings. `name_packs/real_teams.json` has the real schools, conferences and tournaments, ready to upload.

See [data/cbb/README.md](data/cbb/README.md) for the data layout, the stats CSVs and tests.

## Where things are

```
basketball_sim/
├── entities/            players, teams, lineups, data loading
├── engine/              simple, intermediate and advanced game engines, plays (also drawn ones), floor positions, box scores
├── simulation/
│   ├── helpers.py       small functions shared by the folders below
│   ├── league/          schedule, season, tournaments, rosters, stats files
│   ├── recruiting/      recruiting, transfers, NIL, player development, the Pro Basketball Draft
│   ├── media/           polls, ratings, awards, daily column
│   ├── coaching/        live games, scouting, CPU difficulty
│   └── career/          coach mode, one file per topic
├── analytics/           Analytics Lab math; uploads/ reads real or simulated data from files
└── storage/             where careers and leagues are kept: the only code that reads or writes them
backend/                 FastAPI endpoints over the game engines and careers, for the React app
scripts/                 batch sims, building the data files
tests/                   one folder per part
data/                    league data, seasons and careers
```
