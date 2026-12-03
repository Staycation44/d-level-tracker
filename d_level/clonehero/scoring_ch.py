"""
SCORING_CH: Clone Hero's scoring rules applied to a cached lead guitar chart

Rules, from the Clone Hero wiki and checked against my scores:
    sources      the CH wiki How to Play page: https://wiki.clonehero.net/books/clone-hero-manual/page/how-to-play
                 and Dictionary: https://wiki.clonehero.net/books/general-info/page/dictionary

    notes        50 points per gem, times the combo multiplier
    multiplier   1x for combo 1-9, 2x from 10, 3x from 20, 4x from 30, SP doubles while active
    sustains     points in steps of resolution/25 chart ticks (times multiplier)
    cutoff       a sustain at or under the cutoff scores nothing
    stars        score / base score (every note and sustain at 1x): (solo bonuses don't count)
                 3 stars 1.0x, 4 stars 2.0x, 5 stars 2.8x, 6 stars 3.6x, 7 stars 4.4x base score
    solos        100 points per solo note at 100% of the solo hit, nothing at 50% or below
                 the stored score includes them, so stars are worked out from the score minus the solo bonus
                 scoredata.bin doesn't record the solos' own %, so that bonus is estimated using the scored %


Not modeled:
Star Power gains (CH_Opt style)
Extended sustain edge cases:
- the multiplier rising during a sustain that outlasts later notes
- a sustain held while later notes are played scoring on its own
"""

import math

import numpy as np

from d_level.library.phrases import inside_spans, lane_lengths
from d_level.values import is_missing

STAR_MULTS = {3: 1.0, 4: 2.0, 5: 2.8, 6: 3.6, 7: 4.4}
NOTE_PTS = 50
SOLO_NOTE_PTS = 100
SUS_STEPS_RES = 25

# the solo bonus estimate starts at 80%
SOLO_CURVE_START = 80


def multipliers(n):
    return np.minimum(4, 1 + (np.arange(n) + 1) // 10)


# song.ini sustain_cutoff_threshold when set, else resolution/3 + 1 in .mid (none in .chart)
def sustain_cutoff(source_format, resolution, chart_settings=None):
    raw = (chart_settings or {}).get("sustain_cutoff_threshold")
    try:
        if raw is not None and str(raw).strip() != "":
            return max(int(float(raw)), 0)
    except ValueError:
        pass
    if source_format == "mid":
        return resolution // 3 + 1
    return 0


def _sustain_step(resolution):
    return max(resolution // SUS_STEPS_RES, 1)


def sustain_points(sustain, resolution, cutoff):
    lengths = sustain.astype(np.int64)
    points = -(-lengths // _sustain_step(resolution))
    points[lengths <= cutoff] = 0
    return points


def stars_for(average):
    earned = [s for s, m in STAR_MULTS.items() if average >= m]
    return max(earned) if earned else 0


def threshold_score(base, stars):
    return math.ceil(STAR_MULTS[stars] * base)


def chart_score(entry, timing, source_format, chart_settings=None):
    lanes = entry["notes"]["lanes"]
    n = len(lanes)
    resolution = timing["resolution"]
    ticks = entry["ticks"].astype(np.int64)
    gems = np.array([int(m).bit_count() for m in lanes], dtype=np.int64)
    mult = multipliers(n)
    cutoff = sustain_cutoff(source_format, resolution, chart_settings)
    sus_pts = sustain_points(entry["sustain"].astype(np.int64), resolution, cutoff)
    for i, lengths in lane_lengths(entry, n).items():
        sus_pts[i] = sustain_points(np.asarray(lengths, dtype=np.int64), resolution, cutoff).sum()

    base = int((NOTE_PTS * gems).sum() + sus_pts.sum())
    fc_no_sp = int((NOTE_PTS * gems * mult).sum() + (sus_pts * mult).sum())
    solo_notes = int(inside_spans(ticks, entry.get("solos", []), end_inclusive=source_format == "chart").sum())
    return {
        "clonehero_base_score": base,
        **{f"clonehero_score_{s}": threshold_score(base, s) for s in STAR_MULTS},
        "clonehero_fc_no_sp": fc_no_sp,
        "clonehero_fc_no_sp_stars": stars_for(fc_no_sp / base if base else 0.0),
        "clonehero_solo_bonus_max": solo_notes * SOLO_NOTE_PTS,
        "sp_phrases": len(entry.get("star_power", [])),
    }


def solo_bonus_estimate(solo_max, pct, fc):
    if is_missing(solo_max) or not solo_max:
        return 0
    if not is_missing(fc) and bool(fc):
        return int(solo_max)
    if is_missing(pct):
        return 0
    ramp = min(max((float(pct) - SOLO_CURVE_START) / (100 - SOLO_CURVE_START), 0.0), 1.0)
    return int(round(int(solo_max) * ramp * float(pct) / 100))


def next_star_gap(row):
    stars, score = row.get("Stars"), row.get("Score")
    if is_missing(stars) or is_missing(score):
        return None
    nxt = max(int(stars) + 1, 3)
    if nxt > 7:
        return None
    target = row.get(f"score_{nxt}")
    if is_missing(target):
        return None
    solo = solo_bonus_estimate(row.get("solo_bonus_max"), row.get("Pct"), row.get("FC"))
    return max(int(target) - (int(score) - solo), 0)