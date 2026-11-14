"""
5 FRET FORMULA v3: one difficulty number per chart, from fret_density's metrics

    D = (N + V) * COV * STAM

    N    = ((medNPS + 0.05 aNPS) * aNPS * pNPS) ** (1/3)        notes per second: median, average, peak
    V    = ((medVPS + 0.05 aVPS) * aVPS * pVPS) ** (1/3)        fret changes per second, the same way
    COV  = 1 + sqrt(cvN * cvV)                                  how uneven the chart is (cv = std / (med + avg))
    STAM = (DurationS / 230) ** 0.20                            long charts count a little more

RemapDiff (0-6) uses fretwork's lead guitar bins
CalcTier is about one tier per 20% more D (LN_INC in log D from BASE_D)
"""

import math

DIFF_LABELS = [0, 1, 2, 3, 4, 5, 6]

GUITAR_REMAP_BINS = [0, 7.2, 8.6, 10.3, 12.0, 14.0, 17.1, math.inf]

BASE_D = 7.101
LN_INC = 0.1792


def remap_diff(D):
    if D <= 0:
        return 0  # broken/zero-density songs -> 0
    bin_edges = GUITAR_REMAP_BINS
    lower = bin_edges[0]
    for label, upper in zip(DIFF_LABELS, bin_edges[1:]):
        if lower < D <= upper:
            return label
        lower = upper
    return None

def calc_tier(D):
    if D < BASE_D:
        return 0
    return int(math.floor(math.log(D / BASE_D) / LN_INC) + 1)

def calc_nvcov(metrics):
    pNPS, medNPS, aNPS, stdNPS = metrics['pNPS'], metrics['medNPS'], metrics['aNPS'], metrics['stdNPS']
    pVPS, medVPS, aVPS, stdVPS = metrics['pVPS'], metrics['medVPS'], metrics['aVPS'], metrics['stdVPS']
    DurationS = metrics['DurationS']

    epsN = aNPS * 0.05
    N = ((medNPS + epsN) * aNPS * pNPS) ** (1 / 3)
    cvN = stdNPS / (medNPS + aNPS)

    epsV = aVPS * 0.05
    V = ((medVPS + epsV) * aVPS * pVPS) ** (1 / 3)
    cvV = stdVPS / (medVPS + aVPS)

    COV = 1 + (cvN * cvV) ** 0.5

    T_REF  = 230.0 # 3-4 min average song
    S_STAM = 0.20 # curve exponent
    STAM = (DurationS / T_REF) ** S_STAM

    D = (N + V) * COV * STAM

    return {
        'N': N,
        'V': V,
        'CoV': COV,
        'STAM': STAM,
        'D': D,
    }

def anchor_remap_tier(expert_metrics):
    if expert_metrics is None:
        return None, None
    expert_D = calc_nvcov(expert_metrics)['D']
    return remap_diff(expert_D), calc_tier(expert_D)