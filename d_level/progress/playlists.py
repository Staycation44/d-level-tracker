"""
PLAYLISTS: which list tabs the report gets, after the star targets (targets.py), at every level

    Climb               each song near your D Level, at any level (climb.py)
    Below expected      results furthest below Expected (below_expected.py)
    dd gains            played charts that would add dd (pp_lists.py)
    dd stretch          hard unplayed songs that would add dd (pp_lists.py)

    RATING (settings.py) picks:
        "both" all of them
        "d_level" no dd gains, dd stretch or +dd on Climb
        "dd" no Below expected, Climb without D level numbers

    D level is still fitted with RATING = "dd" every list's Expected % comes from it
"""

from d_level.levels import LEVELS
from d_level.progress import below_expected, climb, pp_lists


# the list tabs in order, based on RATING choice
def all_lists(by_level, yd, game, rating="both", points=None, min_gain=1.0):
    show_d = rating != "dd"
    charts = [c for lvl in LEVELS for c in by_level.get(lvl, ())]
    gain = None if points is None else pp_lists.MaxGain(yd.value, points)
    climbing = climb.climb(by_level, yd, game, show_d)
    out = [climbing if gain is None else pp_lists.with_gain(climbing, gain)]
    if show_d:
        out.append(below_expected.below_expected(charts, yd, game))
    if gain is not None:
        out += [pp_lists.gains(charts, yd, game, gain, min_gain), pp_lists.stretch(by_level, yd, gain, min_gain)]
    return out