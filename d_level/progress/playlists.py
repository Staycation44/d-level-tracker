"""
PLAYLISTS: the chart lists built around D level

    pre-Expert   Step up, Below expected
    Expert       Next up, Below expected   (after 5★ / 6★ / 7★ / FC)


    Step up             Charts you are expected to be able to hit ~95%, just around and beyond your level
                        only songs charted at your current EMH level are listed, disappears once expert is reached
                        an all-FC record (no D level shown) is read from its floor, the hardest FC's D
    Below expected      Played charts (above 0.5x D level) whose results are furthest below Expected
    Next up             Unplayed charts nearest your D level (Expected ~97-98%), easiest first
"""

import dataclasses
import math

import numpy as np
import pandas as pd

from d_level.progress import d_model, join, level_fit, official, targets
from d_level.levels import LEVELS, level_above

LIST_SIZE = 25                  # Step up's list size
TOP = 50                        # Below expected and Next up count
READY_AT = official.READY_AT
TIER = targets.TIER
GAIN = "Gain at Expected"       # the D level a result raised to its Expected % adds (Below expected)
LIST_FORMATS = {GAIN: "+0.000;-0.000;0.000"}


# D Level expected threshold
def _ready_line(level):
    return official.ready_ratio(READY_AT) * level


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

def _no_level_line(yd):
    if yd.floor:
        return "No D level: Everything is an FC!" + (
            "" if (yd.table is not None and len(yd.table) >= level_fit.FLOOR_MIN_PLAYS)
            else f" (it needs {level_fit.FLOOR_MIN_PLAYS}+ plays)")
    return "No D level yet... play a few more songs!"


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


# --------
# Step up
# --------

# Step up messaging headline
def _step_up_lines(up, yd, nxt, level):
    if up is not None and up.ready and up.all_fc:
        return [f"Try {nxt}: every play is a full combo!"]
    if math.isnan(level):
        return [_no_level_line(yd)]
    basis = up.basis if up is not None else float("nan")
    if math.isnan(basis):
        return [f"Not ready for {nxt}: you're at {level:.3f}, need {up.threshold:.3f}"]
    if up.ready:
        return [f"Ready for {nxt}! You're at {basis:.3f} (Level-Margin), over {up.threshold:.3f}"]
    return [f"Not ready for {nxt}: you're at {basis:.3f} (Level-Margin), need {up.threshold:.3f}"]


# Step up's row on Summary and Session (threshold)
def _step_up_progress(up):
    if up is None:
        return {"met": None, "total": None, "left": None, "since_last": None, "unit": None}
    if up.all_fc:
        met, total, unit = up.fcs, level_fit.FLOOR_MIN_PLAYS, "FCs"
    else:
        met = None if math.isnan(up.basis) else up.basis
        total, unit = up.threshold, "D level"
    left = total - met if met is not None and not up.ready and total > met else None
    return {"met": met, "total": total, "left": left, "since_last": up.since, "unit": unit}


def step_up_target(score_file, main, joins, yd, game):
    working = main.level
    nxt = level_above(working)
    level, up = yd.value, yd.step_up
    ready = bool(up is not None and up.ready)
    if math.isnan(level) and ready and up.all_fc:
        level = up.floor                # all-FC record: no D level shown, its floor still places the next level
    here = {c["song_path"]: c for c in targets.charts_for(main, score_file)}
    upper = targets.charts_for(joins[nxt], score_file)
    here_d, next_d, result = f"{working.title()} D", f"{nxt.title()} D", f"{working.title()} result"
    columns = ["Title", "Artist", "Charter", TIER, here_d, next_d, "Expected", result]
    title = f"Step up to {nxt.title()}"
    lines = _step_up_lines(up, yd, nxt.title(), level)
    progress = _step_up_progress(up)
    if math.isnan(level):
        return targets.TargetResult(title, f"{nxt.title()} charts", remaining=pd.DataFrame(
            columns=targets.REMAINING_COLUMNS), lines=lines, sections=[], ready=ready, kind=targets.STEP_UP,
            **progress)
    rows = []
    for c in upper:
        e = _expected(c, level)
        if c["current"] is not None or e is None:
            continue
        mine = here.get(c["song_path"])
        if mine is None:
            continue
        rows.append({"Title": c["title"], "Artist": c["artist"], "Charter": c["charter"], TIER: c["group"],
                     here_d: mine["D"], next_d: c["D"], "Expected": d_model.expected_text(e),
                     result: targets.now_text(mine["current"], game)})
    line = _ready_line(level)
    rows = sorted(rows, key=lambda r: abs(math.log(r[next_d] / line)))[:LIST_SIZE]   # nearest the 95% line
    rows = sorted(rows, key=lambda r: r[next_d])                                     # shown easiest first
    sections = [(f"{len(rows)} {nxt.title()} charts to play next", _frame(rows, columns), None)]
    return targets.TargetResult(title, f"{nxt.title()} charts", remaining=pd.DataFrame(
        columns=targets.REMAINING_COLUMNS), lines=lines, sections=sections, ready=ready, kind=targets.STEP_UP,
        **progress)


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
    columns = ["Title", "Artist", "Charter", TIER, "D", "Expected", "Now", GAIN]
    title = "Below expected"
    if math.isnan(level):
        return targets.TargetResult(title, "", None, None, pd.DataFrame(), lines=[_no_level_line(yd)],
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
                         GAIN: float(gains[c["song_path"]]) if c["song_path"] in gains.index else None,
                         "_rank": gap * weight})
    rows.sort(key=lambda r: -r["_rank"])
    table = _frame(rows[:TOP], columns)
    return targets.TargetResult(
        title, f"played charts above {d_model.FADE[0]}x D level", len(played), len(played) - len(rows),
        pd.DataFrame(), left=len(rows), in_summary=False, kind=targets.PLAYLIST,
        lines=[f"{len(rows):,} of {len(played):,} results near your level are below Expected"],
        sections=[(f"{len(table)} played charts below your Expected %", table, None)])


# ---------
# Next up
# ---------

# unplayed charts nearest D level (expected ~97-98%)
def next_up(charts, yd, game):
    level = yd.value
    columns = ["Title", "Artist", "Charter", TIER, "D", "Expected"]
    title = "Next up"
    if math.isnan(level):
        return targets.TargetResult(title, "", None, None, pd.DataFrame(), sections=[], left=0,
                                    lines=[_no_level_line(yd)], in_summary=False, kind=targets.PLAYLIST)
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
    lines = [f"Unplayed charts: {len(unplayed):,}, {harder:,} of them harder than your D level ({level:.3f})"]
    return targets.TargetResult(title, "unplayed charts", None, None, pd.DataFrame(), left=len(unplayed),
                                lines=lines, sections=[(f"{len(rows)} unplayed charts nearest your D level",
                                                        _frame(rows, columns), None)], in_summary=False,
                                kind=targets.PLAYLIST)


# D Level tab data for the report in tab order
def all_goals(score_file, main, joins, charts, yd, game):
    if main.level == LEVELS[-1]:
        return [next_up(charts, yd, game), below_expected(charts, main, yd, game)]
    return [step_up_target(score_file, main, joins, yd, game),
            below_expected(charts, main, yd, game)]


@dataclasses.dataclass
class AllTargets:
    """every target for the report (all_targets)"""
    results: list
    newly: dict


# every target/playlist for the report at working level (drives the tabs/data needed)
def all_targets(score_file, main, snaps, game, joins=None, yd=None):
    expert = main.level == LEVELS[-1]
    target_list = list(game.targets) if expert else []
    charts = targets.charts_for(main, score_file)
    previous_file = snaps[-2].load() if len(snaps) >= 2 else None
    previous = targets.charts_for(main, previous_file) if previous_file is not None else None

    results, newly = [], {}
    for t in target_list:
        result = targets.evaluate(t, charts, game)
        if previous is not None:
            before = targets.evaluate(t, previous, game)
            result.since_last = result.met - before.met
            for path, what in targets.goal_moves(t, previous, charts).items():
                newly.setdefault(path, []).append(what)
        results.append(result)
    if joins is not None and yd is not None:
        results += all_goals(score_file, main, joins, charts, yd, game)
    return AllTargets(results, newly)