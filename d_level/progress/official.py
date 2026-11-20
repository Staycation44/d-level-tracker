"""
OFFICIAL: what the official charts say about difficulty using CalcTier and Step up's thresholds

CalcTier is fretwork's tier of a D, about one tier per 20% more D

Step up tab
A player is told they are ready for the next level when D level hits the assigned threshold
The threshold is set at the median D of the current level's official lead guitar charts:
    Easy to Medium      3.43 D      (was 3.33)
    Medium to Hard      5.43 D      (was 5.06)
    Hard to Expert      8.16 D      (was 6.85)
"""

import math

from d_level.library.fretwork.formulas import fret_formula
from d_level.progress import d_model

# Step up's list targets, and counts, next-level charts whose Expected % is 95+
READY_AT = 95

# median D of each level's official lead guitar charts
OFFICIAL_MEDIAN = {"easy": 3.43, "medium": 5.43, "hard": 8.16}


# D level / chart D ratio where Expected is ready_at% (Step up's list is built around this line)
def ready_ratio(ready_at):
    return math.exp((math.log2(100 - ready_at) - d_model.ANCHOR) / d_model.SLOPE)


# D level that signals the next level up, from each level
STEP_UP = dict(OFFICIAL_MEDIAN)


# ---------
# CalcTier
# ---------

# calc tier applied to D score
def chart_tier(d):
    try:
        d = float(d)
    except (TypeError, ValueError):
        return None
    if math.isnan(d) or d <= 0:
        return None
    return fret_formula.calc_tier(d)

# specific tier position within calctier steps
def tier_position(d):
    try:
        d = float(d)
    except (TypeError, ValueError):
        return None
    if math.isnan(d) or d <= 0:
        return None
    if d < fret_formula.BASE_D:
        return d / fret_formula.BASE_D
    return math.log(d / fret_formula.BASE_D) / fret_formula.LN_INC + 1


# song expert calctier
def song_or_chart_tier(song_tier, d):
    try:
        tier = float(song_tier)
    except (TypeError, ValueError):
        tier = math.nan
    return int(tier) if not math.isnan(tier) else chart_tier(d)
