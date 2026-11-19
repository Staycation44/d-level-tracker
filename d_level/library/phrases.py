"""
PHRASES: which notes fall inside a chart's phrases (Star Power, solos, BRE), for both scoring models
"""

import numpy as np


def inside_spans(ticks, spans, end_inclusive):
    inside = np.zeros(len(ticks), dtype=bool)
    for start, end in spans:
        hit = ticks >= start
        if end is not None:
            hit &= (ticks <= end) if end_inclusive else (ticks < end)
        inside |= hit
    return inside
