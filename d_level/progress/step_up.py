"""
STEP UP: the pre-Expert playlist - charts at the next level you're expected to hit ~95%, and how close you are

    lines       Ready / Not ready for the next level (how far along, or what covers it in dd mode)
    progress    Step up's row in Session's Target progress: D Level (or FCs, for an all-FC record) against the threshold
    list        the next level's charts nearest the 95% line, only songs charted at your current level

Disappears at Expert, where Next up takes its place (playlists.py)
An all-FC record (no D Level shown) is read from its floor, the hardest FC's D
"""

import math

import pandas as pd

from d_level.columns import D_LEVEL
from d_level.progress import d_model, level_fit, official, targets
from d_level.levels import level_above

# Step up's list size
LIST_SIZE = 25
READY_AT = official.READY_AT
TIER = targets.TIER

# D Level expected threshold
def _ready_line(level):
    return official.ready_ratio(READY_AT) * level


# Step up messaging
def _step_up_lines(up, yd, nxt, level, show_d=True, here=""):
    if up is not None and up.ready and up.all_fc:
        return [f"Try {nxt}: every play is a full combo!"]
    if math.isnan(level):
        return [level_fit.no_level_line(yd)]
    if not show_d:
        ready = f"Ready for {nxt}" if up is not None and up.ready else f"Not ready for {nxt} yet"
        if up is not None and up.covers:
            return [f"{ready}: your results cover {up.covers:,} {nxt} charts at {READY_AT}%+"]
        return [ready + ("!" if up is not None and up.ready else "")]
    basis = up.basis if up is not None else float("nan")
    measured = level if math.isnan(basis) else basis
    bar = f"the typical official {here} chart" if here else "the step up line"
    if up.ready:
        head = f"Ready for {nxt}!"
    else:
        head = f"Not ready for {nxt} yet: {min(math.floor(100 * measured / up.threshold), 99)}% of the way"
    margin = "" if math.isnan(basis) else " (your D Level minus MoE)"
    return [head, f"{measured:.3f}{margin} vs {up.threshold:.3f}, {bar}"]


# Step up's row in Session's Target progress (threshold)
def _step_up_progress(up):
    if up is None:
        return {"met": None, "total": None, "left": None, "since_last": None, "unit": None}
    if up.all_fc:
        met, total, unit = up.fcs, level_fit.FLOOR_MIN_PLAYS, "FCs"
    else:
        met = None if math.isnan(up.basis) else up.basis
        total, unit = up.threshold, D_LEVEL
    left = total - met if met is not None and not up.ready and total > met else None
    return {"met": met, "total": total, "left": left, "since_last": up.since, "unit": unit}


def step_up_target(score_file, main, joins, yd, game, show_d=True):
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
    lines = _step_up_lines(up, yd, nxt.title(), level, show_d, working.title())
    progress = _step_up_progress(up)
    if not show_d:
        progress = {**progress, "in_summary": False}
    if math.isnan(level):
        return targets.TargetResult(title, f"{nxt.title()} charts", remaining=pd.DataFrame(
            columns=targets.REMAINING_COLUMNS), lines=lines, sections=[], ready=ready, kind=targets.STEP_UP,
            **progress)
    rows = []
    for c in upper:
        e = d_model.expected(c["D"], level, c.get("notes"))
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
    sections = [(f"{len(rows)} {nxt.title()} charts to play next", pd.DataFrame(rows, columns=columns), None)]
    return targets.TargetResult(title, f"{nxt.title()} charts", remaining=pd.DataFrame(
        columns=targets.REMAINING_COLUMNS), lines=lines, sections=sections, ready=ready, kind=targets.STEP_UP,
        **progress)