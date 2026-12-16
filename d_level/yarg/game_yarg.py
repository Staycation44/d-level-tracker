"""
GAME (YARG): Specifics for a YARG derived report

The library table (library/table.py) holds every game's details
Report generation reads that through the game's view to get specifics (differences in scoring/star/note hash, etc)

YARG specifics:
    key, key_alt       sha1, sha1_alt (the notes file's SHA-1)
    note_count         yarg_note_count (notes outside a Big YARG Ending)
    base_score         yarg_base_score (1x), so a score / base is an average multiplier
    score_1-6          yarg_score_1-5 + yarg_score_gold (score_6), scaled by SP presence
    fc_no_sp           yarg_fc_no_sp score (a full combo, no Star Power)
    fc_no_sp_stars     stars that no sp full combo earns in YARG
    solo_bonus_max     0: YARG's thresholds already include the solo term

The unanalyzed table gets the same key columns
Only songs in YARG's own song folders are in its view

SNAPSHOTS: SQLite backups of YARG's scores.db, one per session

    snapshots/yarg_nightly/yarg_2026-10-18T2130.db.gz       one folder per launcher build, named by the newest play
    snapshots/yarg/                                         a portable install scores, or YARG_DATA_PATH

A backup is taken when the database has a play the newest backup doesn't, so a run with no new plays writes nothing

HISTORY: scores.db keeps every play with its time, so the history is read from it directly

The profile's plays are read by player Id, so renaming a profile in YARG keeps its history
"""

import dataclasses
import datetime
import gzip
import os
import pathlib
import re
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
def library_view(library, unanalyzed, game_roots=None, info=None):
    library = table.rows_for_game(library, GAME, game_roots)
    unanalyzed = table.rows_for_game(unanalyzed, GAME, game_roots)
    df = join.keyed(library, "sha1", "sha1_alt")
    if (info or {}).get("build") in scoring_yarg.SCALED_BUILDS and "yarg_sp_presence" in df:
        cutoffs = [scoring_yarg.thresholds(int(b), int(s), scoring_yarg.PRESENCE_SCALE.get(p, 1.0))
                   if not (pd.isna(b) or pd.isna(s)) else None
                   for b, s, p in zip(_num(df, "yarg_fc_no_sp"), _num(df, "yarg_solo_bonus_max"), df["yarg_sp_presence"])]
        for key in scoring_yarg.STAR_KEYS:
            df[f"yarg_score_{key}"] = [c[key] if c else old for c, old in zip(cutoffs, _num(df, f"yarg_score_{key}"))]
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


_TAGS = re.compile(r"<[^>]*>")


# a name compared without case
def name_key(value):
    text = "" if value is None or (isinstance(value, float) and np.isnan(value)) else str(value)
    return " ".join(_TAGS.sub("", text).casefold().split())


def _triple(title, artist, charter):
    return name_key(title), name_key(artist), name_key(charter)


def _keys_of(df):
    keys = set()
    for col in ("key", "key_alt"):
        if col in df:
            keys.update(str(k).lower() for k in df[col].fillna("") if k)
    if "copy_keys" in df:
        keys.update(str(k).lower() for ks in df["copy_keys"] for k in (ks or ()) if k)
    return keys


def match_by_name(library, unanalyzed, info):
    db = (info or {}).get("db")
    if db is None or not getattr(db, "song_names", None) or library.empty:
        return library, []
    mine = {p.sha1 for p in scores_yarg.plays_of(db.plays, info.get("player")) if p.instrument in scores_yarg.INST_CODE}
    known = _keys_of(library) | _keys_of(unanalyzed)
    loose = [sha1 for sha1 in sorted(mine) if sha1 not in known and sha1 in db.song_names]
    if not loose:
        return library, []

    songs = {}
    for path, title, artist, charter in zip(library["song_path"], library.get("title", ""), library.get("artist", ""),
                                            library.get("charter", "")):
        triple = _triple(title, artist, charter)
        if triple[0]:
            songs.setdefault(triple, set()).add(path)
    matches = []
    for sha1 in loose:
        names = db.song_names[sha1]
        paths = songs.get(_triple(*names), set())
        if len(paths) == 1:
            matches.append((sha1, names, next(iter(paths))))
    if not matches:
        return library, []

    extra = {}
    for sha1, _names, path in matches:
        extra.setdefault(path, []).append(sha1)
    library = library.copy()
    library["copy_keys"] = [list(ks or ()) + extra.get(path, []) for path, ks in zip(library["song_path"],
                                                                                    library["copy_keys"])]
    return library, matches


def _has_db(info):
    return bool(info) and info.get('db') is not None

# score history from scores.db
def history(scores):
    info = scores.info
    if not _has_db(info):
        return score_model.History()
    db, player = info['db'] if scores.speed_ups else info['db'].without_speed_ups(), info.get('player')
    snaps = score_model.list_snapshots(scores.snapshot_dir, taken) if scores.snapshot_dir else []
    cuts = scores_yarg.files_until(db, [_cut(snap) for snap in snaps], player)
    days = scores_yarg.play_days(db, player)
    if not days or days[-1][1] != scores.score_file:
        days = ()
    return score_model.history(list(zip((snap.taken for snap in snaps), cuts)), days)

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

# YARG engine Preset (text, color)
def title_tag(info, level):
    used = scores_yarg.presets_used(info['db'], info['player'], score_model.LEAD, levels.index(level)) \
        if info.get('player') else {}
    if not used:
        return None
    name, color = scores_yarg.preset_tag(next(iter(used)))
    return f"({name})", color

# play time: five-fret guitar plays only
def plays_and_seconds(score_file, info, length):
    mine = [p for p in scores_yarg.plays_of(info['db'].plays, info.get('player'))
            if p.instrument in scores_yarg.INST_CODE]
    return len(mine), sum(length.get(p.sha1, 0.0) * 100 / max(p.speed, 1) for p in mine)

def play_scopes(_score_file):
    return None

# profile picking: the profiles a run reports -> [name], or [None] for the one with the most guitar plays
# YARG_PROFILE: None (most plays) / a name / a list of names / or "all" (every named profile with YARG_MIN_PLAYS)
# Each profile gets a separate report when there's more than one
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


# yarg scores with fallbacks (score_path when no snapshot, else scores.db, else the newest snapshot)
def read_scores(score_path, settings, paths, profile=None):
    score_file, note, warning, info = read_current(score_path, settings, paths.snapshots, profile)
    if not settings.SPEEDUPS:
        score_file = scores_yarg.score_file(info["db"].without_speed_ups(), info["player"])
    return score_model.Scores(score_file, note, warning, info["snapshot_dir"], info, settings.SPEEDUPS)


# ----------
# snapshots
# ----------

SNAPSHOT_PREFIX, SUFFIX = "yarg_", ".db.gz"
UNREAD_PREFIX = "unread_"


def _file_key(path):
    st = pathlib.Path(path).stat()
    return (str(path), st.st_mtime_ns, st.st_size)


def taken(name):
    return score_model.taken_from(name, SNAPSHOT_PREFIX, SUFFIX)


def newest(folder):
    return score_model.newest(folder, taken)


def _cut(snap):
    precise = len(snap.path.name) == len(f"{SNAPSHOT_PREFIX}2026-01-01T000000{SUFFIX}")
    return snap.taken + datetime.timedelta(seconds=1 if precise else 60)

# what save and prune need from a backup, read once per run
@dataclasses.dataclass(frozen=True)
class BackupRecord:
    digest: str
    plays: int

_RECORDS = {}


def backup_record(gz_path):
    key = _file_key(gz_path)
    if key not in _RECORDS:
        db = read_backup(gz_path)
        _RECORDS[key] = BackupRecord(db.digest(), len(db.plays))
    return _RECORDS[key]


# keep new backups, delete older
def prune(folder, keep):
    snaps = score_model.list_snapshots(folder, taken)
    if not keep or len(snaps) <= keep:
        return []
    try:
        newest_plays = backup_record(snaps[-1].path).plays
    except score_model.READ_ERRORS:
        return []
    removed = []
    for snap in snaps[:-keep]:
        try:
            if backup_record(snap.path).plays <= newest_plays:
                snap.path.unlink()
                removed.append(snap)
        except (*score_model.READ_ERRORS, OSError):
            continue
    return removed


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


# ------------------
# read snapshots
# ------------------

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

# the score database as read during this run:
_LIVE = {}


# the active database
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
def save_snapshot(path, folder):
    folder = pathlib.Path(folder)
    try:
        db = live_database(path)
    except (scores_yarg.YargFormatError, sqlite3.DatabaseError) as exc:
        if isinstance(exc, sqlite3.OperationalError):   # busy or locked
            raise
        kept = keep_unread(path, folder)
        raise LevelError(f"YARG scores: {exc}" + (f" (the database was backed up as {kept.name} in {folder})"
                                                  if kept else ""))
    last, record = score_model.newest_readable(folder, taken, lambda s: backup_record(s.path))
    if last is not None and record.digest == live_digest(path):
        return db, last.taken, False
    when = db.last_played or datetime.datetime.fromtimestamp(pathlib.Path(path).stat().st_mtime)
    latest = newest(folder)
    if latest is not None and when <= latest.taken:
        when = latest.taken + datetime.timedelta(minutes=1)
    for fmt in ("%Y-%m-%dT%H%M", "%Y-%m-%dT%H%M%S"):
        dest = folder / f"{SNAPSHOT_PREFIX}{when.strftime(fmt)}{SUFFIX}"
        if not dest.exists():
            break
    else:
        raise FileExistsError(f"two different YARG databases with the same newest play {when:%Y-%m-%d %H:%M:%S}")
    backup(path, dest)
    seconds = when.timestamp()
    os.utime(dest, (seconds, seconds))
    return db, taken(dest.name), True


SCORE_ERRORS = (scores_yarg.YargFormatError, OSError, sqlite3.Error)


def _no_scores(checked):
    return MissingInputError("YARG scores not found\nChecked:\n" + "\n".join(f"  {p}" for p in checked)
                             + "\nYARG data somewhere else: set YARG_DATA_PATH in settings.py")


# the newest backup that can be read, as a database (the live one is missing) -> (snapshot, Database)
def _newest_database(path, folder, checked=None):
    if newest(folder) is None:
        raise _no_scores(checked or [path])
    snap, db = score_model.newest_readable(folder, taken, lambda s: read_backup(s.path))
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
def read_current(score_path=None, settings=None, snapshot_root=None, profile=None):
    try:
        if score_path:
            path = pathlib.Path(score_path)
            db = live_database(path)
            player = db.player_ids(profile)
            when = f", newest play {score_model.us_stamp(db.last_played)}" if db.last_played else ""
            return (scores_yarg.score_file(db, player), f"Scores from {path.name}{when}", "",
                    {"db": db, "player": player, "build": db.build, "snapshot_dir": None})
        path, build, checked = score_db(settings)
        folder = snapshot_folder(snapshot_root or PATHS.snapshots, build)
        if path.is_file():
            db, when, written = save_snapshot(path, folder)
            if written:
                prune(folder, settings.YARG_KEEP)
            warning = ""
        else:
            snap, db = _newest_database(path, folder, checked)
            when = snap.taken
            warning = f"YARG score database not found at {path} - reporting last snapshot"
        player = db.player_ids(profile)
        scores_at = f"Snapshot {score_model.us_stamp(when)}" if db.last_played else "no plays yet"
        return (scores_yarg.score_file(db, player), scores_at, warning,
                {"db": db, "player": player, "build": build, "snapshot_dir": folder})
    except SCORE_ERRORS as exc:
        raise LevelError(f"YARG scores: {exc}")