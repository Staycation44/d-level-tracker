"""
D MODEL: the statistics to develop D Level (a typical performance metric for players)

D level is the predicted D score of a song you will score 98% or better on about half the time
D level is the value that makes your best results most likely, using a logistic scatter to cap outliers

The shape of the model's curve is fixed, only D level is fitted to the player

THE MODEL (per song):
    log2(miss %) = log2(100 - AT) + slope x ln(D / D level) + scatter

    slope = 1 / ln(1 / (1 - MISS_CUT))

miss %      = note miss % on a song
AT          = D Level % expected (98%)
D           = D score of the song (using fretwork's Guitar formula)
D Level     = player's D level
scatter     = logistic, 1 standard deviation doubling of misses wide

MISS_CUT is set to 0.25 so misses double each time a song is 1/3 harder and halve each time it's 1/4 easier


FADE
Songs far below your level lose their contribution to D Level
scaling from 100% at 70%+ of your D level down to 0x weight at 50% of your D Level
AT D LEVEL 20:
- A song @ 14 or more D counts 100%
- A song @ 12 D counts 54%
- A song @ 10 or less D counts 0%

SPEED
A play above 100% speed counts as a harder chart:

    D = (N + V) x COV x STAM:
        N and V are per-second rates, scale with speed
        COV doesn't change
        STAM = duration ** 0.20, need to be downscaled to account for the new speed

So  D is scaled as D x (speed / 100) ** SPEED_EXP (effective_d), & speeds above SPEED_CAP count as SPEED_CAP

Plays below 100% speed aren't used for the fit

EXPECTED
The result D level predicts on a chart
    pct / fc        the middle of the prediction used for calculations
    low / high      the likely range shown in the report

    
STABILITY FIXES
FCs:            an FC / 100% can't suggest a D level above FC_MAX_RATIO x the chart's D

MIN_COUNTED:    the fit never rises past the level at which MIN_COUNTED weighted plays,
                if the plays still push upward, the value is a lower bound (≥ D level)

TAIL:           a bound D level moves from that cap toward the all-FC floor (the hardest song's D),
                so FCing the last charts raises it smoothly and finishing the library lands on the bounded floor
    
GAME DIFFERENCES
Clone Hero keeps only whole percents (rounded down), so each result is read as a range based on NoteCount
YARG keeps the exact share of notes missed, so its plays are more precise
"""

import dataclasses
import math

import numpy as np
import pandas as pd

AT = 98                                             # D level % notes hit
MISS_CUT = 0.25                                     # misses double for D 1/3 harder than level, halve for 1/4 easier
SPREAD = 1.0                                        # how far results scatter around the curve, set @ 1 standard deviation
SLOPE = 1 / math.log(1 / (1 - MISS_CUT))            # doublings of misses per unit of ln D
SCALE = SPREAD * math.sqrt(3) / math.pi             # the logistic scale
ANCHOR = math.log2(100 - AT)                        # log2 misses % at D level
NOTES_DEFAULT = 1000                                # the default note count for a chart with a broken note count
_LO, _HI = math.log(0.5), math.log(500.0)           # D level search range (ln D)
FADE = (0.5, 0.7)                                   # linear scale of contribution from 0% @ 0.5x D Level to 100% at 0.7x D Level
SPEED_EXP = 0.8                                     # D x speed ** 0.8 (1 - STAM 0.20)
SPEED_CAP = 1000                                    # speed limit for effective D
FC_MAX_RATIO = 2.5                                  # an FC / 100% can't suggest a D level above 2.5x the chart's D
FC_FLOOR = ANCHOR - SLOPE * math.log(FC_MAX_RATIO)  # log2 miss % expected at that level
MIN_COUNTED = 40                                    # D level never rests on fewer weighted plays than this
TAIL_MAX = 1.25                                     # a bound D level's tail cap multiplier
TAIL_MIN_PCT = 95                                   # only results at this % or better set the tail's target
EXPECTED_BAND = 0.5                                 # Expected's likely range holds this share of results (middle half)
_TOL = 1e-9                                         # bisection stop point / performance control

# expected band width
BAND_WIDTH = SCALE * math.log((1 + EXPECTED_BAND) / (1 - EXPECTED_BAND))

# --------------
# D Level model
# --------------

# a play's D: the chart's D, raised for a play above 100% speed (up to SPEED_CAP)
def effective_d(d, speed=None):
    if speed is None or pd.isna(speed) or float(speed) <= 100:
        return float(d)
    return float(d) * (min(float(speed), SPEED_CAP) / 100) ** SPEED_EXP


def _one_note(notes):
    notes = np.asarray(notes, dtype=float)
    notes = np.where(np.isfinite(notes) & (notes > 0), notes, NOTES_DEFAULT)
    return np.log2(100.0 / notes)

# each stored result as the range of log2(misses %) it allows (an FC's top capped at FC_FLOOR)
def bounds(pct, fc, notes, exact=None):
    pct = np.asarray(pct, dtype=float)
    fc = np.asarray(fc, dtype=bool)
    one = _one_note(notes)
    ex = np.full(len(pct), np.nan) if exact is None else np.asarray(exact, dtype=float)
    missed = 100.0 - ex
    has_exact = np.isfinite(ex)
    perfect = fc | (pct >= 100) | (has_exact & (missed <= 1e-9))
    point = has_exact & ~perfect
    with np.errstate(divide='ignore', invalid='ignore'):
        below = np.log2(np.maximum(99 - pct, 0))
        top = np.log2(np.maximum(100 - pct, 1))
        at = np.maximum(np.log2(np.where(point, missed, 1.0)), FC_FLOOR)   # an exact result reads no better than an FC
    low = np.where(perfect, -np.inf, np.where(pct >= 99, np.where(one < 0, one, -np.inf), below))
    high = np.where(perfect, np.maximum(np.minimum(one, 0), FC_FLOOR), top)
    return np.where(point, at, low), np.where(point, at, high)


def _cdf(x):
    with np.errstate(over='ignore'):
        return 1 / (1 + np.exp(-x))

# Fade weighting
def weights(ln_d, x):
    lo, hi = x + math.log(FADE[0]), x + math.log(FADE[1])
    return np.clip((ln_d - lo) / (hi - lo), 0.0, 1.0)

# the slope of its log-likelihood in ln(D level), not yet fade weighted
def _scores(ln_d, low, high, x):
    mu = ANCHOR + SLOPE * (ln_d - x)
    a, c = (low - mu) / SCALE, (high - mu) / SCALE
    fa, fc = _cdf(a), _cdf(c)
    with np.errstate(invalid='ignore', divide='ignore'):
        p = np.clip(fc - fa, 1e-300, None)
        ranged = (fc * (1 - fc) - fa * (1 - fa)) / p
    point = np.isfinite(low) & (low == high)
    return (SLOPE / SCALE) * np.where(point, 1 - 2 * fa, ranged)


# NaN when nothing counts, or when the level lies outside the search range
def _bisect(ln_d, low, high, w, lo_x=_LO, hi_x=_HI):
    if not (w > 0).any() or (w * _scores(ln_d, low, high, hi_x)).sum() > 0 \
            or (w * _scores(ln_d, low, high, lo_x)).sum() < 0:
        return float('nan')
    lo, hi = lo_x, hi_x
    while hi - lo > _TOL:
        mid = (lo + hi) / 2
        if (w * _scores(ln_d, low, high, mid)).sum() > 0:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2

# the highest ln(D level) at which MIN_COUNTED weighted plays
def _cap(ln_d):
    need = min(MIN_COUNTED, 0.5 * len(ln_d))
    lo, hi = _LO, _HI
    while hi - lo > _TOL:
        mid = (lo + hi) / 2
        if weights(ln_d, mid).sum() >= need:
            lo = mid
        else:
            hi = mid
    return lo


def _bisect_capped(ln_d, low, high, w, cap):
    if not (w > 0).any():
        return float('nan')
    if (w * _scores(ln_d, low, high, cap)).sum() > 0:
        return cap
    return _bisect(ln_d, low, high, w, _LO, cap)

# the level the plays give when faded around x
def _refit(ln_d, low, high, x, cap):
    t = _bisect_capped(ln_d, low, high, weights(ln_d, x), cap)
    return _LO if math.isnan(t) else t

# log scale D level fit + weights used -> (x, weights, pinned)
# x is where the fit faded around x gives back x, bisected between _LO and the MIN_COUNTED cap
# pinned: the plays still push the level up at the cap, so x is a lower bound
def _solve_checked(ln_d, low, high):
    if not len(ln_d):
        return float('nan'), np.zeros(0), False
    cap = _cap(ln_d)
    if _refit(ln_d, low, high, cap, cap) >= cap - 1e-12:
        return cap, weights(ln_d, cap), True
    lo, hi = _LO, cap
    while hi - lo > _TOL:
        mid = (lo + hi) / 2
        if _refit(ln_d, low, high, mid, cap) > mid:
            lo = mid
        else:
            hi = mid
    x = (lo + hi) / 2
    return x, weights(ln_d, x), False

# the tail's target (ln D): the hardest play at TAIL_MIN_PCT% or better, at most TAIL_MAX x the cap
def _tail_top(ln_d, high, cap):
    good = high <= math.log2(100 - TAIL_MIN_PCT) + 1e-12
    top = ln_d[good].max() if good.any() else cap
    return min(top, cap + math.log(TAIL_MAX))

# a bound fit's D level (ln): from the cap toward the hardest play's D by share of all FC record
def _tail(ln_d, low, high, cap, fc_low, fc_high):
    w = weights(ln_d, cap)
    push = (w * _scores(ln_d, low, high, cap)).sum()
    full = (w * _scores(ln_d, fc_low, fc_high, cap)).sum()
    share = min(max(push / full, 0.0), 1.0) if full > 0 else 0.0
    return cap + max(_tail_top(ln_d, high, cap) - cap, 0.0) * share

# an all-FC record's bounds for these plays
def _fc_bounds(table):
    notes = table['notes'] if 'notes' in table else pd.Series(np.nan, index=table.index)
    return bounds(np.full(len(table), 100), np.ones(len(table), dtype=bool), notes)


def _arrays(table):
    notes = table['notes'] if 'notes' in table else pd.Series(np.nan, index=table.index)
    exact = table.get('exact')
    low, high = bounds(table['pct'], table['fc'], notes, exact)
    return np.log(table['D'].to_numpy(dtype=float)), low, high

# the fit's curvature at x (1 / se^2)
def _curvature(ln_d, low, high, x, w):
    h = 1e-4
    return ((w * _scores(ln_d, low, high, x - h)).sum()
            - (w * _scores(ln_d, low, high, x + h)).sum()) / (2 * h)

# D level from a plays table
# floor: an all-FC record, its D level is the hardest FC's D
# bound: D level is a lower bound
def fit(table):
    out = {'value': float('nan'), 'floor': False, 'bound': False, 'se': float('nan'),
           'n': 0 if table is None else len(table)}
    if table is None or table.empty:
        return out
    ln_d, low, high = _arrays(table)
    perfect = np.isneginf(low)
    if perfect.all():   # all-FC: the hardest FC's own D
        out.update(value=float(math.exp(ln_d[perfect].max())), floor=True)
        return out
    x, w, out['bound'] = _solve_checked(ln_d, low, high)
    if not math.isnan(x):
        info = _curvature(ln_d, low, high, x, w)
        if out['bound']:
            x = _tail(ln_d, low, high, x, *_fc_bounds(table))
        out.update(value=math.exp(x), se=1 / math.sqrt(info) if info > 0 else float('nan'))
    return out

def value(table):
    return fit(table)['value']

# pct / fc: middle of the prediction, used by calculations
# low / high (with low_fc / high_fc): the likely range
@dataclasses.dataclass(frozen=True)
class Expected:
    pct: int
    fc: bool = False
    low: int = None
    high: int = None
    low_fc: bool = False
    high_fc: bool = False

# log2(miss %) on a chart -> (% hit, FC)
def _result_at(y, one):
    if y <= one:
        return 100, True
    return max(int(math.floor(100 - 2 ** y)), 0), False

# the expected result on a chart in %, with likely range
def expected(d, level, notes=None):
    if level is None or d is None or pd.isna(level) or pd.isna(d) or level <= 0 or d <= 0:
        return None
    y = ANCHOR + SLOPE * math.log(float(d) / float(level))
    one = float(_one_note([notes if notes is not None else np.nan])[0])
    pct, fc = _result_at(y, one)
    low, low_fc = _result_at(y + BAND_WIDTH, one)          # more misses: the worse end
    high, high_fc = _result_at(y - BAND_WIDTH, one)        # fewer misses: the better end
    return Expected(pct, fc, low, high, low_fc, high_fc)


# --------------------------
# Text outputs (for report)
# --------------------------

# next better result: the next whole %, None for an FC or 100%
def next_step(pct, fc):
    if fc or int(pct) >= 100:
        return None
    return int(pct) + 1


def next_step_text(pct, fc):
    step = next_step(pct, fc)
    return None if step is None else f"{step}%"


def result_text(pct, fc):
    return 'FC' if fc else f"{int(pct)}%"


def _end_text(pct, fc, floor):
    if fc:
        return 'FC'
    if floor is not None and pct < floor:
        return f"<{floor}%"
    return f"{pct}%"

# Expected likely range ("96-98%", "99%-FC"), one value if tight prediction
def expected_text(e, floor=None):
    if e is None:
        return None
    if e.low is None or e.high is None:                 # no range worked out: the middle alone
        return _end_text(e.pct, e.fc, floor)
    low, high = _end_text(e.low, e.low_fc, floor), _end_text(e.high, e.high_fc, floor)
    if low == high:
        return low
    if low.endswith('%') and high.endswith('%') and not low.startswith('<'):
        return f"{e.low}-{high}"                        # 96-98%
    return f"{low}-{high}"

# the D level change if each result were `better` (% or FC)
def _gains(table, better, better_fc, valid):
    ln_d, low, high = _arrays(table)
    if np.isneginf(low).all():
        return pd.Series(np.nan, index=table.index)
    x, w, pinned = _solve_checked(ln_d, low, high)
    if math.isnan(x):
        return pd.Series(np.nan, index=table.index)
    if pinned:      # a bound D level
        low2, high2 = bounds(better, better_fc, table['notes'])
        fc_low, fc_high = _fc_bounds(table)
        wc = weights(ln_d, x)
        mine = wc * _scores(ln_d, low, high, x)
        moved = wc * _scores(ln_d, low2, high2, x) - mine
        full = (wc * _scores(ln_d, fc_low, fc_high, x)).sum()
        span = max(_tail_top(ln_d, high, x) - x, 0.0)
        if full <= 0 or span == 0:
            return pd.Series(np.where(valid, 0.0, np.nan), index=table.index)
        share = np.clip(mine.sum() / full, 0.0, 1.0)
        share2 = np.clip((mine.sum() + moved) / full, 0.0, 1.0)
        gain = math.exp(x + span * share) * np.expm1(span * (share2 - share))
        return pd.Series(np.where(valid, gain, np.nan), index=table.index)
    curvature = _curvature(ln_d, low, high, x, w)
    now = w * _scores(ln_d, low, high, x)
    low2, high2 = bounds(better, better_fc, table['notes'])  # the better whole percent, read as a range
    after = w * _scores(ln_d, low2, high2, x)
    gain = math.exp(x) * np.expm1((after - now) / curvature) if curvature > 0 else np.full(len(now), np.nan)
    return pd.Series(np.where(valid, gain, np.nan), index=table.index)

# contributions() for a bound D level
def _bound_contributions(table, ln_d, low, high, x, w, mine):
    n, h = len(ln_d), 1e-4
    slope = (weights(ln_d, x + h).sum() - weights(ln_d, x - h).sum()) / (2 * h)     # < 0
    less_need = 0.5 if 0.5 * n < MIN_COUNTED else 0.0                               # need = min(MIN_COUNTED, n / 2)
    cap_wo = x + (w - less_need) / slope if slope < 0 else np.full(n, x)

    fc_low, fc_high = _fc_bounds(table)
    full_each = w * _scores(ln_d, fc_low, fc_high, x)
    full = full_each.sum()
    share = min(max(mine.sum() / full, 0.0), 1.0) if full > 0 else 0.0
    with np.errstate(divide='ignore', invalid='ignore'):
        rest = np.where(full - full_each > 0, (mine.sum() - mine) / (full - full_each), 0.0)
    share_wo = np.clip(rest, 0.0, 1.0)

    good = high <= math.log2(100 - TAIL_MIN_PCT) + 1e-12
    tops = np.sort(ln_d[good])[::-1]
    first = tops[0] if len(tops) else -np.inf
    second = tops[1] if len(tops) > 1 else -np.inf
    top_wo = np.where(good & (ln_d >= first), second, first)
    top_wo = np.minimum(np.where(np.isfinite(top_wo), top_wo, cap_wo), cap_wo + math.log(TAIL_MAX))

    now = x + max(_tail_top(ln_d, high, x) - x, 0.0) * share
    without = cap_wo + np.maximum(top_wo - cap_wo, 0.0) * share_wo
    return np.where(w > 0, math.exp(now) - np.exp(without), 0.0)

# each play's current contribution to D level
# 0 for a faded play
def contributions(table):
    if table.empty:
        return pd.Series(dtype=float)
    ln_d, low, high = _arrays(table)
    if np.isneginf(low).all():
        out = np.zeros(len(table))
        top = int(ln_d.argmax())
        rest = np.delete(ln_d, top)
        out[top] = math.exp(ln_d[top]) - (math.exp(rest.max()) if len(rest) else 0.0)
        return pd.Series(out, index=table.index)
    x, w, pinned = _solve_checked(ln_d, low, high)
    if math.isnan(x):
        return pd.Series(np.nan, index=table.index)
    mine = w * _scores(ln_d, low, high, x)
    if pinned:      # a bound D level only
        return pd.Series(_bound_contributions(table, ln_d, low, high, x, w, mine), index=table.index)
    curvature = _curvature(ln_d, low, high, x, w)
    if curvature <= 0:
        return pd.Series(np.nan, index=table.index)
    return pd.Series(-math.exp(x) * np.expm1(-mine / curvature), index=table.index)

# D level impact of raising each result to its Expected %
def gains_to_expected(table):
    if table.empty:
        return pd.Series(dtype=float)
    level = value(table)
    notes = table['notes'] if 'notes' in table else pd.Series(np.nan, index=table.index)
    exp = [expected(d, level, None if pd.isna(n) else n) for d, n in zip(table['D'], notes)]
    target = np.array([np.nan if e is None else e.pct for e in exp], dtype=float)
    target_fc = np.array([e is not None and e.fc for e in exp])
    pct, fc = table['pct'].to_numpy(dtype=float), table['fc'].to_numpy(dtype=bool)
    valid = np.isfinite(target) & ~fc & ((target > pct) | (target_fc & (pct < 100)))
    return _gains(table, np.where(valid, target, pct), target_fc & valid, valid)