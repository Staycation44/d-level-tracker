"""
OFFICIAL: what the official charts say about difficulty using CalcTier and Step up's thresholds

CalcTier: fretwork's tier of a D, about one tier per 20% more D

Step up: A player is told they are ready for the next level when D level expects a result of:
95% or better on a third of the next level's official lead guitar charts

The 33rd-percentile Ds, from fretwork's D for the official songs (FullBandv4 cache, 3,446 official songs with a lead
guitar part), and ready_ratio(95) = 1.4627:

    Medium  4.867   / 1.4627 = 3.33     (Easy to Medium)
    Hard    7.397   / 1.4627 = 5.06     (Medium to Hard)
    Expert  10.014  / 1.4627 = 6.85     (Hard to Expert)
"""

import math

from d_level.library.fretwork.formulas import fret_formula
from d_level.progress import d_model

READY_AT = 95                                               # Step up counts next-level charts whose Expected % is 95+

# the D a third of the way up each level's official lead guitar charts (the 33rd percentile)
OFFICIAL_P33 = {"easy": 4.867, "medium": 7.397, "hard": 10.014}


def ready_ratio(ready_at):
    return math.exp((math.log2(100 - ready_at) - d_model.ANCHOR) / d_model.SLOPE)


# D level that signals the next level up, from each level
STEP_UP = {level: round(d / ready_ratio(READY_AT), 2) for level, d in OFFICIAL_P33.items()}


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
