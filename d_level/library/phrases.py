"""
PHRASES: which notes fall inside a chart's phrases (Star Power, solos, BRE), and disjoint chords' per-lane
sustains, for both scoring models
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


# disjoint chords (lanes of different sustain lengths) -> {note index: [each lane's length]}
def lane_lengths(entry, n):
    raw = entry.get("sustain_lanes") or {}
    items = raw.items() if isinstance(raw, dict) else raw
    out = {}
    for idx, lengths in items:
        idx = int(idx)
        if 0 <= idx < n:
            out[idx] = [int(v) for v in (lengths.values() if isinstance(lengths, dict) else lengths)]
    return out