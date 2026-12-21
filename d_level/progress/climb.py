"""
CLIMB: the songs nearest your D Level, each at the level that fits it (its goal), at every level

    beaten          a full-speed result of BEATEN% (90%+) or an FC, at that level or higher
    goal            the highest level above the song's highest beaten level whose chart D is within LOW-HIGH x D Level
                    (none: the song isn't listed)
    list            the TOP songs whose goal is nearest D Level (|ln(D / D Level)|), shown easiest first
    fade            past a level's line (official.FADE_LINES) the level keeps its natural share of the list (its share
                    of the TOP nearest goals before any fade, rounded down) x (1 - ln(D Level / line) / ln(width)),
                    gone by width x the line; the rest comes from levels that aren't fading
    fill            fewer than TOP goals in the window (high D Levels): topped up with each song's unbeaten chart
                    nearest D Level, from levels that aren't fading

    EMHX Completion per level: songs and completed (any result), a result at a higher level counting for the levels
                    below (analyzed songs only), beside the list

the columns: Title, Artist, Charter, Level, CalcTier (the song's Expert tier), D, Expected, Best (the result at the
song's highest level with any result: "Hard 90% 3★", "Expert FC 6★", "Expert 85% 4★ @75%")
"""

import math

import pandas as pd

from d_level.columns import D_LEVEL
from d_level.levels import LEVELS
from d_level.progress import d_model, join, level_fit, official, targets

NAME = "Climb"
TOP = 50
LOW, HIGH = 0.8, 1.1                    # the goal window, x D Level
BEATEN = 90                             # a full-speed result of 90%+ (or an FC) beats a chart
TIER = targets.TIER
COLUMNS = ["Title", "Artist", "Charter", "Level", TIER, "D", "Expected", "Best"]
TABLE_TITLE = "EMHX Completion"
TABLE_COLUMNS = ["Level", "Songs", "Completed", "Completion"]
SHARES = ("Completion",)


# how much of its natural share a level keeps at this D Level (1: not fading)
def fade(level, d_level):
    line = official.FADE_LINES.get(level)
    if line is None or d_level <= line:
        return 1.0
    return max(0.0, 1 - math.log(d_level / line) / math.log(official.FADE_WIDTH[level]))


# share rounded down to 0.1%, as the Charts tab's Completion
def _share(part, whole):
    return math.floor(part * 1000 / whole + 1e-9) / 1000 if whole else 0.0


# each song's charts, lowest level first: {song path: [chart, ...]} (charts with a D only)
def by_song(by_level):
    songs = {}
    for lvl in LEVELS:
        for c in by_level.get(lvl, ()):
            songs.setdefault(c["song_path"], []).append(c)
    return songs


def beaten(r):
    return join.is_full_speed(r) and bool(r["fc"] or (r["pct"] or 0) >= BEATEN)


def _highest_beaten(charts):
    return max((LEVELS.index(c["level"]) for c in charts if beaten(c["current"])), default=-1)


def _has_d(c):
    d = c["D"]
    return d is not None and not pd.isna(d) and d > 0


# Best: the result at the song's highest level with any result
def best_text(charts, game):
    played = [c for c in charts if c["current"] is not None]
    if not played:
        return None
    c = played[-1]
    r = c["current"]
    result = "FC" if r["fc"] else f"{math.floor(r['pct'] or 0)}%"
    text = f"{c['level'].title()} {result} {game.star_label(r['stars'])}"
    speed = r.get("speed")
    if speed is not None and not pd.isna(speed) and speed != join.FULL_SPEED:
        text += f" @{int(speed)}%"
    return text


# the goals: (window goals, fill candidates), each [(distance, chart)]
def goals(songs, d_level):
    faded = {lvl: fade(lvl, d_level) for lvl in LEVELS}
    window, near = [], []
    for charts in songs.values():
        hi = _highest_beaten(charts)
        above = [c for c in charts if LEVELS.index(c["level"]) > hi and _has_d(c)]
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
                     "Completion": _share(done, len(here))})
    return pd.DataFrame(rows, columns=TABLE_COLUMNS)


# the Climb tab: the list, EMHX Completion beside it (no list without a D Level to place it: the line, then the table)
def climb(by_level, yd, game, show_d=True):
    songs = by_song(by_level)
    table = level_table(songs)
    d_level = yd.value
    if math.isnan(d_level):
        return targets.TargetResult(NAME, lines=[level_fit.no_level_line(yd)], kind=targets.PLAYLIST,
                                    sections=[(TABLE_TITLE, table, None)])
    window, near = goals(songs, d_level)
    chosen = pick(window, near, d_level)
    rows = []
    for c in sorted(chosen, key=lambda c: c["D"]):
        e = d_model.expected(c["D"], d_level, c.get("notes"))
        rows.append({"Title": c["title"], "Artist": c["artist"], "Charter": c["charter"], "Level": c["level"].title(),
                     TIER: c["group"], "D": c["D"], "Expected": d_model.expected_text(e) if e is not None else None,
                     "Best": best_text(songs[c["song_path"]], game)})
    near_you = f"your {D_LEVEL}" if show_d else "your level"
    return targets.TargetResult(NAME, lines=[], kind=targets.PLAYLIST, aside=(TABLE_TITLE, table),
                                sections=[(f"{len(rows)} songs nearest {near_you}, easiest first",
                                           pd.DataFrame(rows, columns=COLUMNS), None)])
