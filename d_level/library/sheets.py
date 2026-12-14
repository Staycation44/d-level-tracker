"""
SHEETS: fretwork analyze spreadsheets added to the library (FRETWORK_SHEETS in settings.py)

A sheet only adds charts no song cache has: the cache always wins, whatever the sheet's date or values
Its charts join scores on the hidden key columns fretwork writes (md5 / sha1 / rb_song_id / copy_keys / games)

Sheet charts have no scoring columns: star and score targets are blank for them
"""

import dataclasses
import pathlib

import numpy as np
import pandas as pd

from d_level import config
from d_level.errors import SetupError
from d_level.levels import LEVELS
from d_level.library import table

SHEET_PREFIX = table.SHEET_PREFIX

TAB = "Guitar"
LEAD = "Lead"
KEY_COLS = ["md5", "md5_alt", "sha1", "sha1_alt", "rb_song_id", "copy_keys", "games"]
HASH_COLS = ["md5", "md5_alt", "sha1", "sha1_alt", "copy_keys"]
TEXT_COLS = ["Type", "Level", "Song Title", "Artist", "Charter", "Release"]
NUMBER_COLS = ["NoteCount", "DurationS", "D", "CalcTier"]

RENAME = {"Song Title": "title", "Artist": "artist", "Charter": "charter", "Release": "release",
          "NoteCount": "note_count", "DurationS": "duration_s", "CalcTier": "song_tier"}


@dataclasses.dataclass
class Sheet:
    path: str
    name: str
    rows: pd.DataFrame          # SHARED_COLS, before dedupe
    no_keys: int = 0            # charts dropped with no hash
    no_games: int = 0           # charts dropped with blank games


@dataclasses.dataclass
class Merged:
    sheets: list
    added: int = 0
    dropped: int = 0


def display_path(path):
    if isinstance(path, str) and path.startswith(SHEET_PREFIX):
        return path[len(SHEET_PREFIX):].split("::", 1)[0]
    return path


# a whole-number song id as text
def _song_ids(series):
    ids = pd.to_numeric(series, errors="coerce").astype("Int64")
    return ids.astype(str).where(ids.notna(), "")

# --------
# reading
# --------

# the Guitar tab's Lead charts
def read_sheet(path):
    path = pathlib.Path(path)
    name = path.name
    with pd.ExcelFile(path, engine="openpyxl") as book:
        if TAB not in book.sheet_names:
            raw = pd.DataFrame(columns=TEXT_COLS + NUMBER_COLS + KEY_COLS)
        else:
            missing = [c for c in KEY_COLS if c not in book.parse(TAB, nrows=0).columns]
            if missing:
                raise SetupError(f"fretwork sheet {name} was written before key columns (no {', '.join(missing)}): "
                                 f"re-run fretwork analyze, then point FRETWORK_SHEETS in settings.py at the new sheet")
            raw = book.parse(TAB, usecols=TEXT_COLS + NUMBER_COLS + KEY_COLS,
                             dtype={c: str for c in TEXT_COLS + KEY_COLS})
    for col in TEXT_COLS + KEY_COLS:
        raw[col] = raw[col].fillna("").astype(str).str.strip()
    raw = raw[raw["Type"] == LEAD].copy()
    raw["level"] = raw["Level"].str.lower()
    raw = raw[raw["level"].isin(LEVELS)]
    raw["rb_song_id"] = _song_ids(raw["rb_song_id"])
    for col in NUMBER_COLS:
        raw[col] = pd.to_numeric(raw[col], errors="coerce")

    hashed = (raw["sha1"] != "") | (raw["md5"] != "")
    loaded = raw["games"] != ""
    rows = raw[hashed & loaded].rename(columns=RENAME)
    rows["song_path"] = SHEET_PREFIX + name + "::" + rows["sha1"].where(rows["sha1"] != "", rows["md5"])
    rows["found_at"] = ""
    rows["cache_sha256"] = ""
    for col in table.SCORE_COLS:
        rows[col] = np.nan
    rows = rows.reindex(columns=table.SHARED_COLS).reset_index(drop=True)
    return Sheet(str(path), name, rows, no_keys=int((~hashed).sum()), no_games=int((hashed & ~loaded).sum()))


# every sheet pointed to by FRETWORK_SHEETS
def load(settings):
    found, skipped = [], []
    for sheet_path in config.fretwork_sheets(settings) or []:
        if not pathlib.Path(sheet_path).is_file():
            skipped.append(("not found", sheet_path))
            continue
        try:
            found.append(read_sheet(sheet_path))
        except PermissionError:
            skipped.append(("can't be read", sheet_path))
    return found, skipped


# --------
# merging
# --------

# the hashes and copy keys, or the song id (by_id)
def _keys(df, by_id=False):
    if df.empty:
        return pd.DataFrame({"row": pd.Series(dtype=object), "lk": pd.Series(dtype=str)})
    if by_id:
        keys = _song_ids(df["rb_song_id"]).map(lambda k: [k])
    else:
        cols = [c for c in HASH_COLS if c in df]
        keys = df[cols].fillna("").astype(str).apply(lambda r: " ".join(r).lower().split(), axis=1)
    long = pd.DataFrame({"row": df.index, "level": df["level"].astype(str).to_numpy(),
                         "key": keys.to_numpy()}).explode("key")
    long = long[long["key"].fillna("") != ""]
    return pd.DataFrame({"row": long["row"].to_numpy(), "lk": (long["level"] + "|" + long["key"]).to_numpy()})


# Clone Hero / YARG by games, RB3 rows with a song id
def _in_view(rows, game):
    if game == "rb3":
        return rows[_song_ids(rows["rb_song_id"]) != ""]
    return table.rows_for_game(rows, game)


# the library and unanalyzed tables with the sheets' charts merged in
#   game          'ch', 'yarg', or 'rb3'
#   game_roots    the game's song folders (CH / YARG): the cache's charts outside them don't hide a sheet's
#   rb3_library   RB3 runs: the RB3 cache's library table, which wins over everything
def merge(game, library, unanalyzed, sheets, game_roots=None, rb3_library=None):
    result = Merged(list(sheets))
    rb3 = game == "rb3"
    cache = library if rb3 else table.rows_for_game(library, game, game_roots)
    taken = set(_keys(cache, rb3)["lk"])
    rb3_ids = set(_song_ids(rb3_library["rb_song_id"])) - {""} if rb3 and rb3_library is not None else set()
    cached_keys = set(taken)
    kept = []
    for sheet in sheets:
        rows = _in_view(sheet.rows, game)
        long = _keys(rows, rb3)
        hit = set(rows.loc[long.loc[long["lk"].isin(taken), "row"].unique(), "song_path"])
        in_cache = set(rows.loc[long.loc[long["lk"].isin(cached_keys), "row"].unique(), "song_path"])
        if rb3_ids:
            in_cache |= set(rows.loc[_song_ids(rows["rb_song_id"]).isin(rb3_ids), "song_path"])
        result.dropped += len(in_cache)
        mine = rows[~rows["song_path"].isin(hit | in_cache)]
        result.added += mine["song_path"].nunique()
        if not mine.empty:
            kept.append(mine)
            taken |= set(_keys(mine, rb3)["lk"])
    if not kept:
        return library, unanalyzed, result
    added = pd.concat(kept, ignore_index=True)
    return pd.concat([library, added], ignore_index=True, sort=False), _without_matched(unanalyzed, added), result


# unanalyzed rows a sheet chart covers
def _without_matched(unanalyzed, added):
    if unanalyzed is None or unanalyzed.empty:
        return unanalyzed
    long = _keys(unanalyzed)
    drop = set(long.loc[long["lk"].isin(set(_keys(added)["lk"])), "row"])
    return unanalyzed.drop(index=list(drop)) if drop else unanalyzed