"""
PLAYLISTS: which list tabs the report gets, after the star targets (targets.py), at every level

    Climb               each song near your D Level, at any level (climb.py)
    Below Expected      results furthest below Expected (below_expected.py)
    dd Gains            played & unplayed songs that would add dd (dd_gains.py)

    RATING (settings.py) picks:
        "both" all of them
        "d_level" no dd Gains
        "dd" no Below Expected, Climb without D level numbers

    D level is still fitted with RATING = "dd" every list's Expected % comes from it
"""

from d_level.levels import LEVELS
from d_level.progress import below_expected, climb, dd_gains


# the list tabs in order, based on RATING choice
def all_lists(by_level, yd, game, rating="both", points=None, min_gain=1.0):
    show_d = rating != "dd"
    out = [climb.climb(by_level, yd, game, show_d)]
    if show_d:
        charts = [c for lvl in LEVELS for c in by_level.get(lvl, ())]
        out.append(below_expected.below_expected(charts, yd, game))
    if points is not None:
        out.append(dd_gains.gains(by_level, yd, game, dd_gains.MaxGain(yd.value, points), min_gain))
    return out