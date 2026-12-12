"""
PLAYLISTS: the chart lists built around D level and dd

    pre-Expert   Step up, Below expected, dd gains
    Expert       Next up, Below expected, dd gains   (after 5★ / 6★ / 7★ / FC)

    RATING (settings.py) picks: 
        "both" all of them
        "d_level" no dd gains
        "dd" no Below expected, 'Step up' and 'Next up' without D level numbers

    D level is still fitted with RATING = "dd" every list's Expected % comes from it


    Step up             Charts you are expected to be able to hit ~95%, just around and beyond your level
    Below expected      Played charts (above 0.5x D level) whose results are furthest below Expected
    Next up             Unplayed charts nearest your D level (Expected ~97-98%), easiest first
    dd gains            Every played chart where reaching max Expected would add 1+ dd, most first

MAX EXPECTED is the top of a chart's Expected range, used for dd gains
"""

import dataclasses
import math

import numpy as np
import pandas as pd

from d_level.columns import D_LEVEL, LEVEL_AT
from d_level.progress import d_model, join, level_fit, pp, targets
from d_level.progress.step_up import step_up_target
from d_level.levels import LEVELS


# Below expected and Next up count
TOP = 50
TIER = targets.TIER
PP_GAIN = f"+{pp.NAME}"
LIST_FORMATS = {LEVEL_AT: "+0.000;-0.000;0.000", PP_GAIN: "+#,##0.0;-#,##0.0;0.0"}
PP_GAINS = f"{pp.NAME} gains"
MIN_PP_GAIN = 1.0



def _expected(c, level):
    return d_model.expected(c["D"], level, c.get("notes"))

# stored result D (scaled for speed)
def _play_d(c):
    return d_model.effective_d(c["D"], c["current"].get("speed"))

# a play's fade weight in the fit at this D level
def _fade_weight(play_d, level):
    return float(d_model.weights(np.array([math.log(play_d)]), math.log(level))[0])


def _row(c):
    return {"Title": c["title"], "Artist": c["artist"], "Charter": c["charter"], TIER: c["group"], "D": c["D"]}


def _frame(rows, columns):
    return pd.DataFrame(rows, columns=columns)

# each result at this level below its Expected %
# + the D level raising it to Expected adds
def _to_expected(yd, level):
    table = yd.table
    if table is None or not len(table) or math.isnan(yd.value):
        return pd.Series(dtype=float)
    gains = d_model.gains_to_expected(table)
    mine = (table['level'] == level).to_numpy()
    out = pd.Series(gains.to_numpy()[mine], index=table['song_path'].to_numpy()[mine]).dropna()
    return out[~out.index.duplicated()]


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


# every played chart the fit still weights), ranked by misses beyond Expected x fade weight
def below_expected(charts, main, yd, game):
    level = yd.value
    columns = ["Title", "Artist", "Charter", TIER, "D", "Expected", "Now", LEVEL_AT]
    title = "Below expected"
    if math.isnan(level):
        return targets.TargetResult(title, "", None, None, pd.DataFrame(), lines=[level_fit.no_level_line(yd)],
                                    sections=[], left=0, in_summary=False, kind=targets.PLAYLIST)
    weighted = [(c, _fade_weight(_play_d(c), level)) for c in charts
                if c["current"] is not None and c["D"] and join.is_full_speed(c["current"])]
    played = [(c, w) for c, w in weighted if w > 0]
    gains = _to_expected(yd, main.level)
    rows = []
    for c, weight in played:
        rec = c["current"]
        play_d = _play_d(c)
        gap =misses_vs_expected(play_d, c.get("notes"), rec["pct"], rec["fc"], rec["speed"], level,
                                 rec.get("pct_exact"))
        if gap is not None and gap > 0:
            e = d_model.expected(play_d, level, c.get("notes"))
            rows.append({**_row(c), "Expected": d_model.expected_text(e),
                         "Now": targets.now_text(rec, game),
                         LEVEL_AT: float(gains[c["song_path"]]) if c["song_path"] in gains.index else None,
                         "_rank": gap * weight})
    rows.sort(key=lambda r: -r["_rank"])
    table = _frame(rows[:TOP], columns)
    return targets.TargetResult(
        title, f"played charts above {d_model.FADE[0]}x {D_LEVEL}", len(played), len(played) - len(rows),
        pd.DataFrame(), left=len(rows), in_summary=False, kind=targets.PLAYLIST,
        lines=[f"{len(rows):,} of {len(played):,} results near your level are below Expected"],
        sections=[(f"{len(table)} played charts below your Expected %", table, None)])


# ---------
# Next up
# ---------

# unplayed charts nearest D level (expected ~97-98%)
def next_up(charts, yd, game, show_d=True):
    level = yd.value
    columns = ["Title", "Artist", "Charter", TIER, "D", "Expected"]
    title = "Next up"
    if math.isnan(level):
        return targets.TargetResult(title, "", None, None, pd.DataFrame(), sections=[], left=0,
                                    lines=[level_fit.no_level_line(yd)], in_summary=False, kind=targets.PLAYLIST)
    unplayed = []
    for c in charts:
        if c["current"] is not None or not c["D"]:
            continue
        e = _expected(c, level)
        if e is not None:
            unplayed.append({**_row(c), "Expected": d_model.expected_text(e)})
    harder = sum(r["D"] > level for r in unplayed)
    rows = sorted(unplayed, key=lambda r: (abs(math.log(r["D"] / level)), r["D"]))[:TOP]    # nearest D level
    rows = sorted(rows, key=lambda r: r["D"])                                               # shown easiest first
    if show_d:
        lines = [f"Unplayed charts: {len(unplayed):,}, {harder:,} of them harder than your {D_LEVEL} ({level:.3f})"]
        section = f"{len(rows)} unplayed charts nearest your {D_LEVEL}"
    else:
        lines = [f"Unplayed charts: {len(unplayed):,}, {harder:,} of them harder than your level"]
        section = f"{len(rows)} unplayed charts nearest your level"
    return targets.TargetResult(title, "unplayed charts", None, None, pd.DataFrame(), left=len(unplayed),
                                lines=lines, sections=[(section, _frame(rows, columns), None)], in_summary=False,
                                kind=targets.PLAYLIST)


# ---------
# dd gains
# ---------

# max Expected: the top of Expected's range
def _max_expected(e):
    return (100, True) if e.high_fc else (e.high if e.high is not None else e.pct, False)


# every played chart where max Expected would add at least MIN_PP_GAIN pp, most first
def pp_gains(charts, main, yd, game, points, gains):
    level = yd.value
    columns = ["Title", "Artist", "Charter", TIER, "D", "Expected", "Now", PP_GAIN]
    if math.isnan(level):
        return targets.TargetResult(PP_GAINS, "", None, None, pd.DataFrame(), lines=[level_fit.no_level_line(yd)],
                                    sections=[], left=0, in_summary=False, kind=targets.PLAYLIST)
    mine = points.by_level.get(main.level) or {}
    by_path, by_key = mine.get("per_chart", pd.Series(dtype=float)), mine.get("per_key", pd.Series(dtype=float))
    rows = []
    for c in charts:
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
    return targets.TargetResult(
        PP_GAINS, "played charts", len(rows), None, pd.DataFrame(), left=len(rows), in_summary=False,
        kind=targets.PLAYLIST,
        lines=[f"{PP_GAIN}: what the top of the Expected range would add to your {pp.NAME}"],
        sections=[(f"{len(table):,} played charts that would add {MIN_PP_GAIN:.0f}+ {pp.NAME}, most first", table,
                   None)])


# the playlists in tab order, based on RATING choice
def all_goals(score_file, main, joins, charts, yd, game, rating="both", points=None):
    show_d = rating != "dd"
    gains = pp.Gains(points.plays["pp"]) if points is not None else None
    first = (next_up(charts, yd, game, show_d) if main.level == LEVELS[-1]
             else step_up_target(score_file, main, joins, yd, game, show_d))
    out = [first]
    if show_d:
        out.append(below_expected(charts, main, yd, game))
    if points is not None:
        out.append(pp_gains(charts, main, yd, game, points, gains))
    return out


# every target for the report (all_targets)
@dataclasses.dataclass
class AllTargets:
    results: list
    newly: dict


# every target/playlist for the report at working level (drives the tabs/data needed)
def all_targets(score_file, main, history, game, joins, yd, rating="both", points=None):
    expert = main.level == LEVELS[-1]
    target_list = list(game.targets) if expert else []
    charts = targets.charts_for(main, score_file)
    pair = history.last_two()
    before = [c["current"] for c in targets.charts_for(main, pair[0])] if pair and target_list else None

    results, newly = [], {}
    for t in target_list:
        result = targets.evaluate(t, charts, game, before)
        for path in result.newly or ():
            newly.setdefault(path, []).append(t.name)
        results.append(result)
    results += all_goals(score_file, main, joins, charts, yd, game, rating, points)
    return AllTargets(results, newly)