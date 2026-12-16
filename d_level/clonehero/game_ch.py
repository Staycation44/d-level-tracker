"""
GAME (Clone Hero): Specifics for a Clone Hero derived report

The library table (library/table.py) holds every game's details
Report generation reads that through the game's view to get specifics (differences in scoring/star/note hash, etc)

Clone Hero specifics:
    key, key_alt       md5, md5_alt (the notes file's hash)
    note_count         note_count
    base_score         clonehero_base_score (1x through every note/sustain)
    score_3-7          clonehero_score_3-7, star levels
    fc_no_sp           clonehero_fc_no_sp
    fc_no_sp_stars     clonehero_fc_no_sp_stars
    solo_bonus_max     clonehero_solo_bonus_max (subtracted from score before comparing)

The unanalyzed table gets the same MD5 keys
Only songs in Clone Hero's own song folders are in its view (table.rows_for_game)

PLAYS: scoredata.bin keeps one play count per song, across every instrument and level (play_scopes)

SNAPSHOTS: compressed copies of CH's score file (scoredata.bin), per session, in snapshots/clonehero/
Named by the score file's modified time, so a run with no new plays writes nothing

A score file that can't be read is still snapshotted, reported as an error, and left out of the history
"""

import datetime
import hashlib
import pathlib

from d_level import score_model
from d_level.clonehero import scores_ch
from d_level.errors import LevelError, MissingInputError
from d_level.library import table
from d_level.progress import join
from d_level.score_model import Snapshot, us_stamp

GAME = "ch"


# read library and unanalyzed tables, copy CH columns into the view, return both as keyed dfs
# Rock Band song formats (rb3cons, extracted packs) excluded and songs outside Clone Hero's song folders
def library_view(library, unanalyzed, game_roots=None, _info=None):
    library = table.rows_for_game(library, GAME, game_roots)
    unanalyzed = table.rows_for_game(unanalyzed, GAME, game_roots)
    df = join.keyed(library, "md5", "md5_alt", as_str=False)
    df["base_score"] = df.get("clonehero_base_score")
    for k in (3, 4, 5, 6, 7):
        df[f"score_{k}"] = df.get(f"clonehero_score_{k}")
    for col in ("fc_no_sp", "fc_no_sp_stars", "solo_bonus_max"):
        df[col] = df.get(f"clonehero_{col}")
    return df, join.keyed(unanalyzed, "md5", "md5_alt", as_str=False)


# the score history: by snapshot for CH / YARG reads from DB splits on days
def history(scores):
    snaps = score_model.list_snapshots(scores.snapshot_dir, taken) if scores.snapshot_dir else []
    kept, files, skipped = score_model.load_readable(snaps, parse)
    if not scores.speed_ups:
        files = [score_model.without_speed_ups(sf) for sf in files]
    return score_model.history([(snap.taken, sf) for snap, sf in zip(kept, files)], skipped=skipped)

# no build/profile/engine preset for the report's caption, yarg uses this
def caption(_info, _level):
    return ""

# play time
def plays_and_seconds(score_file, _info, length):
    if score_file is None:
        return 0, 0.0
    return (sum(s.plays for s in score_file.songs),
            sum(s.plays * length.get(s.key, 0.0) for s in score_file.songs))

# in CH play count covers every instrument and level
# defines so Session can tell when a play count rises an OOS inst
def play_scopes(score_file):
    if score_file is None:
        return {}
    return {s.key: {(e.code, e.difficulty) for e in s.entries} for s in score_file.songs}

# No profiles stored in scoresbin/ext for ch
def profiles(_settings, _score_path, _paths):
    return [None]

# ch scores with fallbacks
def read_scores(score_path, settings, paths, _profile=None):
    folder = paths.snapshots_ch
    score_file, note, warning = read_current(score_path, settings.CH_PORTABLE_PATH, folder)
    if not settings.SPEEDUPS:
        score_file = score_model.without_speed_ups(score_file)
    return score_model.Scores(score_file, note, warning, None if score_path else folder, speed_ups=settings.SPEEDUPS)


# ----------
# snapshots
# ----------

PREFIX, SUFFIX = "scoredata_", ".bin.gz"

def taken(name):
    return score_model.taken_from(name, PREFIX, SUFFIX)

def newest(folder):
    return score_model.newest(folder, taken)

def parse(snap):
    return scores_ch.parse_bytes(snap.read_bytes())

# snapshot byte check (False for a broken .bin)
def _holds(snap, digest):
    try:
        return snap.sha256() == digest
    except score_model.READ_ERRORS:
        return False


def save(data, mtime, folder):
    folder = pathlib.Path(folder)
    digest = hashlib.sha256(data).hexdigest()
    last = newest(folder)
    if last is not None and _holds(last, digest):
        return last, False

    modified = datetime.datetime.fromtimestamp(mtime)
    folder.mkdir(parents=True, exist_ok=True)
    for fmt in ("%Y-%m-%dT%H%M", "%Y-%m-%dT%H%M%S"):
        path = folder / f"{PREFIX}{modified.strftime(fmt)}{SUFFIX}"
        if not path.exists():
            break
        if _holds(Snapshot(path, modified), digest):
            return Snapshot(path, taken(path.name)), False
    else:
        raise FileExistsError(f"two different score files with the same modified time {modified:%Y-%m-%d %H:%M:%S}")

    score_model.write_gz(path, data, "scoredata.bin", mtime)
    return Snapshot(path, taken(path.name)), True


# read stable live file, snapshot it, then parse that copy
def save_file(score_path, folder):
    data, mtime = scores_ch.read_stable(score_path)
    snap, written = save(data, mtime, folder)
    return scores_ch.parse_bytes(data), snap, written

# read the current scores, either from a live file or the newest snapshot
# a score file that can't be read is a LevelError
def read_current(score_path, portable, folder):
    try:
        return _read_current(score_path, portable, folder)
    except (scores_ch.ScoreFormatError, OSError) as exc:
        raise LevelError(f"Clone Hero scores: {exc}")


# -> (score file, the header's Snapshot part, warning)
def _read_current(score_path, portable, folder):
    if score_path:
        path = pathlib.Path(score_path)
        sf = scores_ch.parse_file(path)
        modified = datetime.datetime.fromtimestamp(path.stat().st_mtime)
        return sf, f"Scores from {path.name} {us_stamp(modified)}", ""
    path = scores_ch.scoredata_path(portable)
    if path.is_file():
        sf, snap, _written = save_file(path, folder)
        return sf, f"Snapshot {us_stamp(snap.taken)}", ""
    if newest(folder) is None:
        raise MissingInputError(f"Clone Hero scores not found\nChecked:\n  {path}\n"
                                f"Portable Clone Hero: set CH_PORTABLE_PATH in settings.py")
    snap, sf = score_model.newest_readable(folder, taken, parse)
    if snap is None:
        raise LevelError(f"Clone Hero scores not found at {path}, and no snapshot could be read")
    return (sf, f"Snapshot {us_stamp(snap.taken)}",
            f"score file not found at {path} - reporting last snapshot")