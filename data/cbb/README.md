# College Basketball (CBB) Data

Data for the NCAA Division I men's basketball simulator.

## Layout

```
data/cbb/
├── teams/
│   ├── teams.json            # identity of all 365 D1 programs (never changes season to season)
│   └── aliases.json          # every known spelling of each team -> team id
├── league_names/
│   ├── default.json          # made-up school, conference and league names, and colors (used by default)
│   └── real.json             # the real ones, not offered in the app; uploads are saved here too
├── conferences/
│   └── conferences.json      # conference definitions and tournament format (no members)
├── rules/
│   ├── ncaa_rules.json       # game rules: 2x20 halves, 30s shot clock, 5 fouls, bonus at 7/10
│   └── sim_settings.json     # engine tuning: home court, league averages, fatigue
├── postseason/
│   └── ncaa_tournament.json  # 68-team bracket structure
├── seasons/
│   └── 2025-26/
│       ├── season.json       # dates, schedule size, file pointers
│       ├── conferences.json  # conference id -> member team ids for THIS season
│       ├── ratings.json      # (to create) team efficiency ratings, format in templates/
│       ├── schedule.json     # (to create) the season's games
│       ├── rosters/          # <conference>/<team_id>.json, one per team (generated, then carried season to season)
│       ├── programs.json     # program prestige entering the season
│       ├── recruiting.json   # (seasons after the first) recruit pool, commitments, class rankings
│       ├── offseason.json    # (seasons after the first) graduates, early entries, prestige changes
│       ├── draft.json        # (careers, seasons after the first) the Pro Basketball Draft before this season
│       └── results/          # season_summary.json, games.json, player_stats.json, awards.json
├── templates/                # filled-in examples of the files still to be created
└── schema/                   # JSON Schemas for validating the files above
```

## Design rules

1. **Team ids are the only key.** Every file refers to teams by `id` from `teams.json` (`durham`, `chapel_hill`, `college_park`). Ids are lowercase snake_case, from the made-up names, and never change. (They did once: `teams/old_ids.json` converts careers and name files from before, see `simulation/league/old_ids.py`.) Add the old name to `aliases.json` instead.
2. **Conference membership belongs to a season.** Realignment happens every year, so `teams.json` has no conference field. To start a new season, copy `seasons/2025-26/` to `seasons/2026-27/` and edit its `conferences.json`.
3. **Static config vs season data.** `rules/`, `conferences/`, `postseason/` and `teams/` change rarely. Everything under `seasons/` is that year's data.
4. **Every file declares its format** in a `"schema"` field (for example `"cbb.roster/v1"`). Bump the version when the format changes.

## School and conference names

By default every school, conference and the league itself has a made-up name that resembles the real one. `league_names/default.json` holds them, with a mascot, abbreviation and two colors for each school. `league_names/real.json` has the real ones in the same format. The app doesn't offer it; it is there for careers from before names could be changed. `name_packs/real_teams.json`, at the top of the repository, is a copy to upload under **Preferences** (a test checks that they stay the same).

`tournament_name` in the league and in each conference is what its tournament is called. Without one it is the short name and "Tournament". `events` names the in-season tournaments, showcases and conference challenges, each with a line `about` it. When they are played and who is in them is in `rules/sim_settings.json`.

Pick a file under **Team names** in **Preferences**, when starting a career, or in **Settings** at any time. Upload your own there too: download the default file, change the values, keep the ids. A file can leave teams out; those keep their default names. A career stores its names, so it doesn't need the file afterwards. Careers from before this existed keep the real names.

Names are only for show. Ratings, prestige, rosters and schedules are stored under the team ids, which don't change, so the league is equally strong whatever it is called. The ids themselves (also in file names and in `player_id` and `game_id`) still resemble the real schools. The code is `simulation/league/names.py`. Batch sims take `--names <file>`.

## Aliases

`teams/aliases.json` maps each team id to every spelling found in box scores, ESPN, KenPom, Sports-Reference, etc. Each team automatically gets its display name, name + mascot, official school name and abbreviation; nicknames are added by hand.

To look a name up, normalize it first: lowercase, drop `&`, strip every non-alphanumeric character. `"St. John's (NY)"` becomes `stjohnsny`, and `"Texas A&M"` becomes `texasam`. Each normalized alias maps to exactly one team (this was checked when the file was built).

Names that could mean more than one team (`Miami`, `Loyola`, `Carolina`, `UT`) are listed under `"ambiguous"` and are not mapped to anything. A lookup on one of these should fail and list the candidates, not guess.

## Running a season

```
python scripts/run_season.py --seed 1                        # reuses saved rosters
python scripts/run_season.py --seed 1 --regenerate-rosters   # new players for all 365 teams
```

This writes to `seasons/<season>/`:
- `rosters/<conference>/<team_id>.json`: generated on the first run, then reused, so you can edit players by hand. Folders without conference subfolders (older careers) still work.
  On new teams the best players come in a mix of sizes (`roster_generation.sizes`): power programs start a center and another big man, everybody else at least one big man, and nobody starts three centers. Players trade height and weight for it, never ratings. Careers and single games do the same with the saved rosters when they start, without changing the files. After that, sizes follow recruiting.
- `schedule.json`: the regular season (conference and non-conference games).
- `results/season_summary.json`: standings, ratings (SRS), conference tournaments, NCAA bracket, stat leaders, and league averages compared with targets.
- `results/games.json`: every game's score.
- `results/player_stats.json`: season totals for every player.

### Multiple seasons

```
python scripts/run_season.py --seed 1 --seasons 5            # 2025-26 through 2029-30
python scripts/run_season.py --start 2027-28 --seasons 3     # continue from a saved season
```

Between seasons the offseason runs:
1. **Stats:** each player's season line is added to `stats_history` in his roster entry.
2. **Departures:** players whose eligibility runs out graduate. Sophomores and juniors rated above `early_entry_min_ovr` may leave early for the pros (coach mode has an Pro Basketball Draft instead).
3. **Development:** each returning player's ratings grow by `class_progression` for his class year, scaled by how far he is below his potential.
4. **Transfer portal:** returning players may enter the portal. Everyone has a small base chance. Players who averaged under 12 minutes a game are much more likely to enter, and so are clearly-better-than-their-team players at low-prestige schools. Portal players join the high school recruits on one board ranked by talent. They can't return to the school they left, they weigh playing time more, and anyone left unsigned leaves D1.
5. **Prestige:** each program's prestige (0–100) moves toward this season's result: national rank plus a bonus for how far it went in the NCAA Tournament.
6. **Recruiting:** a pool of high school recruits is generated and ranked, then starred (top 25 = 5★, top 150 = 4★, top 700 = 3★). Recruits choose in rank order. Each recruit considers 10 to 20 schools and picks one of them with some randomness. He weighs historical success (prestige), distance from home, playing time and positional need, and every recruit has his own priorities; coach recruiting skill, program size and plain taste count too (`recruiting.interest`, code in `basketball_sim/simulation/recruiting/interest.py`). Walk-ons fill any scholarships left open. Every program carries at least `position_minimums` players at each position (2 by default): it holds its last scholarships for the positions it is short at, and walk-ons go there first. `position_mix` sets how many recruits play each position. Power programs without a center among their five best players are extra attractive to centers, from high school or the portal, who would start there (`recruiting.starting_center`), until they have one. They also start a center who is at most 3 points worse than their fifth best player (`roster_generation.start_center_within`), unless the coach sets the rotation himself.

This writes into the **next** season's folder:
- `rosters/`: returning players plus new signees.
- `recruiting.json`: every recruit (rank, stars, school) and the team class rankings.
- `transfer_portal.json`: every portal entry (from, to, reason) and the schools that gained the most talent.
- `offseason.json`: graduates, early entries, how far each team got in the NCAA Tournament, and prestige before and after.
- `programs.json`: program prestige entering that season.

### Stats CSVs

Every season run adds to `data/cbb/stats/`:

| File | One row per |
|---|---|
| `player_seasons.csv` | player per season: team, class, ratings, stars, transfer origin, totals, per-game, FG/3P/FT/eFG/TS% |
| `team_seasons.csv` | team per season: record, SRS and rank, the three computer ratings and schedule strength, pace, offensive/defensive rating, NCAA seed and result, titles, prestige, team and opponent totals |
| `games.csv` | game: type, round, score, overtime, possessions |
| `awards.csv` | award won: scope, award, winner, team and per-game stats |
| `player_careers.csv` | player: career totals and averages across every season and school |
| `team_all_time.csv` | program: wins, titles, Final Fours, NCAA appearances, best ranking |

Rerunning a season replaces its rows. A run that starts at season X first removes rows for X and later, since those seasons came from an older timeline.

`history.json` at the top of `data/cbb/` collects every season's champion, Final Four, top-ranked teams, conference champions and league averages.

The next season's folder is created from the previous one with dates moved forward a year. If you've already written a `conferences.json` for that season (for example the real 2026-27 realignment), it is used as-is. Teams new to D1 get freshly generated rosters.

**Blocks and flagrants** are in all three engines. A block is one of the misses, decided by where the shot was, who guarded it, his height and his interior defense, so blocks don't change shooting percentages (`block_rates`). A small share of fouls is flagrant (`flagrant_share_of_fouls`): free throws, and the offense keeps the ball. A flagrant 2 (`flagrant_2_share`) or a second flagrant 1 is an ejection. Seasons and games from before this have none recorded.

Engine tuning is in `rules/sim_settings.json` (sections `engine`, `roster_generation`, `offseason`, `development`, `draft`, `recruiting`, `transfer_portal`, `prestige`, `program_tiers`, `nonconference_scheduling`).

### Computer ratings

`basketball_sim/simulation/media/ratings.py` rates every team three ways:

- **Results**: wins, losses and strength of schedule only (Colley's method). Margin doesn't count. 50 is average.
- **Strength of Victory**: who you beat and by how much, with less and less credit for running up the score.
- **Projected Power**: points better than an average team in the next game. It starts from roster talent and moves to pace-adjusted margins as games are played, so it is the best of the three at predicting games.

SRS (average margin plus average opponent rating) still picks and seeds the NCAA field and drives prestige.

### Awards

`basketball_sim/simulation/media/awards.py` picks awards from the numbers in every season, batch sims included. Conference awards (All-Conference teams, player, offensive, defensive, freshman, sixth man and coach of the year) come out after the regular season. National awards (All-America teams and the same list plus transfer and most improved) come out on Selection Sunday, and the Final Four's Most Outstanding Player after the title game. Transfer and most improved need a previous season. Winners get an `honors` list in their roster entry.

### Program tiers

Every conference falls in a tier (`program_tiers.conferences`):

- **Power**: ACC, Big Ten, Big 12, SEC, Big East
- **High major**: WCC, MWC, AAC, A-10
- **Mid major**: MVC, CUSA, Sun Belt, MAC, WAC, Horizon, Big West, CAA, SoCon, Ivy, Summit
- **Low major**: everything else

Bigger tiers get:

- `roster_talent_bonus`: rating points added when rosters are generated. This only affects newly generated rosters (`--regenerate-rosters`, or brand-new rosters for a new career).
- `recruiting_bonus`: added to every recruit's and transfer's interest in the school, standing in for facilities, NIL and TV exposure.
- `current_success` (in `roster_generation`): moves each team's starting players toward how good the program really is now, from the final adjusted margins in `teams/current_success.json` (75% 2025-26, 25% 2024-25, source: barttorvik.com). `weight` runs from 0 (only conference and luck) to 1 (only real results). It applies to newly generated rosters and to new careers starting in 2025-26, where the start screen has a slider for it. It doesn't change prestige, except that brand-new rosters set prestige from their talent.
- `prestige_bonus` and `prestige_floor`: prestige drifts toward a higher target, and power programs never drop below 45.
- The calendar (`calendar`, `league/schedule.py`): about 120 days of games from opening night to the last Sunday, with a break over Christmas. Every game gets a day of its own, so conferences don't all play at once, and a team has at least a day off between two games, except in a tournament. Some conferences play a few games in December (`early_conference_games`), the rest starts after the holiday. Nobody plays more than `games_per_team` (31), and never more than `max_games_per_team` (32).
- Early-season events (`nonconference_scheduling.events`, `league/events.py`): tournaments with eight teams and three games each, showcases with two games in one night, and challenges between two conferences. They count as non-conference games. `reach` is how far down the prestige ranking invitations go, `any_power` invites every power program, and `teams` are the programs that are in it every year. A program is in at most two events a season, challenges included (`MAX_EVENTS`), and never in two tournaments. In a career you accept or decline next season's invitations; your staff takes the best one you leave open. Saves from before this get events with their next season.
- Non-conference scheduling (`nonconference_scheduling`):
  - Power and high-major teams first play `marquee_games` against each other. These are early-season events, about 40% on neutral courts.
  - The rest of the schedule is drawn with `opponent_weights[my tier][their tier]`, so about 70% of a power team's non-conference games are against mid and low majors.
  - In a career you can ask programs outside your conference for a game next season, until signing day (`league/slate.py`, `early`). About 60% of the other programs' games are set a year ahead, and they get picky when their schedule is nearly full or already has enough games against teams like yours. Everybody answers once, and never yes for certain (`most`). Agreed games go on the schedule first, the rest is filled as usual, and conference games stay as they are. A bigger program pays you NIL money to play on its floor (`nil.guarantee`), at most a fifth of a season's budget.
- NCAA bracket (`league/tournament.py`): teams are seeded by SRS. Teams of one conference are then spread over the regions so they meet as late as possible. Seeds only change, mostly by one line, when conference teams would otherwise meet in the first two rounds. In the First Four they can still meet if three of the last four teams in are from one conference.
- Conference tournament stakes (`league/stakes.py`): the chance of a bid and the seeds after a win or a loss, from playing out all conference tournaments 150 times.
  - The higher tier hosts those games `higher_tier_hosts` (92%) of the time: these are buy games.


## Coach mode

Played in the React app, through the API in `backend/`. Choose a program, a career name and how much you want to manage. The options come
in presets (`PRESETS` in `career/options.py`):

| Preset | Recruiting | NIL | Classes | Player development |
|---|---|---|---|---|
| Simple | assistants | off | next year's | once a year |
| Standard | you | staff spends it | next year's | detailed, staff runs training |
| Advanced | you | you | next year's and the two after it | detailed, you run training |

The app has four modes instead (`MODES` in `career/options.py`), from Casual (coach the games, assistants do the rest) over Standard and Advanced to
Full coach (three classes, every NIL deal, training, and only plays from your playbook). They can be switched at any time. All of them use the
intermediate or advanced engine for your games, because the simple one has no gameplans. In Casual the pages you don't need are under More.
A walkthrough (`src/career/tour.js` in the app's repository) shows new users around; the analytics lab is part of it in every mode but Casual.

**Custom** mixes them, and **Settings** changes any of it mid-career. A career has:

- **Home** shows your record, conference place, poll rank, SRS rank and prestige. Play your next game, one date for every team, or sim ahead. The postseason works the same way: next day, your next game, to Selection Sunday, or all of it.
- **Live Game**: press **Coach next game** on Home to coach it yourself. Auto-play it, or step by possession, stoppage or half. Between plays you can change tempo, offense, defense and go-to player, make substitutions, call timeouts or foul on purpose. Tired players shoot and defend worse, an 8-0 run gives a team momentum until someone calls timeout, and the other coach adjusts too. You can close the career mid-game and come back. Tactics are tuned in the tables in `basketball_sim/engine/tactics.py`. Simmed games don't use any of this, so their results are unchanged.
- **Roster & Strategy**: set each player's minutes (scaled to 200) and up to 5 starters, or go back to the automatic rotation. Pace and three-point emphasis sliders change how your team plays.
- **Player Development**: how well every program develops players, and training (next section).
- **Pro Basketball Draft**: projected picks during the season, with the chance that each underclassman leaves, then the results of every draft in your career (below).
- **Schedule** lists every game, with a box score for each game you've played.
- **Teams** opens any Division I program in its own colors: roster, schedule, team stats with national ranks, recruits, awards, and how you would do against it. Colors come from the names file (`league_names/`).
- **Standings** shows any conference.
- **Top 25 & Brackets**: a preseason, weekly and final media poll of the country and of every conference; preseason picks for each conference's regular season and tournament, the Final Four and the title (made again when the real brackets come out); a projected NCAA bracket from each of five made-up experts; the consensus and bubble; and the three computer ratings. Early ballots lean on preseason expectations, which fade over the first 70% of the season (`PRESEASON_FADE` in `media.py`). Projections update weekly, then daily during conference tournaments. After Selection Sunday they freeze and are scored against the real field. The experts are defined in `basketball_sim/simulation/media/media.py`.
- **Postseason** shows games by day, every conference tournament and the NCAA bracket, including games still to come.
- **Stats** shows league leaders and this career's CSVs (filtered to your program, downloadable).
- **Recruiting** runs all year. **Automatic recruiting** (a switch here and on the new-career screen) has your assistants do everything below.
  - *During the season* next year's high school class is on the board. Split your weekly hours between targets. Only recruits considering your program (each considers 10 to 20 schools) are on it. Hours count as an offer and raise interest. Rival programs recruit them too, and they commit week by week, the best ones mostly early. You can fill the scholarships of players who are running out of eligibility.
  - *Top lists*: before he decides, a recruit names his top schools one to three times, each list shorter than the last (2 to 15 schools). Schools that aren't on it are out. The board says when the next list or the decision is due. Whatever one of your targets announces pops up, with who is still on his list, where you stood and what made the difference. Tuned in `recruiting.in_season.top_lists`.
  - *Silence*: a recruit you give no hours loses interest every week and never moves you up his list, also when the schools ahead of you fill up. Hours win him back. Tuned in `recruiting.in_season.silence`.
  - *Press a recruit's name* to see every school on his list with its chance, how you compare with the best other one, and what your chance would be after more hours.
  - **Recruiting classes** ranks every program's class, this year's and the ones of earlier seasons of the career, and shows what became of the players. The code is `simulation/career/classes.py`.
  - *In the offseason* you see who left early or entered the portal, and make offers (open scholarships + `recruiting.extra_offers`) to transfers and uncommitted recruits, then hold signing day. Walk-ons fill whatever is left.
  - Difficulty knobs are in `recruiting.in_season` in `rules/sim_settings.json`: `weekly_hours` and `effort_max_bonus` for you, `ai_weekly_hours` and `rivals_per_recruit` for the competition, `scouting` for the points. A career keeps the settings it started with.
  - *Scouting*: overall and potential are hidden. Your scouts get points every week, more at bigger programs, and you spend them on the ratings you want to see. Transfers' overall is public. The code is `simulation/recruiting/scouts.py`.
  - *Later classes* (optional) are the ones arriving two and three years out. They share your weekly hours. Few recruits commit that early and verbals can back out, but most of the interest you build carries over. Players get new ratings and rankings every offseason, so an early find can bust or blow up. Tuned in `recruiting.in_season.future`.
- **Hide ratings on every team** (start screen and Settings): height, weight, class and stats replace overall, potential and every other rating on every page, for your own players too, and in CSV downloads. Scouting a recruit only tells whether his overall or potential is above or below the average of the recruits in his class with as many stars. Transfers have to be scouted too and are compared with the other transfers. NIL asking prices, draft projections and the automatic rotation still hint at who is good. It only changes what you see (`HIDDEN` in `backend/career_views.py`).
- **NIL** (optional): one budget a season, set by tier and prestige, pays for recruits, transfers and deals that keep your players from leaving. Rival programs pay too. When your staff spends the money you can still set any recruit's offer yourself, and they work around it. Tuned in the `nil` section; the code is `basketball_sim/simulation/recruiting/nil.py`. Batch sims don't use it.
- **Awards**: this season's winners, the national races so far, preseason awards, and your program's awards over the years.
- **Analytics Lab** studies your possessions, lineups and matchups (next section).
- **History** shows every finished season plus your program's all-time and year-by-year record.

A career lives in `careers/<name>/`, with its own `seasons/` and `stats/`, so it never touches the batch-sim data above. The whole career is saved to `career.pkl` after every action, and **Load career** picks it back up. AI programs play as in `run_season.py`, but they also recruit during the season (`season_recruiting.py`); batch sims still do all recruiting in the offseason. The code is `basketball_sim/simulation/career/`.

### Player development

Every program has a development rating from 0 to 100 (`simulation/recruiting/development.py`). 50 is average, and a program at 85 gets about 40% more growth out of a player than that. Bigger programs have a small edge, but there are good and bad ones at every level. Ratings drift every offseason, and draft picks help. They count in every career; batch sims don't use them.

With **simple** development everybody improves once, in the offseason. **Detailed** development is an option in Settings:

- 40% of a year's growth comes in weekly practice during the season, more for players who play. The rest is over the summer.
- **Training programs** (Shooting, Finishing, Playmaking, Perimeter defense, Inside defense, Conditioning, Balanced) move growth toward some ratings without adding any. The staff picks one by player type; you can change it.
- **Extra time** for up to three players: 40% more growth, taken from everybody else's.
- **Practice intensity**: hard practice adds 25% to growth during the season and costs 0.6 points per game, light practice does the opposite.
- Players have a work ethic, and their potential can rise or fall over the summer.

Growth adds up to about the same as with the simple version. The numbers are in the `development` section of `sim_settings.json`.

### Pro Basketball Draft

In coach mode the offseason starts with a 60-pick draft (`simulation/recruiting/draft.py`). Scouts rank every player by talent, upside, youth, size, scoring and awards. The higher an underclassman is projected, the likelier he leaves, freshmen included, and NIL deals can keep him. Players out of eligibility are always in it. Some who leave early go undrafted. Pro basketball itself isn't simulated, so the draft order is random every year. Tuned in the `draft` section; each draft is saved as `draft.json` in the next season's folder. Batch sims keep the older, simpler early entry rule.

## Game engines

Three engines share the same rules, box scores and league averages:

- **Simple** (`engine/game_engine.py`): quick. A shooter, a shot, a rebound.
- **Intermediate** (`engine/intermediate.py`): each possession is a play against a defense, drawn from distributions. Passes are only counted. It takes a bit under twice as long per game.
- **Advanced** (`engine/advanced.py`): the intermediate engine played pass by pass, from player to player and spot to spot. It takes two to three times as long as the simple one.

In a career, pick one in Settings: simple, or one of the other two for your games only or for every game. The Advanced preset uses it for your games. For batch sims use `python scripts/run_season.py --engine intermediate` (or `advanced`), or set `engine.model` to `"mid_all"` (or `"all"`) in `sim_settings.json`.

What the intermediate and advanced engines model, with the tables in `engine/schemes.py`:

- **Offense**: Motion, Triangle, High pick and roll, Spanish pick and roll, Horns, Isolation and Post up. The base offense is about half of the set plays, the rest is a mix. Fast breaks and second chances happen on their own.
- **Defense**: Man, 2-3 zone, Matchup zone and 1-2-1-1 press.
- **Screens**: switch never, like size only, or everything. When not switching: Drop, Hedge, Blitz or Under. Zones don't use these rules.
- **Every pass** (advanced only): thrown by one player to another in a place on the floor. After every touch the ball moves on or somebody finishes. Teammates in reach get it more often, and long passes and passes inside are riskier. Assists and bad passes go to whoever threw them.
- **Every shot**: x and y in feet from the rim, distance, feet of space, the defender, and the chance to make it given skill, tired legs and the shooter's night.

Set your plan under Playbook in Roster & Strategy and change it during a live game. Other programs run a scheme that suits their roster, with named plays from the library below. No choice is best on average: an average team scores within about a point per 100 possessions with any of them. What pays is the matchup. Motion and Horns score well against a 2-3 zone and isolation doesn't. The Spanish pick and roll beats a drop and suffers against switching.

### Drawn plays and the call sheet

In the React app, a career has a **Playbook** page (intermediate and advanced engines). Draw a play there: where the five start, then up to eight steps of passes, handoffs, ball screens, screens away from the ball, cuts, post-ups and drives. The screener rolls, pops, slips or reads the defense. The page animates the play, says which looks it gets against each defense, and can practice it against all of them. A coach can keep 24 plays.

**Defenses** are drawn the same way: where the five stand with the ball at the top, a job for each man (man to man, deny, help, zone or trap), how close the ball is guarded, how the pick is guarded, and whether to press full court. In a zone the places count: the further a shooter is from the nearest defender, the more room he has, and bodies near the rim close the lane. With three or more men in a zone, the others chase the best scorers (a box and one). What a design is good at it pays for elsewhere (`engine/looks.py`), so all of them allow about as much against an average offense. A coach can keep 12.

The **library** (`engine/library.py`) has 41 plays, grouped by system (Horns, high pick and roll, Spanish pick and roll, motion, triangle, isolation, post up, and sets against a zone), and 18 defenses (man to man, zone, mixed, press). Add them as they are or change them first.

**Play calling** is a slider in Settings and for a new career. *Simple*: pick a base offense and defense from the lists, with drawn plays on top if you like. *Advanced*: the lists are gone and the team runs only what is in its playbook. When you turn it on, the assistants fill the call sheet for your roster (`simulation/coaching/playcalling.py`): three sets from the system that suits the team, others that start differently, one against a zone, and four defenses. They can do it again at any time, and they build the call sheet for one opponent under Gameplan. Each way keeps its own call sheet, so you can switch back. It needs the intermediate or advanced engine.

**Other programs** always call named plays and defenses: six plays from the library, picked for their roster the same way (`playcalling.staff_calls`), whatever your own play calling is. A team that runs Horns might call Horns flare the most, then Horns roll, Spain slip and so on. You see the list on the team's page, under Gameplan and in a live game, and your assistants plan for the play they call the most. On the harder CPU levels they pick plays against your defense, and change them during the game. On defense they mix four from the library (`playcalling.staff_looks`): the one closest to their usual defense about half the time, then changes of pace that suit the roster, for example 2-3 base, Pack line and Box and one. On Extremely hard they also pick a defense for the play you call the most. In a single game (Simulate, Live) a team without a chosen offense or defense does the same, except the one you coach. The named plays are worth less than about a point per 100 possessions either way compared with the plain systems. The mixed defenses allow about two fewer, so a team that never mixes its own plays and defenses is a little worse off against them.

The **call sheet** says how often each play is called, drawn or standard, and how often each defense and pick-and-roll coverage is used. It can be changed for one opponent under Gameplan, and during a live game.

**Repetition is punished, on both sides.** Teams remember what they have just seen, the latest possessions most. The more of it is the same play, the more the defense sits on it: worse looks and more turnovers. The same goes for a defense or a coverage that never changes: the offense finds better shots. The memory fades once you call something else, similar plays count partly as the same one, and a rarely used play gets a small surprise bonus. The play-by-play says when somebody is figured out, and other programs then start to mix too.

In the advanced engine, 100 set plays are worth about 103 points with a standard playbook, 105 with six drawn plays in rotation, 101 with two and 98 with one play all game. Mixing defenses allows two to three points fewer than man all game. The assistants' sheet in advanced play calling, which mixes both, is worth two to three points per 100 possessions more than a base offense and defense without a call sheet. Copies of a play or a defense count as the same one, and a new zone is half known to a team that has seen others. The numbers are in `engine/designs.py` (`KNOWN_PLAY`, `KNOWN_LOOK`, `KNOWN_COVER`, `FADE`).

Single games outside a career use standard plays only.

### Gameplans

The **Gameplan** page (not for the simple engine) sets up one opponent: your own playbook, tempo, shots and go-to player for those games, and instructions for each of their players. A plan is used in every game against that team this season, simmed or coached, and can be changed during a live game.

- **Attention**: Double (at most two players), Deny, Tight (off the three-point line) or Sag off. Each has a price, so it only pays on the right player: doubling a true star is worth about half a point per game, but doubling the top scorer of a balanced team costs up to a point, and so does sagging off a good shooter.
- **His pick and roll**: your coverage when he has the ball, whatever the team rule is.
- **Guarded by**: your defender on him whenever both are on the floor (man and press defenses). Compared with the man he would have had by size, a better defender keeps the ball away from him and makes his shots harder, a worse one the opposite, and it counts most on their best scorer: your best against your worst defender on him is almost a point per game. Somebody more than 3 inches shorter loses much of his value.
- **Attack a defender**: your offense goes at whoever he guards.

**Ask the assistants** writes a plan from the scouting report (`simulation/coaching/scouting.py`). It has a play for their defense, a defense for their play and instructions for their players, and is worth about a point per game on average, more in some matchups and nothing in others. Mistakes cost more than good choices gain: a plan with everything wrong costs about 5. How much other programs plan depends on the CPU difficulty (below). The effects are in `ATTENTION`, `ASSIGNED` and `COUNTERS` in `engine/schemes.py`.

## Analytics Lab

It studies the career you have open, or a dynasty file exported from one (see *Your own data*).

- **Possessions**: how possessions end, points per attempt for every kind of shot (misses the team rebounded included), shooting by distance, second chances and who finishes.
- **Floor maps** (advanced engine only): heat maps of the ball, the players and the defenders, a map of who passes to whom, where passes are caught and who throws them away. Filter by lineup, offensive set and defense, on both sides of the ball.
- **Advanced stats**: four factors, player rates (usage, true shooting, assist, rebound and steal rates, game score), adjusted plus-minus, clutch play, expected wins, and deserved scores with the shooting luck taken out.
- **Playbook** (intermediate and advanced engines): individual defenders, how your gameplans did, best passing connections, points per possession by play, defense and pick coverage, plays against defenses, a shot chart, shot quality against shot making, passes and tired legs, for your offense and your defense.
- **Lineups**: five-man groups, trios, pairs and single players, compared with the team without them, adjusted for opponents and home court, with a margin of error.
- **Matchups**: results against styles of team compared with expectations, and win chances against any opponent.

**Team** at the top switches the whole lab to any other program. Its games are in `careers/<name>/analytics/league.db`, for the season in progress and the last three finished ones, starting when this was added. Other teams only have a Playbook if the intermediate or advanced engine runs every game, and Floor maps only with the advanced one; a season of that takes about 25 MB, and 15 MB once it is finished, because then only your own games keep the ball's paths. So Floor maps of other teams only cover the season in progress. Exported files hold one team.

The engine logs every possession of a career's games (`Game.track`), which changes nothing about the results. The log has the ball's path; `engine/floor.py` works out where the other nine stand from the play's formation and the defense's rules. Your finished seasons are kept in `careers/<name>/analytics/`. Games played before this existed have no possessions and only count under Matchups. The math is in `basketball_sim/analytics/lab/`, the import in `analytics/dynasty.py`. In the simple engine, matchups barely matter beyond how good the teams are (about a third of a point per game), so expect most styles to read "too close to call".

### Your own data

**Analytics lab** at the top of the React app is a lab apart from any career, for real or simulated games. Upload CSV, Excel or JSON files: game results, team or player box scores, play-by-play, possessions, shot locations, or a dynasty file exported from a career. The page lists what each kind gives you, with an example to download.

- Columns are recognized by their headings, and can be corrected under Files. Known shapes such as ESPN's (hoopR), stats.nba.com, Sports Reference game logs and the Kaggle March Madness files are read as they are.
- Files in one dataset belong together. Games are matched by their id, or by the date and the two teams.
- Play-by-play is turned into possessions, and checked against the score where there is one. Lineups need columns with who was on the floor: substitutions aren't followed.
- Look quality of uploaded shots is what everybody in the data scores from the same kind of spot. It knows nothing about the defense.
- Season totals or averages alone don't work, and there are no floor maps or playbook, which need the engine's own log.

Datasets are in `data/cbb/lab/<name>/` and never touch a career. The code is in `basketball_sim/analytics/uploads/`.

## CPU difficulty (coach mode)

**In the React app** a level sets two sliders, and neither makes anybody play better than their players:

- **Gameplanning against you**, six steps (`PLANNING`): none, your best players, a full gameplan, with halftime changes, they know the plan you saved
  for them, and everything (changes at media timeouts too). Easy, Medium, Hard and Extremely hard start at the first, second, fourth and last.
  It only counts in games against you. Games between other programs use what the level says.
- **Rival recruiting**, as below.

One conference or team can get more or less of both under Advanced settings. The app has no slider for team power, below, but the API takes it.

`simulation/coaching/difficulty.py`. Set when a career starts and any time in Settings. Older saves start on Easy with both sliders at 0,
which is how the game played before.

| Level | Gameplans (not the simple engine) | Changes in a game you coach | Team power | Recruiting |
|---|---|---|---|---|
| Easy | none | none | 0 | 0 |
| Medium | only for the best players | none | 0 | 0 |
| Hard | also a play for your defense | at the half | +2 | +25% |
| Extremely hard | full, knows your saved plan, picks a defense for it | half and media timeouts | +5 | +60% |

The gameplans alone are worth about 0.6, 0.8 and 1.6 points a game, and Extremely hard gets closer to 3 against a team that saved a plan of its own,
because it knows it. The simple engine has no gameplans, but power, recruiting and
the changes in live games work there too.

- **Team power** is points per game on top of the players, applied to every shot in both engines (`Game.edge`).
- **Recruiting** scales the weekly hours a program spends and adds up to 1.5 points to its score with every recruit.
- Both have a slider for all CPU teams, plus extras for one conference or one team. They add up. Your team is always 0.

## Cinderella volatility

A slider from 0 to 100 (new career and Settings, 0 to start with and in older saves). Every game, one of the two teams, either one, is
better than its players for a night by a random number of points (`difficulty.swing`, a standard deviation of 20 points at 100). It counts
in every game and engine, your games too. On average nobody gets better, but the underdog wins more often and blowouts get bigger.
At 0 favorites win a little more than in the real tournament, and around 50 is closest to it. `UPSETS` in `difficulty.py` has the measured
chances that the page shows, and `reports/5_upsets_by_matchup.csv` every matchup.

## League News

After every day of games `simulation/media/commentary.py` writes a column: upsets, ranked games, big lines, streaks, your game, new
polls, award races, commitments, conference champions, the bracket and the tournament, with quotes from the media experts. The
latest is on Home and all of the season's are on the League News page. It uses its own random numbers and never changes a result.

## Opponent prep (Analytics Lab)

What an opponent runs and what stands out about it, past meetings, how your plays and defenses did against the same system, the
gameplan editor, and a test that plays the matchup 200 times with each plan. Shots count for their real chance of going in there,
which removes much of the luck. Editing and testing need the career open with the intermediate or advanced engine on.

## Tests

```
pip install -r requirements-dev.txt
python -m pytest -n auto         # everything, 5 to 10 minutes
python -m pytest --postgres      # the same with careers in Postgres, see backend/README.md
python -m pytest tests/engine      # one part: engine, career, league, media, recruiting, analytics, storage or backend
python -m pytest -m "not slow"   # skip the 2-season mini league
```

The league tests run a 72-team, 2-season league in a temporary copy of this folder, so your real seasons are never touched. Conference strength is the `TALENT` table in `scripts/build_cbb_data.py`, which writes it into `conferences.json`.

## Team count

There are **365** teams, not 353 (353 was the count around 2019–21). The data uses **2025-26** conference alignment, the most recent season that has been checked. The 2026-27 realignment (the rebuilt Pac-12, the WAC/ASUN merger into the UAC, Saint Francis (PA) leaving D1, and others) is not in here yet. Add it as `seasons/2026-27/`.

## Values to verify

- `conferences.json` → `tournament.teams`: conference tournament sizes change often. Spot-check them.
- `season.json` → `conference_games.overrides`: conference schedule lengths.
- `teams.json` → `school`: official names were filled in where a default ("X University" / "University of X") did not fit. A few may be slightly off. They are only used as aliases.
