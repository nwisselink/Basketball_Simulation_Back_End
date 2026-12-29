"""The kinds of files the lab can read, the columns in them, and guessing which is which."""
import re

STATS = {  # our name: (label, what others call it)
    "MIN": ("Minutes", "min mins minutes mp minutesplayed"),
    "PTS": ("Points", "pts points teamscore score teampoints tm"),
    "FGM": ("Field goals made", "fgm fg fieldgoals fieldgoalsmade fgmade"),
    "FGA": ("Field goals attempted", "fga fieldgoalsattempted fieldgoalattempts fgattempted"),
    "3PM": ("Threes made", "3pm fg3m fgm3 3p fg3 x3pm x3p tpm 3ptm 3ptfgm 3pt threepointfieldgoalsmade threepointersmade threesmade 3pointersmade"),
    "3PA": ("Threes attempted", "3pa fg3a fga3 x3pa tpa 3pta 3ptfga threepointfieldgoalsattempted threepointersattempted threesattempted 3pointersattempted"),
    "FTM": ("Free throws made", "ftm ft freethrows freethrowsmade ftmade"),
    "FTA": ("Free throws attempted", "fta freethrowsattempted freethrowattempts ftattempted"),
    "OREB": ("Offensive rebounds", "oreb orb or offreb offensiverebounds reboundsoffensive"),
    "DREB": ("Defensive rebounds", "dreb drb dr defreb defensiverebounds reboundsdefensive"),
    "REB": ("Rebounds", "reb trb rebounds totalrebounds reboundstotal treb"),
    "AST": ("Assists", "ast assists a"),
    "STL": ("Steals", "stl steals st"),
    "BLK": ("Blocks", "blk blocks bs"),
    "TOV": ("Turnovers", "tov to turnovers totalturnovers tos"),
    "FOULS": ("Fouls", "pf fouls personalfouls foulspersonal totalfouls"),
}
COUNTS = list(STATS)

# field: (label, what others call it, best first)
_WHEN = {
    "season": ("Season", "season seasonid year seasonyear"),
    "date": ("Date", "gamedate date day startdate gamedateest gamedatetime daynum"),
    "game": ("Game id", "gameid idgame game espngameid matchid gid"),
}
_TEAM = ("Team", "teamdisplayname teamfullname school team teamname squad teamtricode teamabbreviation teamabbrev teamshortdisplayname teamid tm")
_OPPONENT = ("Opponent", "opponentteamdisplayname opponentdisplayname opponentname opponentteam opponent opp opponentteamname oppteam opponentteamid opponentid vs")
_PLAYER = ("Player", "athletedisplayname playername personname player name athletename athletename1 shooterplayername shootername shooter player1name playerid athleteid personid athleteid1")
_SITE = ("Home or away", "homeaway teamhomeaway site location loc matchup unnamed venue ha")
_HOME = ("Home team", "homedisplayname hometeamdisplayname homefullname hometeam home hometeamname homename homelocation homeabbreviation hometricode hometeamid homeid")
_AWAY = ("Away team", "awaydisplayname awayteamdisplayname awayfullname awayteam away awayteamname awayname awaylocation awayabbreviation awaytricode awayteamid awayid "
                      "visitor visitorteam visitorneutral visitorname visitorteamid")
_SPOT = {
    "x": ("Shot location x", "x locx coordinatex shotx xlegacy xlocation xcoord loc_x"),
    "y": ("Shot location y", "y locy coordinatey shoty ylegacy ylocation ycoord loc_y"),
    "distance": ("Shot distance (feet)", "distance shotdistance shotdist dist feet"),
}
_FIVES = {
    "home_lineup": ("Home players on the floor", "homefive homelineup homeplayers homeplayersoncourt homeoncourt"),
    "away_lineup": ("Away players on the floor", "awayfive awaylineup awayplayers awayplayersoncourt awayoncourt"),
}

KINDS = {
    "games": {
        "name": "Game results", "about": "One line for each game, with both teams and the score.",
        "needs": ["home", "away", "home_score", "away_score"],
        "fields": {**_WHEN, "home": _HOME, "away": _AWAY,
                   "home_score": ("Home score", "homescore homepoints homepts homefinal ptshome homeptsscored homefinalscore"),
                   "away_score": ("Away score", "awayscore awaypoints awaypts awayfinal ptsaway awayfinalscore visitorscore visitorpoints visitorpts ptsvisitor"),
                   "neutral": ("Neutral floor", "neutralsite neutral isneutral neutralcourt"), "type": ("Kind of game", "type gametype seasontype"),
                   "home_conference": ("Home conference", "homeconference homeconf hometeamconference homeconferencename"),
                   "away_conference": ("Away conference", "awayconference awayconf awayteamconference awayconferencename")},
        "example": [["season", "date", "home", "away", "home_score", "away_score", "neutral"], ["2025-26", "2025-11-08", "Rivertown", "Lakeside", 78, 71, 0],
                    ["2025-26", "2025-11-12", "Lakeside", "Hill Valley", 66, 69, 0]]},
    "team_box": {
        "name": "Team box scores", "about": "One line for each team in each game. A team's game log works too.",
        "needs": ["team", "PTS"],
        "fields": {**_WHEN, "team": _TEAM, "opponent": _OPPONENT, "site": _SITE,
                   "opp_points": ("Opponent's points", "opponentteamscore opponentscore oppscore opppts opppoints opponentpoints pointsagainst ptsagainst opp1 pa"),
                   "conference": ("Conference", "conference conf teamconference"), **STATS},
        "example": [["date", "team", "opponent", "site", "PTS", "FGM", "FGA", "3PM", "3PA", "FTM", "FTA", "OREB", "DREB", "AST", "STL", "BLK", "TOV", "PF"],
                    ["2025-11-08", "Rivertown", "Lakeside", "home", 78, 28, 58, 8, 21, 14, 18, 9, 25, 15, 6, 4, 11, 16],
                    ["2025-11-08", "Lakeside", "Rivertown", "away", 71, 26, 60, 7, 24, 12, 17, 10, 22, 13, 5, 2, 12, 18]]},
    "player_box": {
        "name": "Player box scores", "about": "One line for each player in each game.",
        "needs": ["team", "player"],
        "fields": {**_WHEN, "team": _TEAM, "opponent": _OPPONENT, "site": _SITE, "player": _PLAYER,
                   "position": ("Position", "position pos athletepositionabbreviation startposition athletepositionname"), **STATS},
        "example": [["date", "team", "opponent", "site", "player", "MIN", "PTS", "FGM", "FGA", "3PM", "3PA", "FTM", "FTA", "OREB", "DREB", "AST", "STL", "BLK", "TOV", "PF"],
                    ["2025-11-08", "Rivertown", "Lakeside", "home", "Sam Porter", 34, 21, 8, 15, 2, 5, 3, 4, 1, 4, 6, 2, 0, 3, 2],
                    ["2025-11-08", "Rivertown", "Lakeside", "home", "Alex Reed", 31, 14, 6, 9, 0, 0, 2, 4, 4, 7, 1, 0, 3, 1, 3]]},
    "plays": {
        "name": "Play-by-play", "about": "One line for each shot, free throw, rebound and turnover, in the order they happened.",
        "needs": ["period", "event"],
        "fields": {**_WHEN, "home": _HOME, "away": _AWAY,
                   "home_id": ("Home team's id", "hometeamid homeid"), "away_id": ("Away team's id", "awayteamid awayid visitorteamid"),
                   "period": ("Period", "periodnumber period half quarter qtr periodvalue"),
                   "clock": ("Clock (time left)", "clockdisplayvalue clock time pctimestring remainingtime timeremaining timeleft gameclock"),
                   "team": ("Team", "teamdisplayname team teamname teamtricode teamabbreviation player1teamabbreviation playteam eventteam possessionteam teamid"),
                   "player": _PLAYER,
                   "event": ("What happened", "typetext eventtype actiontype playtype event eventmsgtype type text description playdescription"),
                   "description": ("Description", "text description playdescription playdesc desc eventdescription details"),
                   "made": ("Made or missed", "shotresult shotmade made scoringplay result shotmadeflag shotoutcome"),
                   "value": ("Worth (2 or 3)", "shotvalue scorevalue pointsvalue"), **_SPOT, **_FIVES},
        "example": [["date", "home", "away", "period", "clock", "team", "player", "event", "description"],
                    ["2025-11-08", "Rivertown", "Lakeside", 1, "19:42", "Rivertown", "Sam Porter", "Missed shot", "Sam Porter misses 3-pt jump shot from 24 ft"],
                    ["2025-11-08", "Rivertown", "Lakeside", 1, "19:40", "Rivertown", "Alex Reed", "Offensive rebound", "Offensive rebound by Alex Reed"],
                    ["2025-11-08", "Rivertown", "Lakeside", 1, "19:38", "Rivertown", "Alex Reed", "Made shot", "Alex Reed makes 2-pt layup"],
                    ["2025-11-08", "Rivertown", "Lakeside", 1, "19:15", "Lakeside", "Jo Banks", "Turnover", "Turnover by Jo Banks (bad pass)"]]},
    "possessions": {
        "name": "Possessions", "about": "One line for each possession: who had the ball and how it ended.",
        "needs": ["offense", "points", "end"],
        "fields": {**_WHEN, "home": _HOME, "away": _AWAY, "offense": ("Team with the ball", "offense offenseteam offensiveteam offteam possteam possessionteam"),
                   "defense": ("Other team", "defense defenseteam defensiveteam defteam"), "points": ("Points", "points pts pointsscored"),
                   "end": ("How it ended", "end ending endtype result outcome possessionend shottype"), "player": _PLAYER,
                   "orebs": ("Offensive rebounds", "orebs oreb orb offensiverebounds secondchances"),
                   "period": ("Period", "period half quarter qtr periodnumber"), "seconds": ("Length in seconds", "seconds duration length possessionlength secs"), **_FIVES},
        "example": [["date", "home", "away", "offense", "period", "seconds", "end", "points", "player", "orebs", "home_lineup", "away_lineup"],
                    ["2025-11-08", "Rivertown", "Lakeside", "Rivertown", 1, 18, "three", 3, "Sam Porter", 0,
                     "Sam Porter; Alex Reed; Kai Moss; Lee Tran; Max Cole", "Jo Banks; Ty Lane; Ray Cho; Al Diaz; Ben Orr"],
                    ["2025-11-08", "Rivertown", "Lakeside", "Lakeside", 1, 22, "turnover", 0, "Jo Banks", 0,
                     "Sam Porter; Alex Reed; Kai Moss; Lee Tran; Max Cole", "Jo Banks; Ty Lane; Ray Cho; Al Diaz; Ben Orr"]]},
    "shots": {
        "name": "Shot locations", "about": "One line for each shot, with where it was taken from.",
        "needs": ["team", "made"],
        "fields": {**_WHEN, "team": _TEAM, "opponent": _OPPONENT, "home": _HOME, "away": _AWAY, "player": _PLAYER, **_SPOT,
                   "made": ("Made or missed", "shotmadeflag made shotmade shotresult eventtype result outcome scoringplay ismade shotoutcome"),
                   "value": ("Worth (2 or 3)", "shotvalue value points shottype scorevalue pointsvalue pts type")},
        "example": [["date", "team", "opponent", "player", "x", "y", "made", "value"], ["2025-11-08", "Rivertown", "Lakeside", "Sam Porter", -16.5, 17.2, 1, 3],
                    ["2025-11-08", "Rivertown", "Lakeside", "Alex Reed", 1.2, 2.0, 0, 2]]},
    "teams": {
        "name": "Team names", "about": "Which team an id or a short name stands for, when your other files don't use full names.",
        "needs": ["id", "name"],
        "fields": {"id": ("Id or short name", "teamid id abbreviation teamabbreviation tricode code"),
                   "name": ("Full name", "teamname displayname fullname name school teamdisplayname nickname team"),
                   "conference": ("Conference", "conference conf conferencename confabbrev")},
        "example": [["id", "name", "conference"], ["RIV", "Rivertown", "Valley"], ["LAK", "Lakeside", "Valley"]]},
}
COURTS = {"auto": "Work it out", "rim": "Feet from the rim", "tenths": "Tenths of a foot from the rim (NBA stats)", "half": "Feet from the corner, half court",
          "full": "Feet from the corner, full court", "center": "Feet from center court"}
NUMBERS = {*COUNTS, "opp_points", "home_score", "away_score", "points", "orebs", "seconds", "x", "y", "distance"}


def plain(heading):
    """"3PT FG %" -> "3ptfgpct"."""
    return re.sub(r"[^a-z0-9]", "", str(heading).lower().replace("%", "pct"))


def _words(names):
    return [plain(w) for w in names.split()]


def match(kind, headings, numeric=()):
    """{field: heading} for the columns we know. numeric: the headings with numbers in them."""
    known = {}
    for h in headings:
        known.setdefault(plain(h), h)
    out, taken = {}, set()
    for field, (_, names) in KINDS[kind]["fields"].items():
        for w in [plain(field), *_words(names)]:
            h = known.get(w)
            if h is None or field in NUMBERS and field != "MIN" and h not in numeric:
                continue
            if w == "tm" and field == "team" and h in numeric:  # a team's points, in its game log
                continue
            if h in taken and not (kind == "plays" and field == "description"):
                continue
            out[field] = h
            if field not in ("home_id", "away_id"):
                taken.add(h)
            break
    if out.get("home_id") == out.get("home"):  # only another name for the same thing
        out.pop("home_id", None)
    if out.get("away_id") == out.get("away"):
        out.pop("away_id", None)
    return out


def side_stats(prefix, headings, numeric):
    """{stat: heading} of the box score columns that start with "opp", "home" or "away"."""
    known, out = {plain(h): h for h in headings if h in numeric}, {}
    starts = {"opp": ("opp", "opponent", "opponentteam"), "home": ("home", "hometeam"), "away": ("away", "awayteam", "visitor")}[prefix]
    for stat, (_, names) in STATS.items():
        for w in [plain(stat), *_words(names)]:
            found = next((known[s + w] for s in starts if s + w in known), None)
            if found and w not in ("a", "to", "or", "st", "score", "tm"):
                out[stat] = found
                break
    return out


def guess(headings, numeric):
    """The kind of file these columns belong to, or None. Raises ValueError for one that is known not to work."""
    have = {k: match(k, headings, numeric) for k in KINDS}
    names = {plain(h) for h in headings}
    p, s, b, t, g, q = (have[k] for k in ("plays", "shots", "player_box", "team_box", "games", "possessions"))
    if all(x in q for x in ("offense", "points", "end")):
        return "possessions"
    spots = "x" in s and "y" in s or "distance" in s
    if "made" in s and "team" in s and spots and "clock" not in p and "home_score" not in g:
        return "shots"
    if "period" in p and "event" in p and ("clock" in p or "description" in p):
        return "plays"
    if all(x in g for x in KINDS["games"]["needs"]):
        return "games"
    counted = sum(x in t for x in COUNTS)
    when = "date" in t or "game" in t
    if not when and counted >= 3 and names & {"gp", "g", "games", "gamesplayed"}:
        raise ValueError("This file has season totals or averages. The lab works from games: upload results, box scores for each game, play-by-play or shots.")
    if "player" in b and ("PTS" in b and when or counted >= 3) and plain(b["player"]) != "name":
        return "player_box"
    if "player" in b and when and counted >= 3 and "team" in t and plain(t["team"]) != "name":
        return "player_box"
    if "PTS" in t and (when or "opponent" in t):
        return "team_box"
    if "id" in have["teams"] and "name" in have["teams"]:
        return "teams"
    return None
