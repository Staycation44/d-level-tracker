"""
SHEETS: fretwork analyze spreadsheets added to the library (FRETWORK_SHEETS in settings.py)

A sheet only adds charts no song cache has: the cache always wins, whatever the sheet's date or values
Its charts join scores on the hidden key columns fretwork writes (md5 / sha1 / rb_song_id / copy_keys / games)

Sheet charts have no scoring columns: star and score targets are blank for them
"""

import dataclasses
import hashlib
import pathlib
import pickle

import numpy as np
import pandas as pd

from d_level import config
from d_level.errors import SetupError
from d_level.levels import LEVELS
from d_level.library import table

SHEET_PREFIX = table.SHEET_PREFIX

# bump when the read or the column mapping changes
INGEST_VERSION = 1

TAB = "Guitar"
LEAD = "Lead"
KEY_COLS = ["md5", "md5_alt", "sha1", "sha1_alt", "rb_song_id", "copy_keys", "games"]
HASH_COLS = ["md5", "md5_alt", "sha1", "sha1_alt"]
TEXT_COLS = ["Type", "Level", "Song Title", "Artist", "Charter", "Release"]
NUMBER_COLS = ["NoteCount", "DurationS", "D", "CalcTier"]
READ_COLS = TEXT_COLS + NUMBER_COLS + KEY_COLS

RENAME = {"Song Title": "title", "Artist": "artist", "Charter": "charter", "Release": "release",
          "NoteCount": "note_count", "DurationS": "duration_s", "CalcTier": "song_tier"}

D_TOLERANCE = 0.006

STORE_FOLDER = "sheets"


@dataclasses.dataclass
class Sheet:
    path: str
    name: str
    rows: pd.DataFrame          # SHARED_COLS, before dedupe
    sha256: str
    no_keys: int = 0            # charts dropped with no hash
    no_games: int = 0           # charts dropped with blank games

    @property
    def levels(self):
        return [lvl for lvl in LEVELS if lvl in set(self.rows["level"])]


@dataclasses.dataclass
class Merged:
    sheets: list
    added: int = 0
    dropped: int = 0                                                # charts cache already has
    d_differs: dict = dataclasses.field(default_factory=dict)
    skipped: list = dataclasses.field(default_factory=list)

    # the console line after the analyze line
    def line(self):
        return f"  {self.added:,} charts from fretwork sheets ({self.dropped:,} already in the song cache)"

    # -v: one line per sheet
    def detail_lines(self):
        lines = []
        for s in self.sheets:
            dropped = [f"{n:,} {why}" for n, why in ((s.no_keys, "with no hash"), (s.no_games, "no game loads"))
                       if n]
            extra = f", dropped {' and '.join(dropped)}" if dropped else ""
            lines.append(f"  sheet {s.name}: {len(s.rows):,} charts ({', '.join(s.levels) or 'no levels'}){extra}")
        return lines

    def warnings(self):
        return [f"fretwork sheet {name}: D differs from the song cache on {n:,} charts "
                f"(built with another fretwork version?)" for name, n in self.d_differs.items() if n]


# FRETWORK_SHEETS as a list of paths
def sheet_paths(settings):
    return config.fretwork_sheets(settings) or []


# the file name
def display_path(path):
    if isinstance(path, str) and path.startswith(SHEET_PREFIX):
        return path[len(SHEET_PREFIX):].split("::", 1)[0]
    return path


# ---------
# reading
# ---------

def _sha256(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def _blank(series):
    return series.fillna("").astype(str).str.strip()


# a whole-number song id as text
def _song_ids(series):
    ids = pd.to_numeric(series, errors="coerce").astype("Int64")
    return ids.astype(str).where(ids.notna(), "")


# the Guitar tab's Lead charts
def read_sheet(path, sha256=None):
    path = pathlib.Path(path)
    name = path.name
    sha256 = sha256 or _sha256(path)
    with pd.ExcelFile(path, engine="openpyxl") as book:
        if TAB not in book.sheet_names:
            raw = pd.DataFrame(columns=READ_COLS)
        else:
            header = list(book.parse(TAB, nrows=0).columns)
            missing = [c for c in KEY_COLS if c not in header]
            if missing:
                raise SetupError(f"fretwork sheet {name} was written before key columns (no {', '.join(missing)}): "
                                 f"re-run fretwork analyze, then point FRETWORK_SHEETS in settings.py at the new sheet")
            absent = [c for c in TEXT_COLS + NUMBER_COLS if c not in header]
            if absent:
                raise SetupError(f"fretwork sheet {name} has no {', '.join(absent)} column on its {TAB} tab: "
                                 f"is it a fretwork analyze spreadsheet?")
            raw = book.parse(TAB, usecols=READ_COLS, dtype={c: str for c in TEXT_COLS + KEY_COLS})
    for col in TEXT_COLS + KEY_COLS:
        raw[col] = _blank(raw[col])
    raw = raw[raw["Type"] == LEAD].copy()
    raw["level"] = raw["Level"].str.lower()
    raw = raw[raw["level"].isin(LEVELS)]
    raw["rb_song_id"] = _song_ids(raw["rb_song_id"])
    for col in NUMBER_COLS:
        raw[col] = pd.to_numeric(raw[col], errors="coerce")

    hashed = (raw["sha1"] != "") | (raw["md5"] != "")
    no_keys = int((~hashed).sum())
    raw = raw[hashed]
    loaded = raw["games"] != ""
    no_games = int((~loaded).sum())
    raw = raw[loaded]

    rows = raw.rename(columns=RENAME)
    rows["song_path"] = SHEET_PREFIX + name + "::" + rows["sha1"].where(rows["sha1"] != "", rows["md5"])
    rows["found_at"] = ""
    rows["cache_sha256"] = sha256
    for col in table.SCORE_COLS:
        rows[col] = np.nan
    rows = rows.reindex(columns=table.SHARED_COLS).reset_index(drop=True)
    return Sheet(str(path), name, rows, sha256, no_keys, no_games)


# -----------------------
# parsed rows (fast mode)
# -----------------------

def _store_path(paths, sheet_path):
    digest = hashlib.sha1(str(pathlib.Path(sheet_path).resolve()).lower().encode("utf-8")).hexdigest()[:16]
    return paths.working / STORE_FOLDER / f"{digest}.pkl"


def _load_store(store):
    try:
        with open(store, "rb") as f:
            entry = pickle.load(f)
        return entry if isinstance(entry, dict) and entry.get("version") == INGEST_VERSION else None
    except Exception:                       # missing, corrupt, or pickled by another pandas version: re-read
        return None


def _save_store(store, entry):
    try:
        store.parent.mkdir(parents=True, exist_ok=True)
        tmp = store.with_suffix(".tmp")
        with open(tmp, "wb") as f:
            pickle.dump(entry, f, protocol=pickle.HIGHEST_PROTOCOL)
        tmp.replace(store)
    except OSError:
        pass


# a sheet's rows, from the store when the sheet hasn't changed (size + time, then SHA-256)
def load_sheet(sheet_path, paths):
    path = pathlib.Path(sheet_path)
    stat = path.stat()
    store = _store_path(paths, path)
    entry = _load_store(store)
    if entry is not None and entry.get("path") == str(path):
        if (entry["size"], entry["mtime"]) == (stat.st_size, stat.st_mtime_ns):
            return entry["sheet"]
        sha256 = _sha256(path)
        if sha256 == entry["sheet"].sha256:
            entry.update(size=stat.st_size, mtime=stat.st_mtime_ns)
            _save_store(store, entry)
            return entry["sheet"]
    else:
        sha256 = None
    sheet = read_sheet(path, sha256)
    _save_store(store, {"version": INGEST_VERSION, "path": str(path), "size": stat.st_size,
                        "mtime": stat.st_mtime_ns, "sheet": sheet})
    return sheet


# every sheet in FRETWORK_SHEETS -> ([Sheet], [skip lines]): a missing or locked sheet is skipped
def load(settings, paths):
    sheets, skipped = [], []
    for sheet_path in sheet_paths(settings):
        if not pathlib.Path(sheet_path).is_file():
            skipped.append(f"Sheet not found, skipped: {sheet_path}")
            continue
        try:
            sheets.append(load_sheet(sheet_path, paths))
        except PermissionError:
            skipped.append(f"Sheet can't be read, skipped: {sheet_path}")
    return sheets, skipped


# --------
# merging
# --------

def _split(series):
    return series.fillna("").astype(str).str.split()


# (row index, 'level|key') for every non-empty key of each row (hashes, then each copy key)
def _hash_keys(df):
    if df.empty:
        return pd.DataFrame({"row": pd.Series(dtype=object), "lk": pd.Series(dtype=str)})
    level = df["level"].astype(str)
    parts = []
    for col in HASH_COLS:
        if col in df:
            parts.append(pd.DataFrame({"row": df.index, "key": df[col].fillna("").astype(str).to_numpy(),
                                       "level": level.to_numpy()}))
    if "copy_keys" in df:
        copies = pd.DataFrame({"row": df.index, "key": _split(df["copy_keys"]).to_numpy(),
                               "level": level.to_numpy()}).explode("key")
        parts.append(copies)
    long = pd.concat(parts, ignore_index=True)
    long["key"] = long["key"].fillna("").astype(str).str.strip().str.lower()
    long = long[long["key"] != ""]
    return pd.DataFrame({"row": long["row"].to_numpy(), "lk": (long["level"] + "|" + long["key"]).to_numpy()})


def _id_keys(df, by_level=True):
    if df.empty or "rb_song_id" not in df:
        return pd.DataFrame({"row": pd.Series(dtype=object), "lk": pd.Series(dtype=str)})
    ids = _song_ids(df["rb_song_id"])
    keep = ids != ""
    lk = (df.loc[keep, "level"].astype(str) + "|" + ids[keep]) if by_level else ids[keep]
    return pd.DataFrame({"row": df.index[keep], "lk": lk.to_numpy()})


# a game's view of the sheet rows: Clone Hero / YARG by games, RB3 rows with a song id
def _in_view(rows, game):
    if game == "rb3":
        return rows[_song_ids(rows["rb_song_id"]) != ""]
    return table.rows_for_game(rows, game)


# the library and unanalyzed tables with the sheets' charts merged in, for one game's report
#   game          'ch', 'yarg' or 'rb3'
#   game_roots    the game's song folders (CH / YARG): the cache's charts outside them don't hide a sheet's
#   rb3_library   RB3 runs: the RB3 cache's library table, which wins over everything
def merge(game, library, unanalyzed, sheets, game_roots=None, rb3_library=None):
    result = Merged(list(sheets))
    if not sheets:
        return library, unanalyzed, result
    rb3 = game == "rb3"
    if rb3:
        cache_keys = set(_id_keys(library)["lk"])
        rb3_ids = set(_id_keys(rb3_library, by_level=False)["lk"]) if rb3_library is not None else set()
        cache_d = {}
    else:
        view = table.rows_for_game(library, game, game_roots)
        long = _hash_keys(view)
        cache_keys = set(long["lk"])
        d = pd.to_numeric(view["D"], errors="coerce") if "D" in view else pd.Series(np.nan, index=view.index)
        cache_d = dict(zip(long["lk"], d.reindex(long["row"]).to_numpy()))
        rb3_ids = set()

    taken, kept = set(), []
    for sheet in sheets:
        rows = _in_view(sheet.rows, game)
        if rows.empty:
            continue
        long = _id_keys(rows) if rb3 else _hash_keys(rows)
        hit_cache = long[long["lk"].isin(cache_keys)]
        hit_sheet = long[long["lk"].isin(taken)]
        cached_paths = set(rows.loc[hit_cache["row"].unique(), "song_path"])
        if rb3 and rb3_ids:
            ids = _song_ids(rows["rb_song_id"])
            cached_paths |= set(rows.loc[ids.isin(rb3_ids), "song_path"])
        earlier_paths = set(rows.loc[hit_sheet["row"].unique(), "song_path"]) - cached_paths
        in_cache = rows["song_path"].isin(cached_paths)
        result.dropped += int(in_cache.sum())

        if not rb3 and len(hit_cache):
            first = hit_cache.drop_duplicates("row")
            sheet_d = pd.to_numeric(rows.loc[first["row"], "D"], errors="coerce").to_numpy()
            cached = np.array([cache_d.get(k, np.nan) for k in first["lk"]], dtype=float)
            differs = np.abs(sheet_d - np.round(cached, 2)) > D_TOLERANCE
            result.d_differs[sheet.name] = int(np.nansum(differs & ~np.isnan(sheet_d) & ~np.isnan(cached)))

        mine = rows[~in_cache & ~rows["song_path"].isin(earlier_paths)]
        if mine.empty:
            continue
        kept.append(mine)
        taken |= set((_id_keys(mine) if rb3 else _hash_keys(mine))["lk"])

    if not kept:
        return library, unanalyzed, result
    added = pd.concat(kept, ignore_index=True)
    result.added = len(added)
    merged = pd.concat([library, added], ignore_index=True, sort=False)
    return merged, _without_matched(unanalyzed, added), result


# unanalyzed rows a kept sheet chart covers
def _without_matched(unanalyzed, added):
    if unanalyzed is None or unanalyzed.empty:
        return unanalyzed
    covered = set(_hash_keys(added)["lk"])
    long = _hash_keys(unanalyzed)
    drop = set(long.loc[long["lk"].isin(covered), "row"])
    return unanalyzed.drop(index=list(drop)) if drop else unanalyzed