"""
TABLE: fretwork ANALYZE modified to build the library csv from the cache

One row per song per level for lead guitar (Easy to Expert), written to working/library.csv

other outputs:
    yarg_library.csv          for a separate YARG library, when defined
    flags.csv                 duplicate charts, charts with no notes
    unanalyzed.csv            every song with no row at a level, with its checksums + why

Columns
    identity     song_path, md5, md5_alt, sha1, sha1_alt, level
    metadata     title, artist, charter, release, ini_diff
    chart        note_count, duration_s, sp_phrases
    difficulty   D (fretwork formula calc), remap_diff
    position     song_tier (Expert CalcTier)
    Clone Hero   clonehero_base_score, clonehero_score_3-7, clonehero_fc_no_sp, clonehero_fc_no_sp_stars, clonehero_solo_bonus_max
    YARG         yarg_note_count (excl BRE notes), yarg_base_score, yarg_fc_no_sp, yarg_score_1-5, yarg_score_gold
    provenance   cache_sha256
    games        the games that load the song: 'clonehero yarg', or 'yarg' (rb3con, extracted packs)

Each game reads the table through its own view using the game specific values

HASHES: MD5 for CH / SHA1 for YARG
"""

import concurrent.futures
import csv
import os
import pathlib

import pandas as pd

from d_level.clonehero import scoring_ch
from d_level.config import PATHS
from d_level.errors import MissingInputError
from d_level.levels import LEVELS
from d_level.library import cache
from d_level.library.fretwork.formulas import fret_density, fret_formula
from d_level.yarg import scoring_yarg

PARALLEL_MIN = 40

# scoring data, in library-table order
CH_COLS = ("clonehero_base_score", "clonehero_score_3", "clonehero_score_4", "clonehero_score_5", "clonehero_score_6",
           "clonehero_score_7", "clonehero_fc_no_sp", "clonehero_fc_no_sp_stars", "clonehero_solo_bonus_max")

YARG_COLS = ("yarg_note_count", "yarg_base_score", "yarg_fc_no_sp", "yarg_score_1", "yarg_score_2", "yarg_score_3",
             "yarg_score_4", "yarg_score_5", "yarg_score_gold")

SCORE_COLS = ("sp_phrases", *CH_COLS, *YARG_COLS)

SHARED_COLS = [
    "song_path", "md5", "md5_alt", "sha1", "sha1_alt", "level",
    "title", "artist", "charter", "release", "ini_diff",
    "note_count", "duration_s",
    "D", "remap_diff",
    "song_tier",
    *SCORE_COLS,
    "cache_sha256",
    "games",
]

FLAG_COLUMNS = ["flag", "song_path", "level", "md5", "detail"]
UNANAL_COLS = ["song_path", "level", "md5", "md5_alt", "sha1", "sha1_alt",
                      "title", "artist", "charter", "reason", "error", "message", "games"]

# the games that load a song
ALL_GAMES = "clonehero yarg"
CONTAINER_GAMES = {"rb3con": "yarg", "rbdta": "yarg"}


def games_for(song):
    return CONTAINER_GAMES.get(song.get("container"), ALL_GAMES)


# a game's rows of the library / unanalyzed table (a table without the column is every game's)
def rows_for_game(df, game):
    if "games" not in df.columns:
        return df
    return df[df["games"].fillna(ALL_GAMES).astype(str).str.split().map(lambda names: game in names)]

# why a song has no row
NO_PART, UNREADABLE, PARSE_FAILED = "No part", "Unreadable file", "Parse failed"

CACHE_PART = "guitar"

def workers():
    return max((os.cpu_count() or 2) - 1, 1)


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

# CH / YARG scoring parts
def score_columns(entry, song):
    if "ticks" not in entry or not song.get("timing"):
        return {c: None for c in SCORE_COLS}
    args = (entry, song["timing"], song["source_format"], song.get("chart_settings"))
    facts = {**scoring_ch.chart_score(*args), **scoring_yarg.chart_score(*args)}
    return {c: facts[c] for c in SCORE_COLS}


# -------------------
# per-chart details
# --------------------

SONG_KEYS = ("timing", "source_format", "chart_settings")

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
            jobs.append((song_path, slim, wanted))
    if n_workers <= 1 or len(jobs) < PARALLEL_MIN:
        return dict(map(_song_parts, jobs))
    chunk = max(1, len(jobs) // (n_workers * 8))
    with concurrent.futures.ProcessPoolExecutor(max_workers=n_workers) as pool:
        return dict(pool.map(_song_parts, jobs, chunksize=chunk))


# --------------------
# songs without a row
# --------------------

def classify_failure(errors):
    kinds = {k for k, _ in errors}
    text = " ".join(m for _, m in errors)
    if "No recognized instrument" in text or "Available tracks" in text:
        return NO_PART
    if kinds & {"EOFError", "OSError"}:
        return UNREADABLE
    return PARSE_FAILED


def unanalyzed(built, analyzed_paths):
    def row(song_path, song, level, md5s, sha1s, reason, error, message):
        meta = song["meta"]
        return {"song_path": song_path, "level": level,
                "md5": md5s[0], "md5_alt": md5s[1], "sha1": sha1s[0], "sha1_alt": sha1s[1],
                "title": meta.get("Name"), "artist": meta.get("Artist"), "charter": meta.get("Charter"),
                "reason": reason, "error": error, "message": message, "games": games_for(song)}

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

    for song_path, song in sorted(built["songs"].items()):
        md5, md5_alt = md5_pair(song)
        sha1, sha1_alt = sha1_pair(song)
        meta = song["meta"]
        charted = song["instruments"].get(CACHE_PART, {})
        if not charted:
            continue
        expert = charted.get("expert")
        expert_calc = chart_metrics(expert) if expert else None
        remap = tier = None
        if expert_calc is not None:
            remap, tier = fret_formula.anchor_remap_tier(expert_calc[0])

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
                "release": meta.get("Release"),
                "ini_diff": (meta.get("Difficulty") or {}).get(CACHE_PART),
                "note_count": metrics["NoteCount"],
                "duration_s": metrics["DurationS"],
                "D": nvcov["D"], "remap_diff": remap, "song_tier": tier,
                **parts[song_path][level],
                "cache_sha256": cache_entry.get("sha256", ""),
                "games": games_for(song),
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
                                  'ini_diff': str, 'release': str, 'title': str, 'artist': str, 
                                  'charter': str, 'games': str})
    for col in ('title', 'artist', 'charter', 'release'):
        df[col] = df[col].fillna('')
    return df


def read_unanalyzed(path):
    if not pathlib.Path(path).exists():
        return pd.DataFrame(columns=UNANAL_COLS)
    return pd.read_csv(path, dtype=str).fillna('')


def cache_sha(path):
    path = pathlib.Path(path)
    if not path.exists():
        return None
    with open(path, newline="", encoding="utf-8") as f:
        row = next(csv.DictReader(f), None)
    return row.get("cache_sha256") if row else None


def _header(path):
    with open(path, newline="", encoding="utf-8") as f:
        return next(csv.reader(f), [])

# why library needs updates
def table_stale(library="main", paths=PATHS):
    library_path = paths.table("library", library)
    unanalyzed_path = paths.table("unanalyzed", library)
    if not library_path.exists():
        return "no library table yet"
    if not unanalyzed_path.exists():
        return "no unanalyzed table yet"
    if _header(library_path) != SHARED_COLS:
        return "library table written by another version"
    if set(LEVELS) != set(read_library(library_path)["level"]) | set(read_unanalyzed(unanalyzed_path)["level"]):
        return "the library table doesn't cover every level yet"
    return ""

# library main / yarg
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
    if not quiet:
        print(f"{summary['rows']:,} charts from {summary['songs']:,} songs -> {library_path}")
        for kind, n in summary["flags"].items():
            print(f"    {kind}: {n}")
        print("    without a row: " + ", ".join(f"{n} {reason.lower()}" for reason, n in summary["unanalyzed"].items()))
        print(f"    flags: {flags_path}")
    return library_path, flags_path, summary