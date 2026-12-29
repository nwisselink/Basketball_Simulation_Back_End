"""Files people have (CSV, Excel, JSON) as one plain table of text, with the headings on top."""
import csv
import io
import json
import re

import pandas as pd

from basketball_sim.analytics import dynasty
from basketball_sim.analytics.uploads.formats import plain

EXAMPLE_ROWS = 200


def read(raw, name=""):
    """(table, dynasty): one of the two is None."""
    if not raw.strip():
        raise ValueError("That file is empty.")
    clean = False  # is everything text already?
    ending = name.lower().rsplit(".", 1)[-1]
    if raw[:4] == b"PK\x03\x04":
        table = _excel(raw)
    elif raw[:4] == b"\xd0\xcf\x11\xe0":
        raise ValueError("That is an old Excel file (.xls). Save it as .xlsx or CSV and upload that.")
    elif ending == "json" or raw.lstrip(b"\xef\xbb\xbf \r\n\t")[:1] in b"[{":
        found = _json(raw)
        if isinstance(found, dict):
            return None, found
        table = found
    elif b"\0" in raw[:4000] and raw[:2] not in (b"\xff\xfe", b"\xfe\xff"):
        raise ValueError("That isn't a table the lab can read. Use CSV, Excel (.xlsx) or JSON.")
    else:
        table = _text(raw)
        clean = True
    table = _tidy(table, clean)
    if table.empty or len(table.columns) < 2:
        raise ValueError("There is no table in that file. The first line should have the names of the columns.")
    return _reshape(table), None


def _excel(raw):
    try:
        sheets = pd.read_excel(io.BytesIO(raw), sheet_name=None, header=None, dtype=str, engine="openpyxl")
    except Exception as e:  # noqa: BLE001 - a zip of anything else can fail in any way
        raise ValueError("That Excel file couldn't be opened.") from e
    table = max(sheets.values(), key=lambda t: t.size)
    rows = table.dropna(how="all").reset_index(drop=True)
    if rows.empty:
        return rows
    top = _heading_row([[v for v in rows.iloc[i] if isinstance(v, str) and v.strip()] for i in range(min(5, len(rows)))])
    out = rows.iloc[top + 1:].reset_index(drop=True)
    out.columns = _unique(rows.iloc[top])
    return out


def _unique(headings):
    """Names for the columns the way read_csv gives them: a second "Opp" is "Opp.1"."""
    out, seen = [], {}
    for i, h in enumerate(headings):
        h = str(h).strip() if isinstance(h, str) and h.strip() else f"Unnamed: {i}"
        n = seen.get(h, 0)
        seen[h] = n + 1
        out.append(f"{h}.{n}" if n else h)
    return out


def _json(raw):
    try:
        data = json.loads(raw.decode("utf-8-sig"))
    except (ValueError, UnicodeDecodeError) as e:
        raise ValueError("That JSON file is damaged.") from e
    if isinstance(data, dict) and data.get("schema") == dynasty.SCHEMA:
        return dynasty.parse(raw.decode("utf-8-sig"))
    if isinstance(data, dict) and data.get("resultSets"):  # stats.nba.com
        first = data["resultSets"][0] if isinstance(data["resultSets"], list) else data["resultSets"]
        if isinstance(first, dict) and "headers" in first and "rowSet" in first:
            return pd.DataFrame(first["rowSet"], columns=first["headers"])
    if isinstance(data, dict):  # {"games": [...]}
        data = max((v for v in data.values() if isinstance(v, list)), key=len, default=None)
    if not data or not isinstance(data, list) or not all(isinstance(r, dict) for r in data):
        raise ValueError("The lab reads JSON with a list of records, or a dynasty file exported from a career's lab.")
    return pd.json_normalize(data)


def _heading_row(rows):
    """Some tables have a line of group titles above the headings."""
    if len(rows) > 1 and len(rows[0]) < .6 * len(rows[1]):
        return 1
    return 0


def _text(raw):
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        text = raw.decode("utf-16", errors="replace")
    else:
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = raw.decode("cp1252", errors="replace")
    lines = [x for x in text[:200_000].splitlines() if x.strip()][:5]
    split = max(",;\t|", key=lambda c: max(x.count(c) for x in lines))
    cells = [[v for v in row if v.strip()] for row in csv.reader(lines, delimiter=split)]
    try:
        return pd.read_csv(io.StringIO(text), sep=split, dtype=str, skipinitialspace=True, skiprows=_heading_row(cells), skip_blank_lines=True, on_bad_lines="skip", low_memory=False)
    except (ValueError, pd.errors.ParserError) as e:
        raise ValueError("That file couldn't be read as a table. Use CSV, Excel (.xlsx) or JSON.") from e


def _tidy(table, clean=False):
    table = table.dropna(how="all").dropna(axis=1, how="all")
    table.columns = _unique([str(c) for c in table.columns])
    for c in table.columns:
        if not clean and (table[c].dtype != object or not table[c].map(lambda v: v is None or isinstance(v, (str, float))).all()):
            table[c] = table[c].map(lambda v: None if v is None or v != v else ";".join(map(str, v)) if isinstance(v, list) else str(v))
        if not clean:
            table[c] = table[c].str.strip()
    # Long web tables repeat their headings
    if len(table.columns) > 2 and len(table):
        same = sum((table[c] == str(c)).astype(int) for c in table.columns)
        table = table[same < len(table.columns) / 2]
    return table.reset_index(drop=True)


def numeric(table):
    """The headings of the columns with numbers in them."""
    head = table.head(2000)
    out = set()
    for c in head.columns:
        v = head[c].dropna()
        v = v[v != ""]
        if len(v) and to_number(v).notna().mean() >= .6:
            out.add(c)
    return out


def to_number(column):
    out = pd.to_numeric(column, errors="coerce")
    rest = column[out.isna() & column.notna()]  # "1,234" and "45%"
    if len(rest):
        out = out.astype(float)
        out[rest.index] = pd.to_numeric(rest.astype(str).str.replace(",", "", regex=False).str.rstrip("%"), errors="coerce")
    return out


# ---------------------------
# Other shapes
# ---------------------------
_PAIR = re.compile(r"^\d+\s*[-/]\s*\d+$")
_PAIRS = {"fg": "FG", "fgma": "FG", "fgmfga": "FG", "fgmadeattempted": "FG", "fieldgoalsmadefieldgoalsattempted": "FG", "fieldgoalsmadeattempted": "FG",
          "3pt": "3P", "3p": "3P", "3pma": "3P", "3pm3pa": "3P", "3fg": "3P", "threepointfieldgoalsmadethreepointfieldgoalsattempted": "3P",
          "ft": "FT", "ftma": "FT", "ftmfta": "FT", "freethrowsmadefreethrowsattempted": "FT"}


def _reshape(table):
    """Known tables that have one thing spread over several columns, or two things in one."""
    for c in table.columns:  # the column without a heading in a game log: "@" for games on the road
        if str(c).startswith("Unnamed") and set(table[c].dropna().unique()) <= {"@", "N", "vs", "vs.", ""}:
            table = table.rename(columns={c: "site"})
    names = {plain(c): c for c in table.columns}
    if "wteamid" in names and "lteamid" in names or "wteam" in names and "lteam" in names:
        table = _winners(table)
        names = {plain(c): c for c in table.columns}
    for p, kind in _PAIRS.items():  # "7-15"
        c = names.get(p)
        if c is None:
            continue
        v = table[c].dropna().head(200)
        if len(v) and v.str.match(_PAIR).mean() > .8:
            parts = table[c].str.extract(r"^(\d+)\s*[-/]\s*(\d+)$")
            table = table.drop(columns=c).assign(**{f"{kind}M": parts[0], f"{kind}A": parts[1]})
    for side, letters in (("home", ("h", "home", "homeplayer", "hp")), ("away", ("a", "away", "awayplayer", "ap", "v"))):  # h1 to h5
        for letter in letters:
            five = [names.get(f"{letter}{i}") or names.get(f"{letter}{i}name") for i in range(1, 6)]
            if all(five):
                table = table.drop(columns=five).assign(**{f"{side} five": table[five].fillna("").agg(";".join, axis=1)})
                break
    if "homedescription" in names and "visitordescription" in names:  # stats.nba.com play-by-play
        home, away = table[names["homedescription"]], table[names["visitordescription"]]
        table = table.drop(columns=[names["homedescription"], names["visitordescription"]]).assign(description=home.fillna(away))
    return table


def _winners(table):
    """March Madness files: the winner's and the loser's numbers side by side. Two lines for each game instead."""
    names = {plain(c): c for c in table.columns}
    get = lambda key: table[names[key]] if key in names else None  # noqa: E731
    pairs = [k[1:] for k in names if k[0] == "w" and "l" + k[1:] in names and k not in ("wloc",)]
    both = [c for k, c in names.items() if not (k[0] in "wl" and k[1:] in pairs) and k != "wloc"]
    where = get("wloc")
    where = (where if where is not None else pd.Series("N", index=table.index)).fillna("N").str.upper().str[:1]
    parts = []
    for us, them in ("wl", "lw"):
        side = table[both].copy()
        side["game_id"] = "row" + table.index.astype(str)
        side["site"] = where if us == "w" else where.map({"H": "A", "A": "H"}).fillna("N")
        for k in pairs:
            label = {"teamid": "team", "team": "team", "teamname": "team_name"}.get(k, k)
            side[label] = get(us + k)
            side["opponent" if label == "team" else f"opp_{label}"] = get(them + k)
        parts.append(side)
    return pd.concat(parts, ignore_index=True)
