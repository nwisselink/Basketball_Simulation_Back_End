# Moving saved data to Supabase Postgres

Status: 2026-12-29. Everything up to the login (phase 4) is built and tested against a local Postgres 17. It hasn't run against the real
Supabase project yet. "Today" and "now" below mean before the move.

Settled: reference data stays in git, the old dashboard is gone, everybody logs in with Supabase Auth, no existing careers have to be kept,
other teams' ball paths are dropped when a season ends, and each user gets one career to start with.

## What is stored today

Only part of the saved data is JSON. The most important file, `career.pkl`, is a Python pickle.

| Data | Where | Format | Size, one season |
|---|---|---|---|
| Whole career, season in progress included | `careers/<slug>/career.pkl` | pickle | 7.5 to 12 MB (2 to 3 MB compressed) |
| Every game's box score and possessions, last 3 seasons | `careers/<slug>/analytics/league.db` | SQLite, compressed rows | 28 MB simple engine, about 55 MB advanced (estimate) |
| Rosters, schedule, results, prestige | `careers/<slug>/seasons/<season>/` | JSON, 365 roster files | 9 MB |
| Stats tables | `careers/<slug>/stats/*.csv` | CSV | 2.7 MB |
| The program's finished seasons | `careers/<slug>/analytics/<season>.json` | JSON | 0.5 MB |
| Uploaded lab datasets | `lab/<slug>/` | JSON and CSV | depends on the upload |
| Uploaded league names | `league_names/<key>.json` | JSON | 0.1 MB |
| Teams, rules, settings, starting rosters | `data/cbb/` | JSON in git | 5 MB, fixed |

Measured by playing one full season with the simple engine. The advanced figure is 9.5 KB a game, from the first 351 games,
times about 5,800 games. Longer runs may differ; `backend/README.md` says up to 70 MB.

## Decisions

1. **Reference data stays in git.** Teams, rules, settings and starting rosters are read-only, are reviewed with the code that
   uses them, and don't grow. Moving them would make every test and batch sim need a database.
2. **The career stays one compressed blob, in Postgres.** Splitting it into tables means rewriting how the simulation holds its
   state, for little gain: it is always loaded and saved whole. What people want to query goes in real tables next to it.
3. **Python talks to Postgres directly** (psycopg 3, plain SQL), not through Supabase's REST API. A save then is one transaction.
4. **One storage interface, two backends.** Files stay the default without `DATABASE_URL`, so tests and batch sims work without
   a database. The API uses Postgres.
5. **Schema changes are SQL files in `basketball_sim/storage/migrations/`**, applied by the server when it starts, all or none. Not the
   Supabase CLI: this way a deploy can't run ahead of its tables, and tests and Supabase get exactly the same ones.
6. **Every career, dataset and names file has an owner** from the first migration (`owner_id`, required). Without a login it is
   `storage.EVERYBODY`, so everybody shares all careers.
7. **One career per user** to start with. The limit is a setting that the API checks when a career is created, not a rule in the
   database, so it can be raised later. It starts with the login: before that it would be one career for
   everybody together. Starting over replaces the old career in one transaction.
8. **Game logs get a compact format**, see below.

## Tables

All in a private schema, `sim`, which is not exposed through Supabase's Data API. Row level security is on, with no policies.
This matters more than usual: loading a pickle can run code, so whoever can write `career_saves` can run code on the server.

| Table | Key | Holds |
|---|---|---|
| `careers` | `id` bigint; unique (`owner_id`, `slug`) | name, team, season, phase, `created_at`, `updated_at` |
| `career_saves` | `career_id` | `revision` bigint, `format`, `data` bytea (compressed pickle) |
| `season_documents` | `career_id`, `season`, `kind` | compressed bytea: rosters (one document, not 365), programs, draft, the offseason reports, and the program's own season with its possessions |
| `league_games` | `career_id`, `season`, `game_index` | home, away, `data` bytea: one game in the compact format |
| `league_seasons` | `career_id`, `season` | `data` bytea: the summaries of `league.db` |
| `player_seasons`, `team_seasons`, `games`, `awards` | `career_id`, `season`, and the player, team, game or award | typed columns, from the `*_COLS` lists in `stats_export.py` |
| `lab_datasets`, `lab_files` | `id`; `dataset_id`, `id` | `info.json` as columns and jsonb; the table as compressed bytea |
| `league_names` | `owner_id`, `key` | jsonb |

- Everything under a career has `on delete cascade`. `league_games` also needs indexes on home and away.
- `player_careers` and `team_all_time` are calculated from the season tables, so they become queries, not tables.
- Averages and percentages in the season tables can be calculated from the totals, so they aren't stored.
- `schedule.json` and `results/` aren't stored: the simulation never reads them back, and the save and the season tables have the same facts.
- `history.json` needs no table: the career already holds `history`.

## Making a season smaller

Two things waste space today. `league.db` takes 28 MB on disk for 16 MB of data, because of how SQLite lays out its pages. And
each game is JSON that repeats all ten player ids for every possession.

The compact format stores columns of small numbers: players as positions in the lineup, a lineup only when it changes, and nothing
that can be calculated (rebounds, points). Then it is compressed with `lzma`, which comes with Python. It is in
`basketball_sim/analytics/game_format.py`. 753 simple and 176 advanced games all decoded back to the same data.

| KB per game | Now | Compact, nothing lost | Compact, without ball paths |
|---|---|---|---|
| Simple engine | 2.66 | **0.68** | the same, it has none |
| Advanced engine, every game | 9.59 | **4.21** | 2.34 |

The advanced games were from the first dates of one season. Player names aren't in these figures: they are stored once a season
(under 0.1 MB). Packing 50 games together would save another 25 to 30%, but then reading one team means unpacking far more games,
so it stays one row per game.

**The one thing to drop:** ball paths are half of an advanced game. When a season ends, drop them for games the user's team wasn't in.
That only loses the ball movement maps of *other* teams in *finished* seasons. The user's own games keep everything, forever.

What a season was expected to take, with about 6,000 games. What it really takes is under *Measured in Postgres*.

| | Now, on disk | Planned | Seasons in 500 MB, 100 MB kept spare |
|---|---|---|---|
| Simple engine | 53 MB | about 9 MB | about 45 |
| Advanced, finished season without other teams' paths | about 80 MB | about 17 MB | about 23 |
| Advanced, everything kept | about 80 MB | about 30 MB | about 13 |

A career's save adds 3 MB, and up to about 9 MB while old versions wait to be cleaned up.

As now, only the last 3 seasons of a career keep the whole league's game logs. An older season shrinks to about 4 MB: stats,
scores, awards, rosters and the program's own games. A career of ten seasons is then about 60 MB (simple) or 85 to 95 MB (advanced).

The writer checks every value as it goes. A game with anything it can't store exactly is kept as JSON instead, so a new
field in an engine can never lose data silently. Every blob starts with a format number.

Measured with files after phase 2: a full simple season takes 24.5 MB instead of 53. The save (11.9 MB) and the rosters (4 MB) aren't
compressed there; in Postgres they are. The league's game log went from 28.4 to 5.3 MB.

### Measured in Postgres

One full 365-team season with the simple engine, indexes included, on Postgres 17:

| | MB |
|---|---|
| The league's games (`league_games`, `league_seasons`) | 5.3 |
| Stats tables | 3.6 |
| Rosters, reports and the program's own season | 0.4 |
| **Each season** | **9.3** |
| The save, once per career, old versions included | 9.3 |

An advanced game took 2.33 KB, and 1.87 KB more for its ball paths until the season ends (533 games). So an advanced season is about 18 MB when it is
finished and 28 MB while it is played (estimates). Both are close to what was planned.

The same seed gave the same career on files and on Postgres, with the simple and the advanced engine for your own games: a 72-team season, the
summer and the next season's first round, stats tables included. Save time over the network to Supabase isn't measured yet.

## What has to change in the code

All of this is done.

| Now | Problem | Then |
|---|---|---|
| `backend/careers.py` notices changes by file time and size | A database row has neither | Compare `career_saves.revision` |
| The last save wins | Two processes can overwrite each other, also during a deploy without a disk | `update ... where revision = <the one I loaded>`; no row updated means refuse and reload |
| `Career.save_path`, `Career.load(path)`, `list_careers()` return paths | There is no path | Career references that the store understands |
| `Career.root` is read and written in `core`, `play`, `offseason`, `team`, `views`, `league.py`, `season.py`, `dynasty`, `league_log` | Hidden file access all over the simulation | All of it through the store |
| `_complete_season` writes five things, then saves | A crash halfway leaves them out of step | One transaction |
| Starting with `overwrite` clears the old career first | A failure loses both | Replace it in the same transaction as the first save |
| `read_csv` gives text for every value | Postgres gives numbers and nulls | Check each reader, mainly `dynasty._from_csvs`, `views.stats_table` and the API's tables |

### The main risk: saving during live games

Every live-game call to the API saves the whole career (`career_routes.py`, `save=True`), possession by possession too. On a local
disk that takes 0.1 to 0.4 seconds. To Supabase it would be 2 to 3 MB compressed and sent each time, over 100 times a game.

Now a live game saves at stoppages, at the final whistle, whenever the coach changes something, when the server stops, and otherwise
15 seconds after the first unsaved possession (`Careers.step`). A crash loses a few possessions at most. Everything else saves at once.

Replacing a large row this often also leaves dead rows behind, so `career_saves` gets stricter autovacuum settings, and its size is
measured below.

## Phases

Each one can be merged by itself and leaves the game working.

**0. Baseline.** Install the dev requirements, run all tests, note the results. Create the Supabase project in the region nearest to
the Render service. `compose.yaml` has a local database (needs Docker).

**1. Remove the old dashboard.** Done. Code that only opens saves from older versions can still go, since none have to be kept.

**2. The storage interface and the compact game format, files only.** Done. The interface is described in `basketball_sim/storage/__init__.py`,
and `tests/storage/test_store.py` has what every store must do. One rule matters for phase 3: a career writes its save last, so a
database store can put everything since the previous save into one transaction.

**3. Schema and the Postgres store.** Done. Migrations, a connection pool, and one set of store tests that runs against both backends.
*Done when:* both pass, including a refused stale save and a rollback halfway through a season's end, and a full season's real
size in Postgres is known.

**4. Login.** Done (`backend/auth.py`). Supabase Auth in the React app. FastAPI checks the token on every request and takes the owner from it. Open careers, jobs
and single live games in memory are kept per owner too, not by slug alone, or two people's careers called "duke" would mix.
*Done when:* tests show that one user can't list, open, change or delete anything of another, jobs and exports included.

**5. Careers on Postgres.** Done, except measuring against the real project. Saves, documents, game logs, stats, and the live-game saving above.
*Done when:* the career and API tests pass on both backends, the same seed gives the same season on both, and save time is
measured against the real project for a full season and a full live game.

**6. Lab datasets and league names.** Done. One upload can be 25 MB on Render (`BIGGEST_UPLOAD_MB`). With a login,
`UPLOADS_PER_USER_MB` limits everything a user uploads together, or a few big files would fill the free plan.

**7. Switch over.** `railway.json` with the `Dockerfile`, and `render.yaml` as the other choice, are ready. The steps are in `backend/README.md`. There is nothing to import.

**8. A queue for simulations.** Later, after the login. Jobs run in the API's own memory now, 2 at a time. They move to a `jobs` table in this
database, taken by separate workers with `for update skip locked`, so no Redis or Celery. Each job has to become a name with settings instead of a
Python function, one career has one job at a time (a rule in the database), and jobs of a worker that died are started again. Live games stay in the API.

## Supabase setup

- **Connection:** the shared pooler in *session* mode, which works over IPv4 and suits a server that keeps running. A direct
  connection needs IPv6 or the IPv4 add-on. Not transaction mode: it doesn't support prepared statements.
- **Secrets:** `DATABASE_URL` in the server's environment (Railway or Render) and a local `.env` (already in `.gitignore`). Never in the React app.
- **Plan:** Free has 500 MB of database and pauses after a week without activity: fine for development. Pro is $25 a month, with
  8 GB of disk and no pausing. How much fits is under *Making a season smaller*.
- **Still one worker.** Open careers, jobs and single live games stay in the server's memory. This plan doesn't change that.

## Sources

- https://supabase.com/pricing
- https://supabase.com/docs/guides/platform/billing-on-supabase
- https://supabase.com/docs/guides/database/connecting-to-postgres
- https://supabase.com/docs/guides/database/connecting-to-postgres/pooling-and-limits
