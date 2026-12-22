"""
OFFICIAL: what the official charts say about difficulty: CalcTier and Climb's fade lines

CalcTier is fretwork's uncapped tiering for D scores, about one tier per 20% more D

Climb's fade lines: thresholds where a level's share of the Climb list fades out
each line is the D of the easiest 10% of the next level's official lead guitar charts:
    Easy        3.92 D  (fades out by 4.90)
    Medium      6.01 D  (fades out by 7.51)
    Hard        8.17 D  (fades out by 9.40) - hard less different than expert
"""

import math

from d_level.library.fretwork.formulas import fret_formula

FADE_LINES = {"easy": 3.92, "medium": 6.01, "hard": 8.17}
FADE_WIDTH = {"easy": 1.25, "medium": 1.25, "hard": 1.15}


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