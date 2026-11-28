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

So  D is scalled as D x (speed / 100) ** SPEED_EXP (effective_d)

Plays below 100% speed aren't used for the fit

GAME DIFFERENCES
Clone Hero keeps only whole percents (rounded down), so each result is read as a range based on NoteCount
YARG keeps the exact share of notes missed, so its plays are more precise
"""

import dataclasses
import math

import numpy as np
import pandas as pd

AT = 98                                       # D level % notes hit
MISS_CUT = 0.25                               # misses double for D 1/3 harder than level, halve for 1/4 easier
SPREAD = 1.0                                  # how far results scatter around the curve, set @ 1 standard deviation
SLOPE = 1 / math.log(1 / (1 - MISS_CUT))      # doublings of misses per unit of ln D
SCALE = SPREAD * math.sqrt(3) / math.pi       # the logistic scale, from stdev
ANCHOR = math.log2(100 - AT)                  # log2 misses % at D level
NOTES_DEFAULT = 1000
_LO, _HI = math.log(0.5), math.log(500.0)     # D level search range (ln D)
FADE = (0.5, 0.7)                             # linear scale of contribution from 0% @ 0.5x D Level to 100% at 0.7x D Level
ROUNDS = 60                                   # the most times the fit is re-weighted by the fade before giving up
DAMP_AFTER = 20                               # from this round on each step goes halfway, which settles a fit that was flipping
SPEED_EXP = 0.8                               # D x speed ** 0.8 (1 - STAM 0.20)


# --------------
# D Level model
# --------------

# a play's D: the chart's D, raised for a play above 100% speed
def effective_d(d, speed=None):
    if speed is None or pd.isna(speed) or float(speed) <= 100:
        return float(d)
    return float(d) * (float(speed) / 100) ** SPEED_EXP


def _one_note(notes):
    notes = np.asarray(notes, dtype=float)
    notes = np.where(np.isfinite(notes) & (notes > 0), notes, NOTES_DEFAULT)
    return np.log2(100.0 / notes)

# each stored result as the range of log2(misses %) it allows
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
        at = np.log2(np.where(point, missed, 1.0))
    low = np.where(perfect, -np.inf, np.where(pct >= 99, np.where(one < 0, one, -np.inf), below))
    high = np.where(perfect, np.minimum(one, 0), top)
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
def _bisect(ln_d, low, high, w):
    if not (w > 0).any() or (w * _scores(ln_d, low, high, _HI)).sum() > 0 \
            or (w * _scores(ln_d, low, high, _LO)).sum() < 0:
        return float('nan')
    lo, hi = _LO, _HI
    for _ in range(64):
        mid = (lo + hi) / 2
        if (w * _scores(ln_d, low, high, mid)).sum() > 0:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2

# log scale D level fit + weights used, repeated until settled
def _solve_checked(ln_d, low, high):
    if not len(ln_d):
        return float('nan'), np.zeros(0), True
    w = np.ones(len(ln_d))
    x = _bisect(ln_d, low, high, w)
    for round_ in range(ROUNDS):
        if math.isnan(x):
            break
        w = weights(ln_d, x)
        x2 = _bisect(ln_d, low, high, w)
        if math.isnan(x2) or abs(x2 - x) < 1e-9:
            x = x2 if not math.isnan(x2) else x
            break
        x = x2 if round_ < DAMP_AFTER else (x + x2) / 2
    else:
        return x, weights(ln_d, x), False
    return x, w, True


def _solve(ln_d, low, high):
    x, w, _settled = _solve_checked(ln_d, low, high)
    return x, w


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
def fit(table):
    out = {'value': float('nan'), 'floor': False, 'se': float('nan'), 'n': 0 if table is None else len(table),
           'converged': True}
    if table is None or table.empty:
        return out
    ln_d, low, high = _arrays(table)
    x, w, out['converged'] = _solve_checked(ln_d, low, high)
    if not math.isnan(x):
        info = _curvature(ln_d, low, high, x, w)
        out.update(value=math.exp(x), se=1 / math.sqrt(info) if info > 0 else float('nan'))
        return out
    perfect = np.isneginf(low)
    if perfect.any() and perfect.all(): # all-FC: the hardest FC's own D
        out.update(value=float(math.exp(ln_d[perfect].max())), floor=True)
    return out

def value(table):
    return fit(table)['value']


@dataclasses.dataclass(frozen=True)
class Expected:
    pct: int
    fc: bool = False

# the expected result on a chart in % notes hit
def expected(d, level, notes=None):
    if level is None or d is None or pd.isna(level) or pd.isna(d) or level <= 0 or d <= 0:
        return None
    y = ANCHOR + SLOPE * math.log(float(d) / float(level))
    if y <= float(_one_note([notes if notes is not None else np.nan])[0]):
        return Expected(100, fc=True)
    return Expected(max(int(math.floor(100 - 2 ** y)), 0))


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


def expected_text(e, floor=None):
    if e is None:
        return None
    if e.fc:
        return 'FC'
    if floor is not None and e.pct < floor:
        return f"<{floor}%"
    return f"{e.pct}%"

# the D level change if each result were `better` (a whole %, FC where better_fc)
def _gains(table, better, better_fc, valid):
    ln_d, low, high = _arrays(table)
    x, w = _solve(ln_d, low, high)
    if math.isnan(x):
        return pd.Series(np.nan, index=table.index)
    curvature = _curvature(ln_d, low, high, x, w)
    now = w * _scores(ln_d, low, high, x)
    low2, high2 = bounds(better, better_fc, table['notes'])  # the better whole percent, read as a range
    after = w * _scores(ln_d, low2, high2, x)
    gain = math.exp(x) * np.expm1((after - now) / curvature) if curvature > 0 else np.full(len(now), np.nan)
    return pd.Series(np.where(valid, gain, np.nan), index=table.index)


# D level impact on improvement (whole %)
def adds_if_improved(table):
    if table.empty:
        return pd.Series(dtype=float)
    steps = [next_step(p, f) for p, f in zip(table['pct'], table['fc'])]
    better = np.array([p if s is None else s for s, p in zip(steps, table['pct'])], dtype=float)
    return _gains(table, better, table['fc'], np.array([s is not None for s in steps]))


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