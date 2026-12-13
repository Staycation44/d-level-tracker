"""
GAME (RB3): Specifics for a Rock Band 3 derived report

Scores come from RB3 save data, set by path
The save keys every song by its song id, so the report does too:
    key                the song id (the songs.dta (song_id N))
    ratings            the player's songs first: a CON or songs.dta pack in the library
    star cutoffs       the star targets read the save's stars / points to the next star


PLAYS: the save keeps one play count per song

SNAPSHOTS: snapshots/rb3/rb3_<time>.json.gz instead of a complete file (too large)
"""

import datetime
import gzip
import hashlib
import json
import pathlib

import numpy as np
import pandas as pd

from d_level import score_model
from d_level.errors import LevelError, MissingInputError, SetupError
from d_level.library.table import SHEET_PREFIX
from d_level.progress import join
from d_level.rb3 import reference, scores_rb3, scoring_rb3
from d_level.score_model import Snapshot, us_stamp

GAME = "rb3"
FOLDER = "rb3"
PREFIX, SUFFIX = "rb3_", ".json.gz"
SNAPSHOT_VERSION = 1


def _song_ids(series):
    return pd.to_numeric(series, errors="coerce").astype("Int64")


def _ids(df):
    return _song_ids(df["rb_song_id"]) if "rb_song_id" in df else pd.Series(pd.NA, index=df.index, dtype="Int64")

# RB3 cache songs
def with_rb3_songs(library, unanalyzed, rb3_library=None, rb3_unanalyzed=None):
    if rb3_library is None:
        return library, unanalyzed
    mine = set(_ids(rb3_library).dropna().astype(int))
    library = pd.concat([rb3_library, library[~_ids(library).isin(mine)]], ignore_index=True, sort=False)
    unanalyzed = pd.concat([u for u in (rb3_unanalyzed, unanalyzed) if u is not None], ignore_index=True, sort=False)
    return library, unanalyzed

# unanalyzed rows for a (song id, level) that has a rating (from a cache or the reference table)
def _rated(missing, rated):
    have = set(zip(_ids(rated).astype(str), rated["level"].astype(str)))
    return pd.Series([(i, lvl) in have for i, lvl in zip(missing["rb_song_id"].astype(str), missing["level"].astype(str))],
                     index=missing.index, dtype=bool)


# player's songs (library rows with a song id) and the reference table's rows for the rest
# keyed by song id
def library_view(library, unanalyzed, _game_roots=None, info=None):
    info = info if info is not None else {}
    variant = info.get("variant", reference.RB3DX)
    own = library.copy()
    own["rb_song_id"] = _song_ids(own["rb_song_id"]) if "rb_song_id" in own else pd.Series(dtype="Int64")
    own = own[own["rb_song_id"].notna()]
    table = reference.library_rows(variant)
    table = table[~table["rb_song_id"].isin(set(own["rb_song_id"].dropna().astype(int)))]
    df = pd.concat([own, table], ignore_index=True, sort=False)
    df["rb_song_id"] = df["rb_song_id"].astype("Int64").astype(str)
    df = join.keyed(df, "rb_song_id", "rb_song_id_alt")
    for col in ("charter", "release", "title", "artist"):
        df[col] = df[col].fillna("") if col in df else ""
    _star_cutoffs(df)
    from_sheet = own["song_path"].fillna("").astype(str).str.startswith(SHEET_PREFIX) if "song_path" in own \
        else pd.Series(False, index=own.index)
    info["songs_by_level"] = {lvl: (_songs_at(own[~from_sheet], lvl), _songs_at(table, lvl),
                                    _songs_at(own[from_sheet], lvl))
                              for lvl in set(df["level"].dropna())}
    missing = unanalyzed.copy()
    missing["rb_song_id"] = _song_ids(missing["rb_song_id"]) if "rb_song_id" in missing else pd.Series(dtype="Int64")
    missing = missing[missing["rb_song_id"].notna()]
    missing["rb_song_id"] = missing["rb_song_id"].astype(str)
    if len(missing):
        missing = missing[~_rated(missing, df)]
    return df, join.keyed(missing, "rb_song_id", "rb_song_id_alt")

# songs with a chart at this level (the header's Library count is the report level's)
def _songs_at(rows, level):
    return int(rows.loc[rows["level"] == level, "rb_song_id"].nunique())


def _num(df, col):
    return pd.to_numeric(df[col], errors="coerce") if col in df else pd.Series(np.nan, index=df.index)

# star cutoffs where the library table has the chart's RB3 scoring
# no score data for the reference table
def _star_cutoffs(df):
    base, bonus = _num(df, "rb3_fc_no_sp"), _num(df, "rb3_bonus_max")
    limits = [scoring_rb3.thresholds(int(b), int(s), expert=lvl == "expert")
              if not (pd.isna(b) or pd.isna(s)) else None
              for b, s, lvl in zip(base, bonus, df["level"])]
    for key in scoring_rb3.STAR_KEYS:
        df[f"rb3_score_{key}"] = [np.nan if lim is None or lim[key] is None else lim[key] for lim in limits]
    for k, key in zip((1, 2, 3, 4, 5, 6), scoring_rb3.STAR_KEYS):
        df[f"score_{k}"] = df[f"rb3_score_{key}"]
    df["score_7"] = np.nan
    df["base_score"] = _num(df, "rb3_base_score")
    df["fc_no_sp"] = base
    df["fc_no_sp_stars"] = [np.nan if lim is None else scoring_rb3.stars_for(int(b), lim)
                            for b, lim in zip(base, limits)]
    df["solo_bonus_max"] = 0


# the score history: one session per snapshot
def history(scores):
    snaps = score_model.list_snapshots(scores.snapshot_dir, taken) if scores.snapshot_dir else []
    kept, files, skipped = score_model.load_readable(snaps, parse)
    return score_model.history([(snap.taken, sf) for snap, sf in zip(kept, files)], skipped=skipped)


# where the ratings came from
def caption(info, level):
    info = info or {}
    parts = [f"{'RB3DX' if info.get('variant') == reference.RB3DX else 'Rock Band 3'} charts"]
    by_level = info.get("songs_by_level")
    if by_level is not None:
        own, ref, sheet = by_level.get(level, (0, 0, 0))
        parts.append(f"{ref:,} from reference, {sheet:,} from sheet, {own:,} from cache"
                     if info.get("fretwork_sheets") else f"{ref:,} from reference, {own:,} from cache")
    return "   |   ".join(parts)


# play time
def plays_and_seconds(score_file, _info, length):
    if score_file is None:
        return 0, 0.0
    return (sum(s.plays for s in score_file.songs),
            sum(s.plays * length.get(s.key, 0.0) for s in score_file.songs))


def play_scopes(score_file):
    if score_file is None:
        return {}
    return {s.key: {(e.code, e.difficulty) for e in s.entries} for s in score_file.songs}


# a save holds one player's results
def profiles(_settings, _score_path, _paths):
    return [None]


def read_scores(score_path, settings, paths, _profile=None):
    folder = pathlib.Path(paths.snapshots) / FOLDER
    score_file, note, warning = read_current(score_path, settings.RB3_SAVE_PATH, folder)
    info = {"variant": settings.RB3_VARIANT}
    return score_model.Scores(score_file, note, warning, None if score_path else folder, info)


# ----------
# snapshots
# ----------

def taken(name):
    return score_model.taken_from(name, PREFIX, SUFFIX)


def newest(folder):
    return score_model.newest(folder, taken)


def _part(result):
    return [result.stars, result.accuracy, result.streak, result.flags, list(result.extra)]


# a save's results -> the snapshot's JSON
def to_json(save, digest, source):
    songs = []
    for r in save.records:
        songs.append({"id": r.song_id, "plays": r.play_count, "review": r.review,
                      "last_played": r.last_played.isoformat() if r.last_played else None,
                      "high": [list(h) for h in r.high_scores],
                      "parts": [[_part(res) for res in levels] for levels in r.results]})
    return {"version": SNAPSHOT_VERSION, "digest": digest, "source": source, "songs": songs}


def from_json(data):
    if data.get("version") != SNAPSHOT_VERSION:
        raise ValueError(f"an RB3 snapshot of version {data.get('version')!r} - this version reads {SNAPSHOT_VERSION}")
    records = []
    for slot, s in enumerate(data["songs"]):
        results = tuple(tuple(scores_rb3.PartResult(p[0], p[1], p[2], p[3], tuple(p[4])) for p in levels)
                        for levels in s["parts"])
        records.append(scores_rb3.SongRecord(
            slot=slot, song_id=s["id"], review=s["review"],
            last_played=datetime.datetime.fromisoformat(s["last_played"]) if s["last_played"] else None,
            play_count=s["plays"], high_scores=tuple(tuple(h) for h in s["high"]), results=results))
    return records


def _read_json(snap):
    with gzip.open(snap.path, "rt", encoding="utf-8") as f:
        return json.load(f)


def parse(snap):
    return scores_rb3.score_file(from_json(_read_json(snap)))


def _digest(snap):
    try:
        return _read_json(snap).get("digest")
    except score_model.READ_ERRORS:
        return None


# a save's bytes -> (snapshot, written)
def save(data, mtime, folder, source):
    folder = pathlib.Path(folder)
    digest = hashlib.sha256(data).hexdigest()
    last = newest(folder)
    if last is not None and _digest(last) == digest:
        return last, False
    results = scores_rb3.read_bytes(data, source)
    modified = datetime.datetime.fromtimestamp(mtime)
    if last is not None and modified <= last.taken:
        modified = last.taken + datetime.timedelta(minutes=1)
    folder.mkdir(parents=True, exist_ok=True)
    for fmt in ("%Y-%m-%dT%H%M", "%Y-%m-%dT%H%M%S"):
        path = folder / f"{PREFIX}{modified.strftime(fmt)}{SUFFIX}"
        if not path.exists():
            break
    else:
        raise FileExistsError(f"two different RB3 saves with the same modified time {modified:%Y-%m-%d %H:%M:%S}")
    body = json.dumps(to_json(results, digest, pathlib.Path(source).name), separators=(",", ":")).encode("utf-8")
    score_model.write_gz(path, body, "rb3_results.json", mtime)
    return Snapshot(path, taken(path.name)), True


def _save_bytes(path):
    inner = scores_rb3.unpack_360(path)
    return path.read_bytes() if inner is None else inner


def read_current(score_path, save_path, folder):
    try:
        return _read_current(score_path, save_path, folder)
    except (scores_rb3.Rb3SaveError, OSError) as exc:
        raise LevelError(f"Rock Band 3 save: {exc}")


# score file, the header's Snapshot part, warning
def _read_current(score_path, save_path, folder):
    if score_path:
        path = pathlib.Path(score_path)
        modified = datetime.datetime.fromtimestamp(path.stat().st_mtime)
        return (scores_rb3.score_file(scores_rb3.read(path).records), f"Scores from {path.name} {us_stamp(modified)}",
                "")
    if not save_path:
        if newest(folder) is None:
            raise SetupError("No Rock Band 3 save found (set RB3_SAVE_PATH in settings.py)")
    path = pathlib.Path(save_path) if save_path else None
    if path is not None and path.is_file():
        snap, _written = save(_save_bytes(path), path.stat().st_mtime, folder, path)
        return parse(snap), f"Snapshot {us_stamp(snap.taken)}", ""
    if newest(folder) is None:
        raise MissingInputError(f"Rock Band 3 save not found at {path} (RB3_SAVE_PATH in settings.py)")
    snap, sf = score_model.newest_readable(folder, taken, parse)
    if snap is None:
        raise LevelError(f"No Rock Band 3 save at {path} and no readable snapshots in {folder}")
    where = f"save not found at {path}" if path else "RB3_SAVE_PATH isn't set"
    return sf, f"Snapshot {us_stamp(snap.taken)}", f"{where} - reporting the last snapshot"