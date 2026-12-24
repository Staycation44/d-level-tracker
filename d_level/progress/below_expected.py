"""
BELOW EXPECTED: played charts at any level (above 0.5x D Level) whose results are furthest below Expected

ranked by how many times more misses than Expected (in doublings) x the play's fade weight in the D Level fit
+D Level at Expected: what reaching the middle of the Expected range would add to D Level
"""

import math

import numpy as np
import pandas as pd

from d_level.columns import LEVEL_AT
from d_level.progress import d_model, join, targets
from d_level.progress.chart_list import CHART_COLUMNS, ChartList, chart_row, play_d, without_level

NAME = "Below expected"
TOP = 50
STYLES = {LEVEL_AT: (17, "+0.000;-0.000;0.000")}


# a play's fade weight in the fit at this D level
def _fade_weight(d, level):
    return float(d_model.weights(np.array([math.log(d)]), math.log(level))[0])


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
    if math.isnan(level):
        return without_level(NAME, yd)
    weighted = [(c, _fade_weight(play_d(c), level)) for c in charts
                if c["current"] is not None and c["D"] and join.is_full_speed(c["current"])]
    played = [(c, w) for c, w in weighted if w > 0]
    gains = _to_expected(yd)
    rows = []
    for c, weight in played:
        rec = c["current"]
        d = play_d(c)
        gap = misses_vs_expected(d, c.get("notes"), rec["pct"], rec["fc"], rec["speed"], level,
                                 rec.get("pct_exact"))
        if gap is not None and gap > 0:
            e = d_model.expected(d, level, c.get("notes"))
            rows.append({**chart_row(c), "Expected": d_model.expected_text(e),
                         "Now": targets.now_text(rec, game),
                         LEVEL_AT: gains.get((c["level"], c["song_path"])),
                         "_rank": gap * weight})
    rows.sort(key=lambda r: -r["_rank"])
    table = pd.DataFrame(rows[:TOP], columns=[*CHART_COLUMNS, "Expected", "Now", LEVEL_AT])
    return ChartList(NAME, [f"{len(rows):,} of {len(played):,} results near your level are below Expected"],
                     f"{len(table)} played charts below your Expected %", table, styles=STYLES)