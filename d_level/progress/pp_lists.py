"""
PP LISTS: the lists that rank charts by the dd they would add, and Climb's +dd column

    dd gains        Every played chart at any level where reaching max Expected would add MIN_DD_GAIN+ dd, most first
                    (TOP_GAINS at most)
    dd stretch      Unplayed songs where reaching max Expected would add the most dd (MIN_DD_GAIN+), kept to charts
                    above your highest beaten level with the low end of Expected at climb.BEATEN% or better
                    (about a 75% chance to beat it, up to ~1.6x D Level)
    with_gain       +dd added to a finished list, which doesn't change its picks

MAX EXPECTED is the top of a chart's Expected range, used for every +dd
"""

import dataclasses
import math

import pandas as pd

from d_level.levels import LEVELS
from d_level.progress import climb, d_model, join, pp, targets
from d_level.progress.chart_list import CHART_COLUMNS, ChartList, chart_row, play_d, without_level

GAINS = f"{pp.NAME} gains"
STRETCH = f"{pp.NAME} stretch"
PP_GAIN = f"+{pp.NAME}"
EXPLAINER = f"{PP_GAIN}: what the top of the Expected range would add to your {pp.NAME}"
STYLES = {PP_GAIN: (10, "+#,##0.00;-#,##0.00;0.00")}

# dd gains count, so a low MIN_DD_GAIN never lists the whole library
TOP_GAINS = 500

# dd stretch count
TOP_STRETCH = 50


# max Expected: the top of Expected's range
def _max_expected(e):
    return (100, True) if e.high_fc else (e.high, False)


# what max Expected would add to the pp total, for any chart
class MaxGain:
    def __init__(self, level, points):
        self.level = level
        self.by_level = points.by_level
        self.gains = pp.Gains(points.plays["pp"])

    # the chart's current pp, None when it has no counted play
    def _now(self, c):
        mine = self.by_level.get(c["level"])
        now = None if mine is None else mine["per_chart"].get(c["song_path"], mine["per_key"].get(c["key"]))
        return None if now is None or pd.isna(now) else float(now)

    # 0 when the result is already there, None without an Expected
    def __call__(self, c):
        rec = c["current"] if join.is_full_speed(c["current"]) else None
        d = c["D"] if rec is None else play_d(c)
        e = d_model.expected(d, self.level, c.get("notes"))
        if e is None:
            return None
        pct, fc = _max_expected(e)
        if rec is not None and (rec["fc"] or (not fc and pct <= (rec["pct"] or 0))):
            return 0.0
        return max(self.gains.gain(pp.result_pp(d, c.get("notes"), pct, fc), self._now(c)), 0.0)


# a finished list with its +dd column
def with_gain(chart_list, gain):
    if chart_list.table is None:
        return chart_list
    table = chart_list.table.assign(**{PP_GAIN: pd.Series([gain(c) for c in chart_list.charts], dtype=float).round(2)})
    return dataclasses.replace(chart_list, table=table, styles={**chart_list.styles, **STYLES})


# at least MIN_DD_GAIN, and never a gain that shows as 0.00
def _enough(gain, least):
    return gain is not None and gain >= max(least, 0.005)


# every played chart (any level) where max Expected would add at least MIN_DD_GAIN, most first
def gains(charts, yd, game, gain, least):
    if math.isnan(yd.value):
        return without_level(GAINS, yd, dd=True)
    rows = []
    for c in charts:
        rec = c["current"]
        if rec is None or not c["D"] or not join.is_full_speed(rec) or rec["fc"] or rec["pct"] is None:
            continue
        added = gain(c)
        if not _enough(added, least):
            continue
        e = d_model.expected(play_d(c), yd.value, c.get("notes"))
        rows.append({**chart_row(c), "Expected": d_model.expected_text(e), "Now": targets.now_text(rec, game),
                     PP_GAIN: added})
    rows.sort(key=lambda r: -r[PP_GAIN])
    table = pd.DataFrame(rows[:TOP_GAINS], columns=[*CHART_COLUMNS, "Expected", "Now", PP_GAIN])
    count = f"Top {TOP_GAINS} of {len(rows):,}" if len(rows) > TOP_GAINS else f"{len(rows)}"
    amount = f"{least:g}+ " if least else ""
    return ChartList(GAINS, [EXPLAINER], f"{count} played charts that would add {amount}{pp.NAME}, most first", table, styles=STYLES, dd=True)


# unplayed songs you'd likely beat that would add at least MIN_DD_GAIN, each at its best level, most first
def stretch(by_level, yd, gain, least):
    level = yd.value
    if math.isnan(level):
        return without_level(STRETCH, yd, dd=True)
    rows = []
    for charts in join.by_song(by_level).values():
        beaten = climb.highest_beaten(charts)
        best = None
        for c in charts:
            if LEVELS.index(c["level"]) <= beaten or join.is_full_speed(c["current"]) or not join.has_d(c):
                continue
            e = d_model.expected(c["D"], level, c.get("notes"))
            if e is None or not (e.low_fc or e.low >= climb.BEATEN):
                continue
            added = gain(c)
            if _enough(added, least) and (best is None or added > best[PP_GAIN]):
                best = {**chart_row(c), "Expected": d_model.expected_text(e), PP_GAIN: added}
        if best is not None:
            rows.append(best)
    rows.sort(key=lambda r: -r[PP_GAIN])
    table = pd.DataFrame(rows[:TOP_STRETCH], columns=[*CHART_COLUMNS, "Expected", PP_GAIN])
    count = f"Top {TOP_STRETCH} of {len(rows):,}" if len(rows) > TOP_STRETCH else f"{len(rows)}"
    return ChartList(STRETCH, [EXPLAINER], f"{count} unplayed songs by {PP_GAIN}", table, styles=STYLES, dd=True)