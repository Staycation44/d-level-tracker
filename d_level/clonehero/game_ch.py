"""
GAME (Clone Hero): Specifics for a Clone Hero derived report

The library table (library/table.py) holds both games' details
Report generation reads that through the game's view to get specifics (differences in scoring/star/note hash, etc)

Clone Hero specifics:
    key, key_alt       md5, md5_alt (the notes file's hash)
    note_count         note_count
    base_score         clonehero_base_score (1x), so a score / base is an average multiplier
    score_3 .. 7       clonehero_score_3 .. 7 (1 and 2: unknown)
    fc_no_sp           clonehero_fc_no_sp
    fc_no_sp_stars     clonehero_fc_no_sp_stars
    solo_bonus_max     clonehero_solo_bonus_max (taken off a score before comparing)

The unanalyzed table gets the same key columns

SNAPSHOTS: compressed copies of CH's score file (scoredata.bin), per session
Named by the score file's modified time (not the time the report ran) so a run with no new plays writes nothing. 

List and load are shared in d_level/score_model.py

A score file that can't be read (a changed format, a file cut short) is still snapshotted
then reported as a message rather than a traceback and is left out of the history
"""

import datetime
import gzip
import hashlib
import os
import pathlib
import sys

from d_level import score_model
from d_level.clonehero import scores_ch
from d_level.errors import LevelError, MissingInputError
from d_level.progress import join
from d_level.score_model import Snapshot

# read library and unanalyzed tables, copy CH columns into the view, return both as keyed dfs
def library_view(library, unanalyzed):
    df = join.keyed(library, "md5", "md5_alt", as_str=False)
    df["base_score"] = df.get("clonehero_base_score")
    for k in (3, 4, 5, 6, 7):
        df[f"score_{k}"] = df.get(f"clonehero_score_{k}")
    for col in ("fc_no_sp", "fc_no_sp_stars", "solo_bonus_max"):
        df[col] = df.get(f"clonehero_{col}")
    return df, join.keyed(unanalyzed, "md5", "md5_alt", as_str=False)


# no engine presets for ch, yarg uses this (default/casual/custom)
def fit_preset(_info):
    return None

# snapshots used as points, yarg has date stamps
def history_days(_info, _score_file):
    return ()

# no build/profile/engine preset for the report's caption, yarg uses this
def caption(_info, _level):
    return ""

# play time
def plays_and_seconds(score_file, _info, length):
    if score_file is None:
        return 0, 0.0
    return (sum(s.plays for s in score_file.songs),
            sum(s.plays * length.get(s.key, 0.0) for s in score_file.songs))

# No profiles stored in scoresbin/ext for ch
def profiles(_settings, _score_path, _paths):
    return [None]

# no profiles, so one reader for every run: this module (games.CH.snapshot_reader)
def snapshot_reader(_profile=None):
    return sys.modules[__name__]

# ch scores with fallbacks (score_path when no snapshot, else scoredata.bin, else the newest snapshot)
def read_scores(score_path, settings, paths, _reader):
    folder = paths.snapshots_ch
    score_file, note, warning = read_current(score_path, settings.SCOREDATA_PATH, folder)
    return score_model.Scores(score_file, note, warning, folder)


# ----------
# snapshots
# ----------

PREFIX, SUFFIX = "scoredata_", ".bin.gz"

def taken(name):
    return score_model.taken_from(name, PREFIX, SUFFIX)

def newest(folder):
    return score_model.newest(folder, sys.modules[__name__])

def stamp(_snap):
    return None

def parse(snap):
    return scores_ch.parse_bytes(snap.read_bytes())

# a snapshot holds these bytes (False for one that can't be opened)
def _holds(snap, digest):
    try:
        return snap.sha256() == digest
    except score_model.READ_ERRORS:
        return False

# the newest snapshot that can be read -> (snapshot, its score file), or (None, None)
def newest_readable(folder):
    for snap in reversed(score_model.list_snapshots(folder, sys.modules[__name__])):
        try:
            return snap, snap.load()
        except score_model.READ_ERRORS:
            continue
    return None, None

def save(data, mtime, folder):
    folder = pathlib.Path(folder)
    digest = hashlib.sha256(data).hexdigest()
    last = newest(folder)
    if last is not None and _holds(last, digest):
        return last, False

    stamp = datetime.datetime.fromtimestamp(mtime)
    folder.mkdir(parents=True, exist_ok=True)
    for fmt in ("%Y-%m-%dT%H%M", "%Y-%m-%dT%H%M%S"):
        path = folder / f"scoredata_{stamp.strftime(fmt)}.bin.gz"
        if not path.exists():
            break
        if _holds(Snapshot(path, stamp, sys.modules[__name__]), digest):      # same bytes, saved under an older newest
            return Snapshot(path, taken(path.name), sys.modules[__name__]), False
    else:
        raise FileExistsError(f"two different score files with the same modified time {stamp:%Y-%m-%d %H:%M:%S}")

    _write_gz(path, data, "scoredata.bin", mtime)
    return Snapshot(path, taken(path.name), sys.modules[__name__]), True

def _write_gz(path, data, inner_name, mtime):
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "wb") as raw, gzip.GzipFile(filename=inner_name, mode="wb", fileobj=raw, mtime=int(mtime)) as gz:
        gz.write(data)
    tmp.replace(path)
    os.utime(path, (mtime, mtime))


# read stable live file, snapshot it, then parse that copy
def save_file(score_path, folder):
    data, mtime = scores_ch.read_stable(score_path)
    snap, written = save(data, mtime, folder)
    return scores_ch.parse_bytes(data), snap, written

# read the current scores, either from a live file or the newest snapshot
# a score file that can't be read is a message (LevelError), not a traceback
def read_current(score_path, configured, folder):
    try:
        return _read_current(score_path, configured, folder)
    except (scores_ch.ScoreFormatError, OSError) as exc:
        raise LevelError(f"Clone Hero scores: {exc}")


def _read_current(score_path, configured, folder):
    if score_path:
        path = pathlib.Path(score_path)
        sf = scores_ch.parse_file(path)
        modified = datetime.datetime.fromtimestamp(path.stat().st_mtime)
        return sf, f"scores from {path.name}, {modified:%Y-%m-%d %H:%M}", ""
    path = pathlib.Path(configured) if configured else scores_ch.default_scoredata_path()
    if path.is_file():
        sf, snap, written = save_file(path, folder)
        note = "new snapshot" if written else "unchanged since last snapshot"
        return sf, f"scores {snap.taken:%Y-%m-%d %H:%M} ({note})", ""
    if newest(folder) is None:
        raise MissingInputError(f"No score file at {path} and no snapshots yet - set SCOREDATA_PATH in settings.py "
                                f"(Clone Hero writes scoredata.bin once you finish a song)")
    snap, sf = newest_readable(folder)
    if snap is None:
        raise LevelError(f"No score file at {path}, and none of the snapshots in {folder} can be read")
    return (sf, f"scores {snap.taken:%Y-%m-%d %H:%M} (newest snapshot)",
            f"score file not found at {path} - reporting the newest snapshot")
