"""
DD GAINS: the charts that would add the most dd

    dd Gains        Charts where reaching max Expected would add MIN_DD_GAIN+ dd, most first
        played      any level (TOP_PLAYED at most)
        unplayed    each song's best chart above its highest beaten EMH

MAX EXPECTED is the top of a chart's Expected range, used for every +dd
"""

import math

import pandas as pd

from d_level.columns import DD
from d_level.levels import LEVELS
from d_level.progress import d_model, dd, join, results
from d_level.progress.chart_list import CHART_COLUMNS, UNPLAYED, ChartList, chart_row, play_d, without_level

NAME = f"{DD} Gains"
DD_GAIN = f"+{DD}"
STYLES = {DD_GAIN: (10, "+#,##0.00;-#,##0.00;0.00")}

# most rows listed, so a low MIN_DD_GAIN never lists the whole library
TOP_PLAYED = 500
TOP_UNPLAYED = 50


# max Expected: the top of Expected's range
def _max_expected(e):
    return (100, True) if e.high_fc else (e.high, False)

# what max Expected would add to the dd total, for any chart
class MaxGain:
    def __init__(self, level, points):
        self.level = level
        self.by_level = points.by_level
        self.gains = dd.Gains(points.plays[DD])

    # the chart's current dd, None when it has no counted play
    def _now(self, c):
        mine = self.by_level.get(c["level"])
        now = None if mine is None else mine["per_chart"].get(c["song_path"], mine["per_key"].get(c["key"]))
        return None if now is None or pd.isna(now) else float(now)

    # 0 when the result is already there, None without an Expected
    def __call__(self, c):
        rec = c["current"] if results.is_full_speed(c["current"]) else None
        d = c["D"] if rec is None else play_d(c)
        e = d_model.expected(d, self.level, c.get("notes"))
        if e is None:
            return None
        pct, fc = _max_expected(e)
        if rec is not None and (rec["fc"] or (not fc and pct <= (rec["pct"] or 0))):
            return 0.0
        return max(self.gains.gain(dd.result_dd(d, c.get("notes"), pct, fc), self._now(c)), 0.0)

# at least MIN_DD_GAIN, and never a gain that shows as 0.00
def _enough(gain, least):
    return gain is not None and gain >= max(least, 0.005)

# played charts (any level) where max Expected would add at least MIN_DD_GAIN, most first
def _played(charts, level, game, gain, least):
    rows = []
    for c in charts:
        rec = c["current"]
        if rec is None or not c["D"] or not results.is_full_speed(rec) or rec["fc"] or rec["pct"] is None:
            continue
        added = gain(c)
        if not _enough(added, least):
            continue
        e = d_model.expected(play_d(c), level, c.get("notes"))
        rows.append({**chart_row(c), "Expected": d_model.expected_text(e), "Now": results.now_text(rec, game),
                     DD_GAIN: added})
    return sorted(rows, key=lambda r: -r[DD_GAIN])

# unplayed songs with at least MIN_DD_GAIN, each at its best EMHX, most first
def _unplayed(by_level, level, gain, least):
    rows = []
    for charts in join.by_song(by_level).values():
        beaten = results.highest_beaten(charts)
        best = None
        for c in charts:
            if LEVELS.index(c["level"]) <= beaten or results.is_full_speed(c["current"]) or not join.has_d(c):
                continue
            e = d_model.expected(c["D"], level, c.get("notes"))
            if e is None or not (e.low_fc or e.low >= results.BEATEN):
                continue
            added = gain(c)
            if _enough(added, least) and (best is None or added > best[DD_GAIN]):
                best = {**chart_row(c), "Expected": d_model.expected_text(e), "Now": UNPLAYED, DD_GAIN: added}
        if best is not None:
            rows.append(best)
    return sorted(rows, key=lambda r: -r[DD_GAIN])

# the dd Gains tab
def gains(by_level, yd, game, gain, least):
    level = yd.value
    if math.isnan(level):
        return without_level(NAME, yd, dd=True)
    charts = [c for lvl in LEVELS for c in by_level.get(lvl, ())]
    unplayed = _unplayed(by_level, level, gain, least)[:TOP_UNPLAYED]
    rows = sorted(_played(charts, level, game, gain, least)[:TOP_PLAYED] + unplayed, key=lambda r: -r[DD_GAIN])
    table = pd.DataFrame(rows, columns=[*CHART_COLUMNS, "Expected", "Now", DD_GAIN])
    return ChartList(NAME, [f"{DD_GAIN}: what the top of the Expected range would add to your {DD}"],
                     f"{len(rows)} charts by {DD_GAIN}, {len(unplayed)} unplayed", table, styles=STYLES, dd=True)