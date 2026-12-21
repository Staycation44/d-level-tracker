"""
PLAYLISTS: the list tabs built around D level and dd, after the star targets (targets.py), at every level

    Climb, Below expected, dd gains

    RATING (settings.py) picks:
        "both" all of them
        "d_level" no dd gains
        "dd" no Below expected, Climb without D level numbers

    D level is still fitted with RATING = "dd" every list's Expected % comes from it

    Climb               each song near your D Level, at any level (climb.py)
    Below expected      Played charts at any level (above 0.5x D level) whose results are furthest below Expected
    dd gains            Every played chart at any level where reaching max Expected would add 1+ dd, most first

MAX EXPECTED is the top of a chart's Expected range, used for dd gains
"""

import math

import numpy as np
import pandas as pd

from d_level.columns import LEVEL_AT
from d_level.levels import LEVELS
from d_level.progress import climb, d_model, join, level_fit, pp, targets


# Below expected count
TOP = 50
TIER = targets.TIER
PP_GAIN = f"+{pp.NAME}"
PP_GAINS = f"{pp.NAME} gains"
MIN_PP_GAIN = 1.0

LIST_FORMATS = {LEVEL_AT: "+0.000;-0.000;0.000", PP_GAIN: "+#,##0.0;-#,##0.0;0.0",
                **dict.fromkeys(climb.SHARES, "0.0%")}

# stored result D (scaled for speed)
def _play_d(c):
    return d_model.effective_d(c["D"], c["current"].get("speed"))

# a play's fade weight in the fit at this D level
def _fade_weight(play_d, level):
    return float(d_model.weights(np.array([math.log(play_d)]), math.log(level))[0])


def _row(c):
    return {"Title": c["title"], "Artist": c["artist"], "Charter": c["charter"], 
            "Level": c["level"].title(), TIER: c["group"], "D": c["D"]}


def _frame(rows, columns):
    return pd.DataFrame(rows, columns=columns)

# a playlist tab
def _playlist(name, yd, lines=(), section=None, table=None):
    if table is None:
        lines = [level_fit.no_level_line(yd)]
    return targets.TargetResult(name, lines=list(lines), kind=targets.PLAYLIST,
                                sections=[] if table is None else [(section, table, None)])


# each result below its Expected %
def _to_expected(yd):
    table = yd.table
    if table is None or not len(table) or math.isnan(yd.value):
        return {}
    out = {}
    for key, gain in zip(zip(table['level'], table['song_path']), d_model.gains_to_expected(table)):
        if not pd.isna(gain):
            out.setdefault(key, float(gain))
    return out


# ---------------
# Below expected
# ---------------

# a result's misses as doublings beyond what Expected allows at this D level
# 0 = as expected, 1 = twice expected misses, -1 = half - read at the middle of a whole percent's range
def misses_vs_expected(d, notes, pct, fc, speed, level, exact=None):
    if (fc or pct is None or pct >= 100 or not d or level is None or not level == level or level <= 0
            or (speed is not None and speed < join.FULL_SPEED)):
        return None
    ex = [exact] if exact is not None and exact == exact else None
    low, high = d_model.bounds([pct], [False], [notes if notes else np.nan], ex)
    mid = (low[0] + high[0]) / 2 if np.isfinite(low[0]) else high[0]
    return float(mid - (d_model.ANCHOR + d_model.SLOPE * math.log(d / level)))


# every played chart the fit still weights (any level)
def below_expected(charts, yd, game):
    level = yd.value
    columns = ["Title", "Artist", "Charter", "Level", TIER, "D", "Expected", "Now", LEVEL_AT]
    title = "Below expected"
    if math.isnan(level):
        return _playlist(title, yd)
    weighted = [(c, _fade_weight(_play_d(c), level)) for c in charts
                if c["current"] is not None and c["D"] and join.is_full_speed(c["current"])]
    played = [(c, w) for c, w in weighted if w > 0]
    gains = _to_expected(yd)
    rows = []
    for c, weight in played:
        rec = c["current"]
        play_d = _play_d(c)
        gap = misses_vs_expected(play_d, c.get("notes"), rec["pct"], rec["fc"], rec["speed"], level,
                                 rec.get("pct_exact"))
        if gap is not None and gap > 0:
            e = d_model.expected(play_d, level, c.get("notes"))
            rows.append({**_row(c), "Expected": d_model.expected_text(e),
                         "Now": targets.now_text(rec, game),
                         LEVEL_AT: gains.get((c["level"], c["song_path"])),
                         "_rank": gap * weight})
    rows.sort(key=lambda r: -r["_rank"])
    table = _frame(rows[:TOP], columns)
    return _playlist(title, yd, [f"{len(rows):,} of {len(played):,} results near your level are below Expected"],
                     f"{len(table)} played charts below your Expected %", table)


# ---------
# dd gains
# ---------

# max Expected: the top of Expected's range
def _max_expected(e):
    return (100, True) if e.high_fc else (e.high, False)


# every played chart (any level) where max Expected would add at least MIN_PP_GAIN pp, most first
def pp_gains(charts, yd, game, points, gains):
    level = yd.value
    columns = ["Title", "Artist", "Charter", "Level", TIER, "D", "Expected", "Now", PP_GAIN]
    if math.isnan(level):
        return _playlist(PP_GAINS, yd)
    rows = []
    for c in charts:
        mine = points.by_level.get(c["level"]) or {}
        by_path, by_key = mine.get("per_chart", pd.Series(dtype=float)), mine.get("per_key", pd.Series(dtype=float))
        rec = c["current"]
        if rec is None or not c["D"] or not join.is_full_speed(rec) or rec["fc"] or rec["pct"] is None:
            continue
        play_d = _play_d(c)
        e = d_model.expected(play_d, level, c.get("notes"))
        if e is None:
            continue
        pct, fc = _max_expected(e)
        if not fc and pct <= rec["pct"]:
            continue
        now = by_path.get(c["song_path"], by_key.get(c["key"]))
        now = None if now is None or pd.isna(now) else float(now)
        at = pp.result_pp(play_d, c.get("notes"), pct, fc)
        gain = gains.gain(at, now)
        if gain < MIN_PP_GAIN:
            continue
        rows.append({**_row(c), "Expected": d_model.expected_text(e), "Now": targets.now_text(rec, game),
                     PP_GAIN: gain})
    rows.sort(key=lambda r: -r[PP_GAIN])
    table = _frame(rows, columns)
    return _playlist(PP_GAINS, yd, [f"{PP_GAIN}: what the top of the Expected range would add to your {pp.NAME}"],
                     f"{len(table):,} played charts that would add {MIN_PP_GAIN:.0f}+ {pp.NAME}, most first", table)


# the list tabs in order, based on RATING choice
def all_lists(by_level, yd, game, rating="both", points=None):
    show_d = rating != "dd"
    charts = [c for lvl in LEVELS for c in by_level.get(lvl, ())]
    out = [climb.climb(by_level, yd, game, show_d)]
    if show_d:
        out.append(below_expected(charts, yd, game))
    if points is not None:
        out.append(pp_gains(charts, yd, game, points, pp.Gains(points.plays["pp"])))
    return out