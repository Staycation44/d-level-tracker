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
def _step_up_lines(up, yd, nxt, level, show_d=True):
    if up.ready and up.all_fc:
        return [f"Try {nxt}: every play is a full combo!"]
    if math.isnan(level):
        return [level_fit.no_level_line(yd)]
    ready = f"Ready for {nxt}" if up.ready else f"Not ready for {nxt} yet"
    if not show_d:
        return [f"{ready}: your results cover {up.covers:,} {nxt} charts at {READY_AT}%+" if up.covers
                else ready + ("!" if up.ready else "")]
    measured, margin = (level, "") if math.isnan(up.basis) else (up.basis, " (your D Level minus MoE)")
    head = f"{ready}!" if up.ready else f"{ready}: {min(math.floor(100 * measured / up.threshold), 99)}% of the way"
    return [head, f"{measured:.3f}{margin} vs {up.threshold:.3f}, the easiest 10% of official {nxt} charts"]


# Step up's row in Session's Target progress (threshold)
def _step_up_progress(up):
    if up.all_fc:
        met, total, unit = up.fcs, level_fit.FLOOR_MIN_PLAYS, "FCs"
    else:
        met, total, unit = None if math.isnan(up.basis) else up.basis, up.threshold, D_LEVEL
    left = total - met if met is not None and not up.ready and total > met else None
    return {"met": met, "total": total, "left": left, "since_last": up.since, "unit": unit}


def step_up_target(score_file, main, joins, yd, game, show_d=True):
    working = main.level
    nxt = level_above(working)
    level, up = yd.value, yd.step_up
    if math.isnan(level) and up.ready and up.all_fc:
        level = up.floor                # all-FC record: no D level shown, its floor still places the next level
    here = {c["song_path"]: c for c in targets.charts_for(main, score_file)}
    upper = targets.charts_for(joins[nxt], score_file)
    here_d, next_d, result = f"{working.title()} D", f"{nxt.title()} D", f"{working.title()} result"
    columns = ["Title", "Artist", "Charter", TIER, here_d, next_d, "Expected", result]
    title = f"Step up to {nxt.title()}"
    lines = _step_up_lines(up, yd, nxt.title(), level, show_d)
    out = targets.TargetResult(title, lines=lines, sections=[], ready=up.ready, kind=targets.STEP_UP, in_summary=show_d,
                               **_step_up_progress(up))
    if math.isnan(level):
        return out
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
    out.sections = [(f"{len(rows)} {nxt.title()} charts to play next", pd.DataFrame(rows, columns=columns), None)]
    return out