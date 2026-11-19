"""
SCORE_MODEL: the one shape both games' scores are read into

A SongScore is one chart under the checksum (MD5 for CH / SHA1 for YARG)
keyed to the library view and joined by checksum

A ScoreEntry's code is the instrument code and EMHX level code

SNAPSHOTS: each game's score history, listed and loaded the same way for both games

    snapshots/clonehero/scoredata_<time>.bin.gz                                 clonehero/game_ch.py saves these
    snapshots/yarg_nightly/yarg_<time>.db.gz (or yarg_release/, or yarg/)       yarg/game_yarg.py saves these

A snapshot is dated by its name and is a complete archive of the scoring file
each is parsed on demand by its game's module, and written by write_gz below

A snapshot that can't be read (a damaged file, or a format this version doesn't know) is left out of the history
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
    percent_raw: int        # % field as stored (356 for an FC)
    speed: int              # song speed for the score in % (100 = normal)
    stars: int              # raw 0-7
    flag: int
    score: int


@dataclasses.dataclass(frozen=True)
class SongScores:
    key: str                # the checksum - CH MD5, YARG SHA1 (lowercase hex)
    plays: int              # per chart across every instrument
    entries: tuple


@dataclasses.dataclass(frozen=True)
class ScoreFile:
    header: bytes
    songs: tuple
    # the module by game (scores_ch or scores_yarg)
    source: object = dataclasses.field(default=None, compare=False, repr=False)

    # {(key, code, difficulty): {score fields + plays}}, worked out once per ScoreFile for the report's many readers
    @functools.cached_property
    def lookup(self):
        lookup_entry = self.source.lookup_entry
        return {(song.key, e.code, e.difficulty): lookup_entry(song, e) for song in self.songs for e in song.entries}

    # {(code, difficulty): {key: score entry}}, filled as each scope is first asked for (progress/join.scope_scores)
    @functools.cached_property
    def scopes(self):
        return {}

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
    reader: object = None       # the snapshot reader to read the history with, once the scores have settled it
                                # (YARG: the profile's player Ids); None: the game's own


# -----------
# snapshots
# -----------

# parsed snapshots, by path/file stamps
# a report run reads each several times
_LOADED = {}


@dataclasses.dataclass(frozen=True)
class Snapshot:
    path: pathlib.Path
    taken: datetime.datetime
    reader: object = dataclasses.field(compare=False, repr=False)

    def read_bytes(self):
        with gzip.open(self.path, "rb") as f:
            return f.read()

    def load(self):
        st = self.path.stat()
        key = (str(self.path), st.st_mtime_ns, st.st_size, self.reader.stamp(self))
        if key not in _LOADED:
            _LOADED[key] = self.reader.parse(self)
        return _LOADED[key]

    def sha256(self):
        return hashlib.sha256(self.read_bytes()).hexdigest()


def taken_from(name, prefix, suffix):
    m = re.fullmatch(re.escape(prefix) + r"(\d{4}-\d{2}-\d{2})T(\d{4})(\d{2})?" + re.escape(suffix), name)
    if not m:
        return None
    day, hhmm, ss = m.groups()
    return datetime.datetime.strptime(f"{day}T{hhmm}{ss or '00'}", "%Y-%m-%dT%H%M%S")


def list_snapshots(folder, reader):
    folder = pathlib.Path(folder)
    if not folder.is_dir():
        return []
    found = [Snapshot(p, t, reader) for p in folder.iterdir() if (t := reader.taken(p.name)) is not None]
    return sorted(found, key=lambda s: (s.taken, s.path.name))


def newest(folder, reader):
    snaps = list_snapshots(folder, reader)
    return snaps[-1] if snaps else None


# what reading a snapshot can raise when the file is damaged or in a format this version doesn't know: each game's
# format error is a ValueError; gzip and file errors; SQLite's own
READ_ERRORS = (ValueError, OSError, EOFError, sqlite3.Error, zlib.error)


# the newest snapshot that can be read -> (snapshot, read(snapshot)), or (None, None); 
# damaged ones are skipped
def newest_readable(folder, reader, read=None):
    for snap in reversed(list_snapshots(folder, reader)):
        try:
            return snap, (read or Snapshot.load)(snap)
        except READ_ERRORS:
            continue
    return None, None


# write a snapshot: source (bytes, or the path of a file to copy) gzipped to dest via a .tmp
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
def load_readable(snaps):
    kept, files, skipped = [], [], []
    for snap in snaps:
        try:
            sf = snap.load()
        except READ_ERRORS as exc:
            skipped.append((snap, str(exc) or type(exc).__name__))
            continue
        kept.append(snap)
        files.append(sf)
    return kept, files, skipped


# the warning line for snapshots load_readable left out ("" for none)
def skipped_warning(skipped):
    if not skipped:
        return ""
    names = ", ".join(snap.path.name for snap, _why in skipped[:3]) + (" ..." if len(skipped) > 3 else "")
    return (f"{len(skipped)} snapshot{'s' if len(skipped) != 1 else ''} couldn't be read, excluded from history: {names} ({skipped[0][1]})")

# YARG specifics - CH never saves an unchanged file
# YARG updates for other profile plays and for new plays with lower scores
def drop_empty_start(snaps, files):
    kept_s, kept_f = [], []
    for snap, sf in zip(snaps, files):
        if sf is None or not any(s.entries for s in sf.songs):
            if not kept_f:
                continue
        if kept_f and sf == kept_f[-1]:
            continue
        kept_s.append(snap)
        kept_f.append(sf)
    return kept_s, kept_f