"""
CLIMB: the songs nearest your D Level, each at the level that fits it (its goal), at every level

    beaten          a full-speed result of BEATEN% (90%+) or an FC, at that level or higher
    goal            the highest level above the song's highest beaten level whose chart D is within LOW-HIGH x D Level
    list            the TOP songs whose goal is nearest D Level (|ln(D / D Level)|), shown easiest first
    fade            past a level's line (official.FADE_LINES) the level keeps its natural share of the list 
                    (its share of the TOP nearest goals before any fade, rounded down) x (1 - ln(D Level / line) / ln(width)),
    fill            if selected songs is < TOP, fill list with unbeaten charts nearest D Level, from EMHX levels that aren't fading
    level table     EMHX Completion on Charts tab, % of charts by level

Columns: Title, Artist, Charter, Level, CalcTier (Expert tier), D, Expected, Best
"""

import math

import pandas as pd

from d_level.columns import D_LEVEL
from d_level.levels import LEVELS
from d_level.progress import d_model, join, official
from d_level.progress.chart_list import CHART_COLUMNS, ChartList, chart_row, without_level
from d_level.values import floor_share

NAME = "Climb"
TOP = 50
LOW, HIGH = 0.8, 1.1                    # the goal window, x D Level
BEATEN = 90                             # a full-speed result of 90%+ (or an FC) beats a chart
COLUMNS = [*CHART_COLUMNS, "Expected", "Best"]
TABLE_COLUMNS = ["Level", "Songs", "Completed", "Completion"]


# how much of its natural share a level keeps at this D Level (1: not fading)
def fade(level, d_level):
    line = official.FADE_LINES.get(level)
    if line is None or d_level <= line:
        return 1.0
    return max(0.0, 1 - math.log(d_level / line) / math.log(official.FADE_WIDTH[level]))


def beaten(r):
    return join.is_full_speed(r) and bool(r["fc"] or (r["pct"] or 0) >= BEATEN)


def highest_beaten(charts):
    return max((LEVELS.index(c["level"]) for c in charts if beaten(c["current"])), default=-1)


# Best: the result at the song's highest level with any result
def best_text(charts, game):
    played = [c for c in charts if c["current"] is not None]
    if not played:
        return None
    c = played[-1]
    r = c["current"]
    result = "FC" if r["fc"] else f"{math.floor(r['pct'] or 0)}%"
    return f"{c['level'].title()} {result} {game.star_label(r['stars'])}{join.speed_tag(r.get('speed'))}"


# the goals: (window goals, fill candidates), each [(distance, chart)]
def goals(songs, d_level):
    faded = {lvl: fade(lvl, d_level) for lvl in LEVELS}
    window, near = [], []
    for charts in songs.values():
        hi = highest_beaten(charts)
        above = [c for c in charts if LEVELS.index(c["level"]) > hi and join.has_d(c)]
        inside = [c for c in above if LOW * d_level <= c["D"] <= HIGH * d_level]
        if inside:
            window.append((abs(math.log(inside[-1]["D"] / d_level)), inside[-1]))
        live = [c for c in above if faded[c["level"]] >= 1]
        if live:
            c = min(live, key=lambda c: abs(math.log(c["D"] / d_level)))
            near.append((abs(math.log(c["D"] / d_level)), c))
    return window, near


def _nearest(items, n):
    return sorted(items, key=lambda item: (item[0], item[1]["D"]))[:max(n, 0)]


# the TOP charts: window goals with the fade quota, then the fill
def pick(window, near, d_level):
    faded = {lvl: fade(lvl, d_level) for lvl in LEVELS}
    share = {}
    for _dist, c in _nearest(window, TOP):
        share[c["level"]] = share.get(c["level"], 0) + 1
    picked = []
    for lvl in LEVELS:
        mine = [item for item in window if item[1]["level"] == lvl]
        quota = share.get(lvl, 0) if faded[lvl] >= 1 else math.floor(share.get(lvl, 0) * faded[lvl])
        picked += _nearest(mine, quota)
    taken = {c["song_path"] for _d, c in picked}
    rest = [item for item in window if item[1]["song_path"] not in taken and faded[item[1]["level"]] >= 1]
    picked += _nearest(rest, TOP - len(picked))
    taken = {c["song_path"] for _d, c in picked}
    fill = _nearest([item for item in near if item[1]["song_path"] not in taken], TOP - len(picked))
    return [c for _d, c in picked + fill]


# per-level songs and completed, a result at a higher level counting for the levels below
def level_table(songs):
    rows = []
    for i, lvl in enumerate(LEVELS):
        here = [charts for charts in songs.values() if any(c["level"] == lvl for c in charts)]
        if not here:
            continue
        above = [[c for c in charts if LEVELS.index(c["level"]) >= i] for charts in here]
        done = sum(any(c["current"] is not None for c in charts) for charts in above)
        rows.append({"Level": lvl.title(), "Songs": len(here), "Completed": done,
                     "Completion": floor_share(done, len(here))})
    return pd.DataFrame(rows, columns=TABLE_COLUMNS)


# the Climb tab
def climb(by_level, yd, game, show_d=True):
    songs = join.by_song(by_level)
    d_level = yd.value
    if math.isnan(d_level):
        return without_level(NAME, yd)
    window, near = goals(songs, d_level)
    chosen = sorted(pick(window, near, d_level), key=lambda c: c["D"])
    rows = []
    for c in chosen:
        e = d_model.expected(c["D"], d_level, c.get("notes"))
        rows.append({**chart_row(c), "Expected": d_model.expected_text(e) if e is not None else None,
                     "Best": best_text(songs[c["song_path"]], game)})
    near_you = f"your {D_LEVEL}" if show_d else "your level"
    return ChartList(NAME, [], f"{len(rows)} songs nearest {near_you}, easiest first",
                     pd.DataFrame(rows, columns=COLUMNS), chosen)