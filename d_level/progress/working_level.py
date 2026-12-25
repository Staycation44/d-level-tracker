"""
WORKING LEVEL: the EMHX level you've been playing, which the report follows

calculated from the history every run, no state is saved

settings.WORKING_LEVEL / --level override the level the report covers, D Level history keeps the levels played
"""

import itertools

from d_level.levels import LEVELS, level_above
from d_level.progress import join, results

# plays a level needs at one point to color it
MIN_ACTIVE = 3

# the working level: qualifying charts over the last WINDOW non-quiet points
UP_MIN = 10
WINDOW = 5
DOWN_RATIO = 5


def improved(before, after):
    if not results.is_full_speed(after):
        return False
    if not results.is_full_speed(before):
        return True
    return bool(results.better_in(before, after))


def active_results(before_file, after_file, level):
    before = join.scope_scores(before_file, level) if before_file is not None else {}
    after = join.scope_scores(after_file, level)
    return sum(improved(before.get(md5), entry) for md5, entry in after.items())


def full_speed_completed(score_file, level):
    return sum(results.is_full_speed(e) for e in join.scope_scores(score_file, level).values())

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