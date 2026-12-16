"""
SCORE_MODEL: the one shape every game's scores are read into

A SongScore is one chart under its key (MD5 for CH / SHA1 for YARG / song id for RB3)
keyed to the library view and joined by checksum

A ScoreEntry's code is the instrument code and EMHX level code

SNAPSHOTS: each game's score history, listed the same way for every game

    snapshots/clonehero/scoredata_<time>.bin.gz                                 clonehero/game_ch.py saves these
    snapshots/yarg_nightly/yarg_<time>.db.gz (or yarg_release/, or yarg/)       yarg/game_yarg.py saves these
    snapshots/rb3/rb3_<time>.json.gz (the results read from the save)           rb3/game_rb3.py saves these

A snapshot is dated by its name and is a complete archive of the scoring file (RB3: of the results read from it),
written by write_gz below

HISTORY: one session per snapshot, read once per run by the game's history hook
    Clone Hero      each snapshot parsed (broken files skipped/excluded from history)
    YARG            scores.db holds every play with timestamps, so session can be built directly
    Rock Band 3     each snapshot parsed, like Clone Hero
"""

import dataclasses
import datetime
import functools
import gzip
import hashlib
import os
import pathlib
import platform
import re
import shutil
import sqlite3
import zlib

# lead guitar
LEAD = 0

# US date/time
def us_stamp(t):
    return f"{t.month}/{t.day}/{t.year} {t.strftime('%I').lstrip('0')}:{t:%M %p}"


@dataclasses.dataclass(frozen=True)
class ScoreEntry:
    code: int               # instrument code (LEAD: lead guitar)
    difficulty: int         # the level's index: 0 Easy to 3 Expert
    percent: int            # notes-hit %, 0-100 (FC sentinel converted and split below)
    fc: bool
    speed: int              # song speed for the score in % (100 = normal)
    stars: int              # raw 0-7
    score: int
    plays: int = None       # plays of this chart/song (depending on game)
    exact: float = None     # exact notes-hit %, YARG only
    preset: str = None      # engine preset, YARG only


@dataclasses.dataclass(frozen=True)
class SongScores:
    key: str                # the checksum - CH MD5, YARG SHA1 (lowercase hex)
    plays: int              # per chart across every instrument
    entries: tuple


@dataclasses.dataclass(frozen=True)
class ScoreFile:
    songs: tuple

    # {(key, code, difficulty): {score fields + plays}}, worked out once per ScoreFile for the report's many readers
    @functools.cached_property
    def lookup(self):
        return {(song.key, e.code, e.difficulty): {
            "score": e.score, "stars": e.stars, "pct": e.percent, "fc": e.fc, "speed": e.speed, "pct_exact": e.exact,
            "preset": e.preset, "plays": song.plays if e.plays is None else e.plays}
            for song in self.songs for e in song.entries}

    # {(code, difficulty): {key: score entry}}, filled as each scope is first asked for (progress/join.scope_scores)
    @functools.cached_property
    def scopes(self):
        return {}

# SPEEDUPS = False / exclude >100% speed plays
def without_speed_ups(score_file):
    if score_file is None:
        return None
    return dataclasses.replace(score_file, songs=tuple(
        dataclasses.replace(s, entries=tuple(e for e in s.entries if e.speed <= 100)) for s in score_file.songs))


# CH & YARG use a similar setup
def game_data_folder(company, product, mac_name):
    system = platform.system()
    home = pathlib.Path.home()
    if system == "Windows":
        return pathlib.Path(os.environ.get("USERPROFILE", home)) / "AppData" / "LocalLow" / company / product
    if system == "Darwin":
        return home / "Library" / "Application Support" / mac_name
    return home / ".config" / "unity3d" / company / product


@dataclasses.dataclass(frozen=True)
class Scores:
    score_file: ScoreFile
    note: str                   # source
    warning: str
    snapshot_dir: object        # snapshot folder
    info: dict = None           # YARG Specifics / CH None
    speed_ups: bool = True      # SPEEDUPS


# -----------
# snapshots
# -----------

@dataclasses.dataclass(frozen=True)
class Snapshot:
    path: pathlib.Path
    taken: datetime.datetime

    def read_bytes(self):
        with gzip.open(self.path, "rb") as f:
            return f.read()

    def sha256(self):
        return hashlib.sha256(self.read_bytes()).hexdigest()

# the score history for reports
@dataclasses.dataclass(frozen=True)
class History:
    sessions: tuple = ()        # [(taken, ScoreFile)], one per snapshot, oldest first: no empty start, no repeats
    days: tuple = ()            # YARG: [(the day's last play, ScoreFile)] from scores.db, between the snapshots
    skipped: tuple = ()         # [(snapshot, why)] that couldn't be read

    # every session's scores
    def files(self, current):
        files = [sf for _taken, sf in self.sessions]
        return files + [current] if not files or files[-1] != current else files

    # the newest two sessions' scores
    def last_two(self):
        return (self.sessions[-2][1], self.sessions[-1][1]) if len(self.sessions) >= 2 else None

# sessions in time order
def history(points, days=(), skipped=()):
    sessions = []
    for taken, sf in points:
        if not sessions and (sf is None or not any(s.entries for s in sf.songs)):
            continue
        if sessions and sf == sessions[-1][1]:
            continue
        sessions.append((taken, sf))
    return History(tuple(sessions), tuple(days), tuple(skipped))


def taken_from(name, prefix, suffix):
    m = re.fullmatch(re.escape(prefix) + r"(\d{4}-\d{2}-\d{2})T(\d{4})(\d{2})?" + re.escape(suffix), name)
    if not m:
        return None
    day, hhmm, ss = m.groups()
    return datetime.datetime.strptime(f"{day}T{hhmm}{ss or '00'}", "%Y-%m-%dT%H%M%S")


def list_snapshots(folder, taken):
    folder = pathlib.Path(folder)
    if not folder.is_dir():
        return []
    found = [Snapshot(p, t) for p in folder.iterdir() if (t := taken(p.name)) is not None]
    return sorted(found, key=lambda s: (s.taken, s.path.name))


def newest(folder, taken):
    snaps = list_snapshots(folder, taken)
    return snaps[-1] if snaps else None


# what reading a snapshot can raise when the file is damaged or in a format this version doesn't know: each game's
# format error is a ValueError / gzip and file errors / sqlite3 errors
READ_ERRORS = (ValueError, OSError, EOFError, sqlite3.Error, zlib.error)


# the newest snapshot that can be read -> (snapshot, read(snapshot)), or (None, None)
# damaged ones are skipped
def newest_readable(folder, taken, read):
    for snap in reversed(list_snapshots(folder, taken)):
        try:
            return snap, read(snap)
        except READ_ERRORS:
            continue
    return None, None


# write a snapshot: source gzipped to dest via a .tmp
# mtime is stamped inside the gzip and on the file when given
def write_gz(dest, source, inner_name, mtime=None):
    dest = pathlib.Path(dest)
    part = dest.with_name(dest.name + ".tmp")
    with open(part, "wb") as raw, gzip.GzipFile(filename=inner_name, mode="wb", fileobj=raw,
                                                mtime=None if mtime is None else int(mtime)) as gz:
        if isinstance(source, (bytes, bytearray)):
            gz.write(source)
        else:
            with open(source, "rb") as fh:
                shutil.copyfileobj(fh, gz)
    part.replace(dest)
    if mtime is not None:
        os.utime(dest, (mtime, mtime))
    return dest


# the snapshots that can be read -> (snapshots, their score files, [(snapshot, why)] left out)
def load_readable(snaps, parse):
    kept, files, skipped = [], [], []
    for snap in snaps:
        try:
            sf = parse(snap)
        except READ_ERRORS as exc:
            skipped.append((snap, str(exc) or type(exc).__name__))
            continue
        kept.append(snap)
        files.append(sf)
    return kept, files, skipped


# Clone Hero and RB3: one session per snapshot
def snapshot_history(scores, taken, parse):
    snaps = list_snapshots(scores.snapshot_dir, taken) if scores.snapshot_dir else []
    kept, files, skipped = load_readable(snaps, parse)
    if not scores.speed_ups:
        files = [without_speed_ups(sf) for sf in files]
    return history([(snap.taken, sf) for snap, sf in zip(kept, files)], skipped=skipped)


# Clone Hero and RB3: lifetime plays and playtime, plays are counted per song
def plays_and_seconds(score_file, _info, length):
    return (sum(s.plays for s in score_file.songs), sum(s.plays * length.get(s.key, 0.0) for s in score_file.songs))


# the parts with a score per song, so Session can tell when a play count rises for another part
def play_scopes(score_file):
    return {s.key: {(e.code, e.difficulty) for e in s.entries} for s in score_file.songs}


# a new snapshot's path, with seconds when the minute is taken
def new_path(folder, prefix, when, suffix):
    for fmt in ("%Y-%m-%dT%H%M", "%Y-%m-%dT%H%M%S"):
        path = folder / f"{prefix}{when.strftime(fmt)}{suffix}"
        if not path.exists():
            return path
    raise FileExistsError(f"two different snapshots for {when:%Y-%m-%d %H:%M:%S} in {folder}")


# the warning line for snapshots load_readable left out ("" for none)
def skipped_warning(skipped):
    if not skipped:
        return ""
    names = ", ".join(snap.path.name for snap, _why in skipped[:3]) + (" ..." if len(skipped) > 3 else "")
    return (f"{len(skipped)} snapshot{'s' if len(skipped) != 1 else ''} couldn't be read, excluded from history: {names} ({skipped[0][1]})")