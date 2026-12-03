"""
GAME (YARG): Specifics for a YARG derived report

The library table (library/table.py) holds both games' details
Report generation reads that through the game's view to get specifics (differences in scoring/star/note hash, etc)

YARG specifics:
    key, key_alt       sha1, sha1_alt (the notes file's SHA-1)
    note_count         yarg_note_count (notes outside a Big YARG Ending)
    base_score         yarg_base_score (1x), so a score / base is an average multiplier
    score_1-6          yarg_score_1-5 + yarg_score_gold (score_6)
    fc_no_sp           yarg_fc_no_sp score (a full combo, no Star Power)
    fc_no_sp_stars     stars that no sp full combo earns in YARG
    solo_bonus_max     0: YARG's thresholds already include the solo term

The unanalyzed table gets the same key columns
Only songs in YARG's own song folders are in its view

SNAPSHOTS: SQLite backups of YARG's scores.db, one per session (Backups is YARG's snapshot reader)

    snapshots/yarg_nightly/yarg_2026-10-18T2130.db.gz       one folder per launcher build, named by the newest play
    snapshots/yarg/                                         a portable download's scores, or YARG_DATA_PATH's

A backup is taken when the database has a play the newest backup doesn't, so a run with no new plays writes nothing.
List and load are shared in d_level/score_model.py

A profile's backups are read by player Id, so renaming a profile in YARG keeps its history

Each backup is unzipped and read once per run, whatever the number of profiles
"""

import dataclasses
import datetime
import gzip
import os
import pathlib
import shutil
import sqlite3
import tempfile

import numpy as np
import pandas as pd

from d_level import levels, score_model
from d_level.config import PATHS
from d_level.errors import LevelError, MissingInputError, SetupError
from d_level.library import table
from d_level.progress import join
from d_level.yarg import scores_yarg, scoring_yarg

GAME = "yarg"


def _num(df, col):
    return pd.to_numeric(df[col], errors="coerce") if col in df else pd.Series(np.nan, index=df.index)

# read library and unanalyzed tables, copy YARG columns into the view, return both as keyed dfs
# songs outside YARG's song folders are left out
def library_view(library, unanalyzed, game_roots=None):
    library = table.rows_for_game(library, GAME, game_roots)
    unanalyzed = table.rows_for_game(unanalyzed, GAME, game_roots)
    df = join.keyed(library, "sha1", "sha1_alt")
    df["note_count"] = _num(df, "yarg_note_count").fillna(_num(df, "note_count"))
    base = _num(df, "yarg_fc_no_sp")
    df["base_score"] = _num(df, "yarg_base_score")
    stored = {k: _num(df, f"yarg_score_{k}") for k in (1, 2, 3, 4, 5, "gold")}
    for k, scores in scoring_yarg.report_star_scores(stored).items():
        df[f"score_{k}"] = scores
    df["score_7"] = np.nan
    df["fc_no_sp"] = base
    limits = [scoring_yarg.thresholds_from_row(r) for r in df.to_dict("records")]
    df["fc_no_sp_stars"] = [scoring_yarg.stars_against(b, lim) for b, lim in zip(base, limits)]
    df["solo_bonus_max"] = 0
    return df, join.keyed(unanalyzed, "sha1", "sha1_alt", as_str=False)


def _has_db(info):
    return bool(info) and info.get('db') is not None

# date stamps from yarg scores.db
def history_days(info, score_file):
    if not _has_db(info):
        return ()
    days = scores_yarg.play_days(info['db'], info.get('player'))
    if not days or days[-1][1] != score_file:
        return ()
    return days

# yarg build/profile/engine for the report's caption
def caption(info, level):
    db, player = info['db'], info['player']
    name = (scores_yarg.player_name(db, player) or 'unnamed') if player else 'no plays yet'
    code = score_model.LEAD
    used = scores_yarg.presets_used(db, player, code, levels.index(level))
    total = sum(used.values())
    parts = ([f"{info['build']} build"] if info['build'] else []) + [f"profile {name}"]
    if used:
        main, n = next(iter(used.items()))
        parts.append(f"engine {scores_yarg.preset_name(main)} ({n:,} of {total:,} plays)")
    return "   |   ".join(parts)

# play time: five-fret guitar plays only
def plays_and_seconds(score_file, info, length):
    mine = [p for p in scores_yarg.plays_of(info['db'].plays, info.get('player'))
            if p.instrument in scores_yarg.INST_CODE]
    return len(mine), sum(length.get(p.sha1, 0.0) * 100 / max(p.speed, 1) for p in mine)

def play_scopes(_score_file):
    return None

# profile picking: the profiles a run reports -> [name], or [None] for the one with the most guitar plays
# YARG_PROFILE: None (most plays) / a name / a list of names / or "all" (every named profile with YARG_MIN_PLAYS)
# Each is reported on its own file when multiple
def profiles(settings, score_path, paths):
    wanted = settings.YARG_PROFILE
    if isinstance(wanted, (list, tuple)):
        return list(dict.fromkeys(str(name) for name in wanted))
    if isinstance(wanted, str) and wanted.strip().lower() == "all":
        db = current_database(score_path, settings, paths.snapshots)
        names = db.profiles_with_plays(settings.YARG_MIN_PLAYS)
        if not names:
            raise SetupError(f"YARG_PROFILE is \"all\", but no profile has {settings.YARG_MIN_PLAYS} guitar plays yet "
                             "(YARG_MIN_PLAYS in settings.py)")
        return names
    if wanted:
        return [wanted]
    try:
        db = current_database(score_path, settings, paths.snapshots)
        return [db.players.get(db.profile()) or None]
    except LevelError:
        return [None]


def snapshot_reader(profile):
    return Backups(profile)

# yarg scores with fallbacks (score_path when no snapshot, else scores.db, else the newest snapshot)
def read_scores(score_path, settings, paths, reader):
    score_file, note, warning, info = read_current(score_path, settings, paths.snapshots, reader)
    return score_model.Scores(score_file, note, warning, info["snapshot_dir"], info, info["reader"])


# ----------
# snapshots
# ----------

SNAPSHOT_PREFIX, SUFFIX = "yarg_", ".db.gz"
UNREAD_PREFIX = "unread_"


def _file_key(path):
    st = pathlib.Path(path).stat()
    return (str(path), st.st_mtime_ns, st.st_size)


# what one backup holds, read once per run however many profiles are reported: every player's score file, not the
# plays themselves (a long history would otherwise hold every play of every backup in memory)
@dataclasses.dataclass(frozen=True)
class BackupRecord:
    players: dict               # player Id -> name, as the backup had them
    files: dict                 # player Id -> ScoreFile
    default: str                # the player with the most guitar plays (None: no plays)
    digest: str = None          # Database.digest(), when asked for (save_snapshot compares the newest backup's)


_RECORDS = {}                   # backups read during this run, by path and file stamps


def backup_record(gz_path, digest=False):
    key = _file_key(gz_path)
    record = _RECORDS.get(key)
    if record is None or (digest and record.digest is None):
        db = read_backup(gz_path)
        record = BackupRecord(dict(db.players), scores_yarg.score_files(db), db.profile(),
                              db.digest() if digest else None)
        _RECORDS[key] = record
    return record


# YARG's snapshots as one profile's scores
@dataclasses.dataclass(frozen=True)
class Backups:
    profile: str = None
    ids: frozenset = None

    def taken(self, name):
        return score_model.taken_from(name, SNAPSHOT_PREFIX, SUFFIX)

    def stamp(self, _snap):
        return tuple(sorted(self.ids)) if self.ids else self.profile

    def parse(self, snap):
        record = backup_record(snap.path)
        if self.ids:
            found = [pid for pid in sorted(self.ids) if pid in record.files]
            if len(found) > 1:                              # one profile under several Ids: its plays read together
                return scores_yarg.score_file(read_backup(snap.path), self.ids)
            return record.files[found[0]] if found else scores_yarg.empty_file()
        if self.profile:
            wanted = self.profile.strip().lower()
            named = [pid for pid, name in record.players.items() if (name or "").strip().lower() == wanted]
            pid = named[0] if named else None
        else:
            pid = record.default
        return record.files.get(pid) or scores_yarg.empty_file()

    def newest(self, folder):
        return score_model.newest(folder, self)


def backup(path, dest):
    dest = pathlib.Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        copy = pathlib.Path(tmp) / "scores.db"
        with scores_yarg.connect(path) as src:
            out = sqlite3.connect(copy)
            try:
                src.backup(out)
            finally:
                out.close()
        score_model.write_gz(dest, copy, "scores.db")
    return dest

# unzip to read db
def read_backup(gz_path):
    with tempfile.TemporaryDirectory() as tmp:
        copy = pathlib.Path(tmp) / "scores.db"
        with gzip.open(gz_path, "rb") as gz, open(copy, "wb") as fh:
            shutil.copyfileobj(gz, fh)
        db = scores_yarg.read(copy)
    return dataclasses.replace(db, path=pathlib.Path(gz_path), build="")


# ---------
# read snapshots
# ---------

# nightly or release, or "" (a portable download or YARG_DATA_PATH): snapshots/yarg/
def snapshot_folder(root, build):
    return pathlib.Path(root) / (f"yarg_{build}" if build else "yarg")


# the scores.db a run reads
def score_db(settings):
    if settings.YARG_DATA_PATH:
        path = pathlib.Path(settings.YARG_DATA_PATH) / "scores" / "scores.db"
        return path, "", [path]
    path, build = scores_yarg.default_db_path(settings.YARG_BUILD)
    return path, build, [p for _b, p in scores_yarg.db_candidates(settings.YARG_BUILD)]


_LIVE = {}                      # the score database as read during this run: {file key: [Database, digest or None]}


# the live database (or a --scores file), read once per run however many profiles are reported
def live_database(path):
    key = _file_key(path)
    if key not in _LIVE:
        db = scores_yarg.read(path)
        _LIVE.clear()
        _LIVE[key] = [db, None]
    return _LIVE[key][0]


def live_digest(path):
    entry = _LIVE.get(_file_key(path))
    if entry is None:
        raise LevelError("YARG saved new scores while the update was reading them - run the update again")
    if entry[1] is None:
        entry[1] = entry[0].digest()
    return entry[1]


# a database this version can't read, backed up outside the history
def keep_unread(path, folder):
    path = pathlib.Path(path)
    try:
        when = datetime.datetime.fromtimestamp(path.stat().st_mtime)
        dest = pathlib.Path(folder) / f"{UNREAD_PREFIX}{SNAPSHOT_PREFIX}{when:%Y-%m-%dT%H%M%S}{SUFFIX}"
        if not dest.exists():
            dest.parent.mkdir(parents=True, exist_ok=True)
            try:
                backup(path, dest)
            except sqlite3.Error:
                score_model.write_gz(dest, path, "scores.db")
        return dest
    except OSError:
        return None


# update snapshot with new plays
def save_snapshot(path, folder, reader):
    folder = pathlib.Path(folder)
    try:
        db = live_database(path)
    except (scores_yarg.YargFormatError, sqlite3.DatabaseError) as exc:
        if isinstance(exc, sqlite3.OperationalError):   # busy or locked
            raise
        kept = keep_unread(path, folder)
        raise LevelError(f"YARG scores: {exc}" + (f" (the database was backed up as {kept.name} in {folder})"
                                                  if kept else ""))
    last, record = score_model.newest_readable(folder, Backups(), lambda s: backup_record(s.path, digest=True))
    if last is not None and record.digest == live_digest(path):
        return db, score_model.Snapshot(last.path, last.taken, reader), False
    when = db.last_played or datetime.datetime.fromtimestamp(pathlib.Path(path).stat().st_mtime)
    newest = Backups().newest(folder)
    if newest is not None and when <= newest.taken:
        when = newest.taken + datetime.timedelta(minutes=1)     # plays removed / an older database restored
    for fmt in ("%Y-%m-%dT%H%M", "%Y-%m-%dT%H%M%S"):
        dest = folder / f"{SNAPSHOT_PREFIX}{when.strftime(fmt)}{SUFFIX}"
        if not dest.exists():
            break
    else:
        raise FileExistsError(f"two different YARG databases with the same newest play {when:%Y-%m-%d %H:%M:%S}")
    backup(path, dest)
    seconds = when.timestamp()
    os.utime(dest, (seconds, seconds))
    return db, score_model.Snapshot(dest, reader.taken(dest.name), reader), True


SCORE_ERRORS = (scores_yarg.YargFormatError, OSError, sqlite3.Error)


def _no_scores(checked):
    return MissingInputError("YARG scores not found\nChecked:\n" + "\n".join(f"  {p}" for p in checked)
                             + "\nYARG data somewhere else: set YARG_DATA_PATH in settings.py")


# the newest backup that can be read, as a database (the live one is missing) -> (snapshot, Database)
def _newest_database(path, folder, checked=None):
    if Backups().newest(folder) is None:
        raise _no_scores(checked or [path])
    snap, db = score_model.newest_readable(folder, Backups(), lambda s: read_backup(s.path))
    if snap is None:
        raise LevelError(f"No YARG score database at {path}, and none of the snapshots in {folder} can be read")
    return snap, db


def current_database(score_path=None, settings=None, snapshot_root=None):
    try:
        if score_path:
            return live_database(pathlib.Path(score_path))
        path, build, checked = score_db(settings)
        if path.is_file():
            return live_database(path)
        return _newest_database(path, snapshot_folder(snapshot_root or PATHS.snapshots, build), checked)[1]
    except SCORE_ERRORS as exc:
        raise LevelError(f"YARG scores: {exc}")


# -> (score file, the header's Snapshot part, warning, info)
def read_current(score_path=None, settings=None, snapshot_root=None, reader=Backups()):
    profile = reader.profile
    try:
        if score_path:
            path = pathlib.Path(score_path)
            db = live_database(path)
            player = db.player_ids(profile)
            when = f", newest play {score_model.us_stamp(db.last_played)}" if db.last_played else ""
            return (scores_yarg.score_file(db, player), f"Scores from {path.name}{when}", "",
                    {"db": db, "player": player, "build": db.build, "snapshot_dir": None, "reader": None})
        path, build, checked = score_db(settings)
        folder = snapshot_folder(snapshot_root or PATHS.snapshots, build)
        if path.is_file():
            db, snap, _written = save_snapshot(path, folder, reader)
            warning = ""
        else:
            snap, db = _newest_database(path, folder, checked)
            warning = f"YARG score database not found at {path} - reporting last snapshot"
        player = db.player_ids(profile)
        scores_at = f"Snapshot {score_model.us_stamp(snap.taken)}" if db.last_played else "no plays yet"
        return (scores_yarg.score_file(db, player), scores_at, warning,
                {"db": db, "player": player, "build": build, "snapshot_dir": folder,
                 "reader": dataclasses.replace(reader, ids=player) if player else reader})
    except SCORE_ERRORS as exc:
        raise LevelError(f"YARG scores: {exc}")