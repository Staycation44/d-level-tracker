"""
TABLE: fretwork ANALYZE modified to build the library csv from the cache

One row per song per level for lead guitar (Easy to Expert), written to working/library.csv

other outputs:
    flags.csv                 duplicate charts, charts with no notes, copies with different scoring settings
    unanalyzed.csv            every song with no row at a level, with its checksums + why

Columns
    identity     song_path, md5, md5_alt, sha1, sha1_alt, level
    metadata     title, artist, charter, release
                 rb_song_id: a Rock Band song's numeric song_id (an update's when it has one), the key RB3 saves
                 scores under - blank for other songs and for a symbol song_id
    chart        note_count, duration_s, sp_phrases
    difficulty   D (fretwork formula calc)
    position     song_tier (Expert CalcTier)
    Clone Hero   clonehero_base_score, clonehero_score_3-7, clonehero_fc_no_sp, clonehero_fc_no_sp_stars, clonehero_solo_bonus_max
    YARG         yarg_note_count (excl BRE notes), yarg_base_score, yarg_fc_no_sp, yarg_solo_bonus_max,
                 yarg_sp_presence (unison / sp / none: scales the star cutoffs on builds that do),
                 yarg_score_1-5, yarg_score_gold (unscaled cutoffs)
    Rock Band 3  rb3_base_score, rb3_fc_no_sp, rb3_bonus_max: Rock Band songs (an rb_song_id) only, blank otherwise;
                 the RB3 report works the star cutoffs out from them (rb3/scoring_rb3.py)
    provenance   cache_sha256
    games        the games that load the song: 'ch yarg', or 'yarg' (rb3con, extracted packs)
    copies       found_at (where the walk found the song), copy_keys (D5s and SHA-1s)

Each game reads the table through its own view using the game specific values
A game's view keeps only the songs in its own song folders

HASHES: MD5 for CH / SHA1 for YARG
"""

import builtins
import concurrent.futures
import csv
import os
import pathlib

import pandas as pd
import tqdm

from d_level.clonehero import scoring_ch
from d_level.config import PATHS
from d_level.errors import MissingInputError
from d_level.levels import LEVELS
from d_level.library import cache
from d_level.library.fretwork.formulas import fret_density, fret_formula
from d_level.library.fretwork.parsers import pool
from d_level.rb3 import scoring_rb3
from d_level.yarg import scoring_yarg

# Table version history:
# 1     increment for new scoring rules as needed (expecting gold star thresholds for YARG)
# 2     YARG: float32 cutoffs, yarg_solo_bonus_max + yarg_sp_presence for SP-scaled cutoffs (knew it was coming)
# 3     rb_song_id (library and unanalyzed)
# 4     RB3 scoring: rb3_base_score, rb3_fc_no_sp, rb3_bonus_max for Rock Band songs
TABLE_VERSION = 4

PARALLEL_MIN = 40

# scoring data, in library-table order
CH_COLS = ("clonehero_base_score", "clonehero_score_3", "clonehero_score_4", "clonehero_score_5", "clonehero_score_6",
           "clonehero_score_7", "clonehero_fc_no_sp", "clonehero_fc_no_sp_stars", "clonehero_solo_bonus_max")

YARG_COLS = ("yarg_note_count", "yarg_base_score", "yarg_fc_no_sp", "yarg_solo_bonus_max", "yarg_sp_presence",
             "yarg_score_1", "yarg_score_2", "yarg_score_3", "yarg_score_4", "yarg_score_5", "yarg_score_gold")

RB3_COLS = ("rb3_base_score", "rb3_fc_no_sp", "rb3_bonus_max")

SCORE_COLS = ("sp_phrases", *CH_COLS, *YARG_COLS, *RB3_COLS)

SHARED_COLS = [
    "song_path", "md5", "md5_alt", "sha1", "sha1_alt", "level",
    "title", "artist", "charter", "release", "rb_song_id",
    "note_count", "duration_s",
    "D",
    "song_tier",
    *SCORE_COLS,
    "cache_sha256",
    "games",
    "found_at", "copy_keys",
]

FLAG_COLUMNS = ["flag", "song_path", "level", "md5", "detail"]
UNANAL_COLS = ["song_path", "level", "md5", "md5_alt", "sha1", "sha1_alt",
               "title", "artist", "charter", "rb_song_id", "reason", "error", "message", "games", "found_at",
               "copy_keys"]

# the games that load a song
ALL_GAMES = "ch yarg"
CONTAINER_GAMES = {"rb3con": "yarg", "rbdta": "yarg"}

# found_at holds several paths: '|' can't be in a Windows path
PATH_SEP = "|"

# song_path of a fretwork sheet's chart
SHEET_PREFIX = "sheet:"


def games_for(song):
    return CONTAINER_GAMES.get(song.get("container"), ALL_GAMES)


# the song's found_at, then each copy's found_at and path
def found_at_text(song):
    paths = [song.get("found_at") or song.get("song_path") or ""]
    for copy in song.get("copies") or ():
        paths += [copy.get("found_at") or "", copy.get("path") or ""]
    return PATH_SEP.join(dict.fromkeys(p for p in paths if p))


# every copy's MD5s and SHA-1s (the .sng container MD5 included), minus the row's own keys
def copy_keys(song, own=()):
    own = {k for k in own if k}
    keys = [value for copy in song.get("copies") or () for value in (copy.get("checksums") or {}).values()]
    return " ".join(k for k in dict.fromkeys(keys) if k and k not in own)


def _norm(path):
    return os.path.normcase(os.path.normpath(str(path).split("::", 1)[0]))


# a boolean per row: any of the row's paths under one of the game's folders
def _under(df, game_roots):
    roots = [_norm(root) for root in game_roots]
    memo = {}

    def inside(path):
        if path not in memo:
            p = _norm(path)
            memo[path] = any(p == r or p.startswith(r.rstrip("\\/") + os.sep) for r in roots)
        return memo[path]

    songs = df["song_path"].fillna("").astype(str) if "song_path" in df else pd.Series("", index=df.index)
    found = df["found_at"].fillna("").astype(str) if "found_at" in df else pd.Series("", index=df.index)
    return pd.Series([any(inside(p) for p in [song, *found_at.split(PATH_SEP)] if p)
                      for song, found_at in zip(songs, found)], index=df.index, dtype=bool)


# a game's rows of the library / unanalyzed table
def rows_for_game(df, game, game_roots=None):
    if "games" in df.columns:
        df = df[df["games"].fillna(ALL_GAMES).astype(str).str.split().map(lambda names: game in names).astype(bool)]
    if game_roots is None:
        return df
    return df[_under(df, game_roots) | is_sheet_row(df)]


# a boolean per row
def is_sheet_row(df):
    if "song_path" not in df or df.empty:
        return pd.Series(False, index=df.index, dtype=bool)
    return df["song_path"].fillna("").astype(str).str.startswith(SHEET_PREFIX).astype(bool)

# why a song has no row
NO_PART, UNREADABLE, PARSE_FAILED = "No part", "Unreadable file", "Parse failed"

CACHE_PART = "guitar"

def workers():
    return max((os.cpu_count() or 2) - 1, 1)


# progress bar
def _progress(items, total, desc, unit="song"):
    return tqdm.tqdm(items, total=total, desc=desc, unit=unit, leave=False, disable=None)


# ----------
# identity
# ----------

def _pair(checksums, parsed, candidates, prefix=""):
    alt = next((checksums[prefix + k] for k in candidates if k != parsed and prefix + k in checksums), "")
    return checksums.get(prefix + parsed, ""), alt

def md5_pair(song):
    return _pair(song.get("checksums") or {}, f"notes.{song['source_format']}", ("notes.mid", "notes.chart", "sng"))

def sha1_pair(song):
    return _pair(song.get("checksums") or {}, f"notes.{song['source_format']}", ("notes.mid", "notes.chart"),
                 "sha1:")

def unparsed_pair(checksums, prefix=""):
    parsed = "notes.mid" if checksums.get(prefix + "notes.mid") else "notes.chart"
    return _pair(checksums, parsed, ("notes.chart",), prefix)


# -----------
# difficulty
# -----------

def chart_metrics(entry):
    metrics = fret_density.calc_metrics(entry["notes"])
    if metrics is None:
        return None
    return metrics, fret_formula.calc_nvcov(metrics)


# --------
# scoring
# --------

# CH / YARG scoring parts, and RB3's for a Rock Band song (one with a song id)
def score_columns(entry, song):
    if "ticks" not in entry or not song.get("timing"):
        return {c: None for c in SCORE_COLS}
    args = (entry, song["timing"], song["source_format"], song.get("chart_settings"))
    facts = {**scoring_ch.chart_score(*args), **scoring_yarg.chart_score(*args, other_sp=song.get("other_sp"))}
    if song.get("rb3"):
        facts.update(scoring_rb3.chart_score(entry, song["timing"]))
    return {c: facts.get(c) for c in SCORE_COLS}


# copies whose song.ini scoring settings differ from the kept song's -> flag rows (scored with the kept song's)
def copy_settings_flags(song_path, song, md5):
    mine = song.get("settings") or {}
    flags = []
    for copy in song.get("copies") or ():
        theirs = copy.get("settings") or {}
        differ = sorted(k for k in set(mine) | set(theirs) if (mine.get(k) or None) != (theirs.get(k) or None))
        if differ:
            detail = ", ".join(f"{k} {theirs.get(k) or '-'} (kept: {mine.get(k) or '-'})" for k in differ)
            flags.append(("CopySettings", song_path, "", md5,
                          f"copy {copy.get('path')} has different song.ini scoring settings: {detail} - "
                          f"scored with the kept copy's"))
    return flags


# -------------------
# per-chart details
# --------------------

SONG_KEYS = ("timing", "source_format", "chart_settings", "other_sp")

def _song_parts(job):
    song_path, song, wanted = job
    return song_path, {level: score_columns(song["lead"][level], song) for level in wanted}


def chart_parts(songs, n_workers=1):
    jobs = []
    for song_path, song in sorted(songs.items()):
        charted = song["instruments"].get(CACHE_PART) or {}
        wanted = [lvl for lvl in LEVELS if lvl in charted]
        if wanted:
            slim = {k: song[k] for k in SONG_KEYS if k in song}
            slim["lead"] = {lvl: charted[lvl] for lvl in wanted}
            slim["rb3"] = (song.get("meta") or {}).get("SongId") is not None
            jobs.append((song_path, slim, wanted))

    def scored(results):
        return dict(_progress(results, len(jobs), "Chart scores"))

    if n_workers <= 1 or len(jobs) < PARALLEL_MIN:
        return scored(map(_song_parts, jobs))
    chunk = max(1, len(jobs) // (n_workers * 8))
    if pool.current() is not None:
        return scored(pool.current().map(_song_parts, jobs, chunksize=chunk))
    with concurrent.futures.ProcessPoolExecutor(max_workers=n_workers) as executor:
        return scored(executor.map(_song_parts, jobs, chunksize=chunk))


# --------------------
# songs without a row
# --------------------

def _file_error(kind):
    cls = getattr(builtins, kind, None)
    return isinstance(cls, type) and issubclass(cls, (OSError, EOFError))


def classify_failure(errors):
    kinds = {k for k, _ in errors}
    text = " ".join(m for _, m in errors)
    if "No recognized instrument" in text or "Available tracks" in text:
        return NO_PART
    if any(_file_error(kind) for kind in kinds):
        return UNREADABLE
    return PARSE_FAILED


def unanalyzed(built, analyzed_paths):
    def row(song_path, song, level, md5s, sha1s, reason, error, message):
        meta = song["meta"]
        return {"song_path": song_path, "level": level,
                "md5": md5s[0], "md5_alt": md5s[1], "sha1": sha1s[0], "sha1_alt": sha1s[1],
                "title": meta.get("Name"), "artist": meta.get("Artist"), "charter": meta.get("Charter"),
                "rb_song_id": meta.get("SongId"),
                "reason": reason, "error": error, "message": message, "games": games_for(song),
                "found_at": found_at_text(song), "copy_keys": copy_keys(song, (*md5s, *sha1s))}

    out = []
    for level in LEVELS:
        done = analyzed_paths.get(level, set())
        for song_path, song in sorted(built["songs"].items()):
            if song_path not in done:
                out.append(row(song_path, song, level, md5_pair(song), sha1_pair(song), NO_PART,
                               "", f"no {level} guitar chart"))
        for song_path, song in sorted((built.get("unparsed") or {}).items()):
            checksums = song.get("checksums") or {}
            errors = song.get("errors") or []
            out.append(row(song_path, song, level, unparsed_pair(checksums),
                           unparsed_pair(checksums, "sha1:"), classify_failure(errors),
                           "; ".join(sorted({k for k, _ in errors})), " | ".join(m for _, m in errors)[:500]))
    return out


# ---------
# analyze
# ---------

def analyze(built, cache_entry, n_workers=1):
    parts = chart_parts(built["songs"], n_workers)
    rows, flags = [], []
    seen_md5 = {}

    songs = sorted(built["songs"].items())
    for song_path, song in _progress(songs, len(songs), "Chart difficulty"):
        md5, md5_alt = md5_pair(song)
        sha1, sha1_alt = sha1_pair(song)
        flags.extend(copy_settings_flags(song_path, song, md5))
        meta = song["meta"]
        charted = song["instruments"].get(CACHE_PART, {})
        if not charted:
            continue
        expert = charted.get("expert")
        expert_calc = chart_metrics(expert) if expert else None
        tier = fret_formula.calc_tier(expert_calc[1]["D"]) if expert_calc is not None else None
        found_at, keys = found_at_text(song), copy_keys(song, (md5, md5_alt, sha1, sha1_alt))

        for level in LEVELS:
            entry = charted.get(level)
            if entry is None:
                continue
            calc = expert_calc if level == "expert" else chart_metrics(entry)
            if calc is None:
                flags.append(("NoNotes", song_path, level, md5, "chart has no notes"))
                continue
            metrics, nvcov = calc
            duplicate_of = seen_md5.setdefault((md5, level), song_path) if md5 else song_path
            if duplicate_of != song_path:
                flags.append(("DuplicateChart", song_path, level, md5, f"same notes file as {duplicate_of}; counted once"))
            rows.append({
                "song_path": song_path,
                "md5": md5, "md5_alt": md5_alt, "sha1": sha1, "sha1_alt": sha1_alt,
                "level": level,
                "title": meta.get("Name"), "artist": meta.get("Artist"), "charter": meta.get("Charter"),
                "release": meta.get("Release"), "rb_song_id": meta.get("SongId"),
                "note_count": metrics["NoteCount"],
                "duration_s": metrics["DurationS"],
                "D": nvcov["D"], "song_tier": tier,
                **parts[song_path][level],
                "cache_sha256": cache_entry.get("sha256", ""),
                "games": games_for(song),
                "found_at": found_at, "copy_keys": keys,
            })


    analyzed_paths = {}
    for r in rows:
        analyzed_paths.setdefault(r["level"], set()).add(r["song_path"])
    missing = unanalyzed(built, analyzed_paths)

    rows.sort(key=lambda r: (LEVELS.index(r["level"]), -r["D"], r["song_path"]))
    summary = {
        "songs": len(built["songs"]),
        "rows": len(rows),
        "flags": {kind: sum(f[0] == kind for f in flags) for kind in sorted({f[0] for f in flags})},
        "unanalyzed": {reason: sum(m["reason"] == reason for m in missing) for reason in (NO_PART, UNREADABLE, PARSE_FAILED)},
        "_unanalyzed": missing,
    }
    return rows, flags, summary


def _write(path, columns, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(columns)
        for row in rows:
            writer.writerow([row.get(c) for c in columns] if isinstance(row, dict) else list(row))
    tmp.replace(path)


# -----------------
# table read/write
# -----------------

def read_library(path):
    df = pd.read_csv(path, dtype={'md5': str, 'md5_alt': str, 'sha1': str, 'sha1_alt': str,
                                  'release': str, 'title': str, 'artist': str, 'rb_song_id': str,
                                  'charter': str, 'games': str, 'found_at': str, 'copy_keys': str})
    for col in ('title', 'artist', 'charter', 'release', 'rb_song_id', 'found_at', 'copy_keys'):
        if col in df:
            df[col] = df[col].fillna('')
    return df


def read_unanalyzed(path):
    if not pathlib.Path(path).exists():
        return pd.DataFrame(columns=UNANAL_COLS)
    return pd.read_csv(path, dtype=str).fillna('')


def _header(path):
    with open(path, newline="", encoding="utf-8") as f:
        return next(csv.reader(f), [])


def _levels(path):
    return set(pd.read_csv(path, usecols=["level"], dtype=str)["level"].dropna())

# why library needs updates
def table_stale(library="main", paths=PATHS):
    library_path = paths.table("library", library)
    unanalyzed_path = paths.table("unanalyzed", library)
    if not library_path.exists():
        return "no library table yet"
    if not unanalyzed_path.exists():
        return "no unanalyzed table yet"
    if _header(library_path) != SHARED_COLS or _header(unanalyzed_path) != UNANAL_COLS:
        return "library table written by another version"
    levels = _levels(library_path) | _levels(unanalyzed_path)
    if levels and set(LEVELS) != levels:            # an empty library has no levels to cover
        return "the library table doesn't cover every level yet"
    return ""

# the library table from the song cache -> its summary (rows, flags, unanalyzed counts)
def run(library="main", paths=PATHS, quiet=False):
    loaded = cache.load(library, paths)
    if loaded is None:
        raise MissingInputError("No song cache yet - run the update")
    songs, entry = loaded
    library_path = paths.table("library", library)
    flags_path = paths.table("flags", library)
    unanalyzed_path = paths.table("unanalyzed", library)
    rows, flags, summary = analyze(songs, entry, n_workers=workers())
    _write(library_path, SHARED_COLS, rows)
    _write(flags_path, FLAG_COLUMNS, flags)
    _write(unanalyzed_path, UNANAL_COLS, summary.pop("_unanalyzed"))
    cache.record_table(library, entry.get("sha256"), TABLE_VERSION, paths)
    if not quiet:
        print(f"{summary['rows']:,} charts from {summary['songs']:,} songs -> {library_path}")
        for kind, n in summary["flags"].items():
            print(f"    {kind}: {n}")
        print("    without a row: " + ", ".join(f"{n} {reason.lower()}" for reason, n in summary["unanalyzed"].items()))
        print(f"    flags: {flags_path}")
    return summary