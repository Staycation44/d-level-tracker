"""
SCORING_RB3: Rock Band 3's scoring rules applied to a cached lead guitar chart (the RB3 library columns, rb3_*)

based on DarkRTA/rb3's decompilation, config/scoring.dta, and the disc archive's config/gen/star_thresholds.dtb.

    notes        25 points per note of a gem (a 3-note chord is 75), times the streak multiplier
    multiplier   1x for the first 10 gems, then 2x, 3x, 4x (bass 6x: five steps of 10); Overdrive doubles
    sustains     12 points a beat per note, times the multiplier, for a MIDI note longer than 160 ticks
    base score   every gem and sustain of a full combo with no Overdrive, multipliers applied
    bonus        100 points per gem in a solo phrase, plus 100 a second of Big Rock Ending
    stars        cutoff k = floor(new_instrument_thresholds[k] x base + new_bonus_thresholds[k] x bonus), k = 1-5 + Gold
    BRE          notes inside a Big Rock Ending are left out of the base (per YARG)

Used for player's Rock Band songs
"""

import math

import numpy as np

from d_level.library.phrases import inside_spans, lane_lengths
from d_level.values import is_missing

HEAD_PTS = 25
TAIL_PTS_BEAT = 12
GAME_RESOLUTION = 480
SUSTAIN_TICKS = 160
STREAK_STEP = 10
MAX_MULT = {"guitar": 4, "bass": 6, "keys": 4}
SOLO_NOTE_PTS = 100
BRE_PTS_SECOND = 100
GOLD = 6

STAR_KEYS = (1, 2, 3, 4, 5, "gold")
STAR_MULTS = {"guitar": (0.06, 0.12, 0.20, 0.47, 0.78, 1.15),
              "bass": (0.05, 0.10, 0.19, 0.47, 0.78, 1.15),
              "keys": (0.06, 0.12, 0.20, 0.47, 0.78, 1.15)}
BONUS_MULTS = (0.05, 0.10, 0.20, 0.30, 0.40, 0.95)

# star cutoffs
def thresholds(base, bonus, instrument="guitar", expert=True):
    out = {key: int(math.floor(np.float32(m) * np.float32(base) + np.float32(b) * np.float32(bonus)))
           for key, m, b in zip(STAR_KEYS, STAR_MULTS[instrument], BONUS_MULTS)}
    if not expert:
        out["gold"] = None
    return out


def stars_for(score, limits):
    earned = 0
    for k, key in enumerate(STAR_KEYS, start=1):
        if limits[key] is not None and score >= limits[key]:
            earned = k
        else:
            break
    return earned


def _gems(entry, n, resolution):
    sustain = np.asarray(entry["sustain"], dtype=np.int64)
    lanes = entry["notes"]["lanes"]
    disjoint = lane_lengths(entry, n)
    scale = GAME_RESOLUTION / resolution
    for i in range(n):
        if i in disjoint:
            ends = {}
            for length in disjoint[i]:
                ends[length] = ends.get(length, 0) + 1
            for length, notes in sorted(ends.items()):
                yield i, notes, length * scale
        else:
            yield i, int(lanes[i]).bit_count(), sustain[i] * scale


def _bre_seconds(entry, ticks):
    spans = entry.get("big_rock_ending") or []
    times = np.asarray(entry["notes"].get("time_ms", []), dtype=np.float64)
    if not spans or len(ticks) < 2:
        return 0.0
    total = 0.0
    for start, end in spans:
        before = np.nonzero(ticks < start)[0]
        if len(before) >= 2:
            a, b = before[max(0, len(before) - 8)], before[-1]
        else:
            a, b = 0, len(ticks) - 1
        if ticks[b] == ticks[a]:
            continue
        ms_per_tick = (times[b] - times[a]) / (ticks[b] - ticks[a])
        total += (end - start) * ms_per_tick / 1000
    return total


def chart_score(entry, timing, source_format="mid", chart_settings=None, other_sp=None, instrument="guitar",
                level="expert"):
    resolution = timing["resolution"]
    lanes = entry["notes"]["lanes"]
    n = len(lanes)
    ticks = np.asarray(entry["ticks"], dtype=np.int64)
    bre = inside_spans(ticks, entry.get("big_rock_ending", []), end_inclusive=True)
    cap = MAX_MULT[instrument]

    base = plain = 0.0
    gem_count = 0
    for i, notes, length in _gems(entry, n, resolution):
        if bre[i]:
            continue
        mult = min(gem_count // STREAK_STEP + 1, cap)
        points = HEAD_PTS * notes + (TAIL_PTS_BEAT * length / GAME_RESOLUTION * notes if length > SUSTAIN_TICKS else 0)
        base += mult * points
        plain += points
        gem_count += 1
    base, plain = int(base), int(plain)

    solo_notes = int((inside_spans(ticks, entry.get("solos", []), end_inclusive=False) & ~bre).sum())
    bonus = int(solo_notes * SOLO_NOTE_PTS + BRE_PTS_SECOND * _bre_seconds(entry, ticks))
    limits = thresholds(base, bonus, instrument, expert=level == "expert")
    out = {"rb3_note_count": int(n - bre.sum()), "rb3_base_score": plain, "rb3_fc_no_sp": base,
           "rb3_solo_bonus_max": solo_notes * SOLO_NOTE_PTS, "rb3_bonus_max": bonus}
    for key in STAR_KEYS:
        out[f"rb3_score_{key}"] = limits[key]
    return out


def thresholds_from_row(row):
    out = {}
    for key in STAR_KEYS:
        value = row.get(f"rb3_score_{key}")
        if key != "gold" and is_missing(value):
            return None
        out[key] = None if is_missing(value) else int(value)
    return out


def gap(stars, score, limits):
    if stars is None or score is None or limits is None or stars >= GOLD:
        return None
    target = limits[STAR_KEYS[int(stars)]]
    return None if target is None else max(target - int(score), 0)


def stars_against(score, limits):
    if limits is None or is_missing(score):
        return None
    return stars_for(int(score), limits)


def next_star_gap(row):
    stars, score = row.get("Stars"), row.get("Score")
    if is_missing(stars) or is_missing(score):
        return None
    return gap(int(stars), int(score), thresholds_from_row(row))


# the cutoffs already include the bonus, similar to YARG
def solo_bonus_estimate(_solo_max, _pct, _fc):
    return 0