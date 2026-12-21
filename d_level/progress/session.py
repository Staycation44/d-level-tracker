"""
SESSION: what changed between the two most recent snapshots

Each song in the library that changed gets one row:
    New completion      no score in previous snap, scored in current snap
    New pass            <100% speed score in previous snap, 100%+ speed score in current
    New FC              song FCed in current snap vs previous
    Stars up            +star(s) in current snap vs previous
    Accuracy up         +% in current snap vs previous
    Score up            +score in current snap vs previous
    No new best         play count increase, but no better stars/accuracy/speed/score recorded

WORKING LEVEL: the EMHX level you've been playing, which the report follows

calculated from the history every run, no state is saved

settings.WORKING_LEVEL / --level override the level the report covers, D Level history keeps the levels played
"""

import dataclasses
import itertools

import pandas as pd

from d_level import score_model
from d_level.progress import join, targets
from d_level.levels import LEVELS, level_above

# most notable first
KINDS = ["New FC", "Accuracy up", "Stars up", "Score up", "New completion", "New pass", "No new best"]
COLUMNS = ["Title", "Artist", "Charter", "Level", "Tier", "D", "Before", "After", "Changes", "SongPath"]


# improved results
def better_in(before, after):
    out = []
    if after["fc"] and not before["fc"]:
        out.append("New FC")
    if after["stars"] > before["stars"]:
        out.append("Stars up")
    if after["pct"] > before["pct"]:
        out.append("Accuracy up")
    if after["score"] is not None and after["score"] > (before["score"] or 0):
        out.append("Score up")
    return out

@dataclasses.dataclass
class Session:
    rows: pd.DataFrame
    counts: dict
    note: str = ""


def changes(before, after):
    if after is None:
        return []
    if before is None:
        return ["New completion"]
    out = []
    if not join.is_full_speed(before) and join.is_full_speed(after):
        out.append("New pass")
    out += better_in(before, after)
    if not out and after["plays"] > before["plays"]:
        out.append("No new best")
    return sorted(out, key=KINDS.index)

# help exclude OOS plays
def other_parts(scopes, key, level):
    if scopes is None or not key:
        return False
    own = (score_model.LEAD, LEVELS.index(level))
    parts = set().union(*(s.get(key, set()) for s in scopes))
    return bool(parts - {own})


def compare(joined, before_file, after_file, game, scopes=None):
    level = joined.level
    b_scores = join.scope_scores(before_file, level)
    a_scores = join.scope_scores(after_file, level)
    rows = []
    for c in joined.charts:
        b_entry, b_key = join.result(b_scores, c)
        a_entry, a_key = join.result(a_scores, c)
        before, after = targets.rec(b_entry), targets.rec(a_entry)
        found = changes(before, after)
        if found == ["No new best"] and other_parts(scopes, a_key or b_key, level):
            continue
        if not found:
            continue
        rows.append({
            "Title": c["title"], "Artist": c["artist"], "Charter": c["charter"], "Level": level.title(),
            "Tier": c["group"], "D": c["D"],
            "Before": targets.now_text(before, game), "After": targets.now_text(after, game),
            "Changes": ", ".join(found), "SongPath": c["song_path"],
            "_order": KINDS.index(found[0]), "_level": LEVELS.index(level) if level in LEVELS else -1,
        })
    df = pd.DataFrame(rows, columns=COLUMNS + ["_order", "_level"])
    return df


def _counts(df):
    counts = dict.fromkeys(KINDS, 0)
    for found in df["Changes"]:
        for kind in found.split(", "):
            counts[kind] += 1
    return counts

# every level's changes, most notable first, then the higher level, then the harder chart
def compare_all(joins, before_file, after_file, game):
    after_scopes = game.hooks.play_scopes(after_file)
    scopes = None if after_scopes is None else (game.hooks.play_scopes(before_file) or {}, after_scopes)
    frames = [f for f in (compare(j, before_file, after_file, game, scopes) for j in joins) if not f.empty]
    df = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=COLUMNS + ["_order", "_level"])
    if not df.empty:
        df = df.sort_values(["_order", "_level", "D"], ascending=[True, False, False], kind="stable")
    return df[COLUMNS].reset_index(drop=True), _counts(df)


def latest(joins, history, game):
    pair = history.last_two()
    if pair is None:
        return Session(pd.DataFrame(columns=COLUMNS), dict.fromkeys(KINDS, 0),
                       "Session needs two snapshots to compare results")
    rows, counts = compare_all(joins, *pair, game)
    return Session(rows, counts)


# --------------
# working level
# --------------

# plays a level needs at one point to color it
MIN_ACTIVE = 3

# the working level: qualifying charts over the last WINDOW non-quiet points
UP_MIN = 10
WINDOW = 5
DOWN_RATIO = 5


def improved(before, after):
    if not join.is_full_speed(after):
        return False
    if not join.is_full_speed(before):
        return True
    return bool(better_in(before, after))


def active_results(before_file, after_file, level):
    before = join.scope_scores(before_file, level) if before_file is not None else {}
    after = join.scope_scores(after_file, level)
    return sum(improved(before.get(md5), entry) for md5, entry in after.items())


def full_speed_completed(score_file, level):
    return sum(join.is_full_speed(e) for e in join.scope_scores(score_file, level).values())

# for fresh starts / limited plays
def starting_level(score_file):
    found = [lvl for lvl in LEVELS if full_speed_completed(score_file, lvl)]
    return max(found or LEVELS, key=LEVELS.index)

# qualifying charts per level
def point_counts(files):
    return [{lvl: active_results(before, after, lvl) for lvl in LEVELS} for before, after in itertools.pairwise(files)]

# level with most qualifying charts
def pick_level(counts):
    best = max(LEVELS, key=lambda lvl: (counts[lvl], LEVELS.index(lvl)))
    return best if counts[best] >= MIN_ACTIVE else None

# each point's color (D Level history)
def colors(files, counts):
    if not files:
        return []
    out = [starting_level(files[0])]
    for c in counts:
        out.append(pick_level(c) or out[-1])
    return out

# one step of the working level
def _step(level, points):
    window = points[-WINDOW:]
    total = {lvl: sum(c[lvl] for c in window) for lvl in LEVELS}
    here = LEVELS.index(level)
    up = [lvl for lvl in LEVELS[here + 1:] if total[lvl] >= UP_MIN and total[lvl] >= total[level]]
    if up:
        return up[-1]
    down = [lvl for lvl in LEVELS[:here] if total[lvl] >= UP_MIN and total[lvl] >= DOWN_RATIO * total[level]]
    return max(down, key=lambda lvl: (total[lvl], LEVELS.index(lvl))) if down else level

# the working level after each point's counts
def ratchet(start, counts):
    level, points = start, []
    for c in counts:
        if any(c.values()):
            points.append(c)
            level = _step(level, points)
    return level

# the level the report covers: the override, else the working level after the last point
def working_level(files, counts, override="auto"):
    if override and override != "auto":
        return override
    return ratchet(starting_level(files[0]), counts)

# levels that get a detail tab: auto is the working level and the next one up (Expert alone at Expert)
def detail_levels(working, setting="auto"):
    if setting is None or setting == "auto":
        chosen = {working}
        if level_above(working):
            chosen.add(level_above(working))
    else:
        if isinstance(setting, str):
            setting = [setting]
        chosen = set(setting) | {working}
    return [lvl for lvl in LEVELS if lvl in chosen]