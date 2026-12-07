"""
SCORING_YARG - YARG's scoring rules applied to a cached lead guitar chart (the YARG library columns, yarg_*)

Read from YARG's source: GuitarEngine.CalculateChartScores, BaseEngine / BaseEngine.Generic (scoring, solos,
star thresholds), FiveFretGuitarPlayer and BasePlayer (the multipliers), MoonSongLoader.Guitar (disjoint
chords) and the .mid / .chart readers (sustain cutoff).

    notes        50 points per gem, times the combo multiplier
    multiplier   1x for combo 1-9, 2x from 10, 3x from 20, 4x from 30, SP doubles while active
    sustains     ceil(length / (resolution / 25)) points - 25 a beat, whatever the tempo, times the multiplier
    disjoint     a chord whose lanes differ in length: each lane's sustain scores, and it adds 2 to combo
    cutoff       a sustain shorter than the cutoff is dropped before scoring: song.ini
                 sustain_cutoff_threshold when set (0 counts as 1 in .mid), otherwise resolution/3 in .mid and none in .chart
    base score   every note and sustain of a full combo with no Star Power, multipliers applied (different from CH's 1x)
    solo bonus   up to 100 points per solo note (a chord is one note), nothing below 60% of a solo hit
                 then 100 x hit x (pct - 0.6) / 0.4, rounded down to a multiple of 50
    stars        threshold k = floor(base x m[k] x scale + max solo bonus x s[k]) for 1-5 stars + Gold
                 a star is earned once score is above its threshold
    SP presence  current nightly scales the base term by the chart's Star Power/unison pieces
    BRE          notes inside a BRE phrase are left out of the base and YARG's note total (not the solo maximum)
"""

import math

import numpy as np

from d_level.library.phrases import inside_spans, lane_lengths
from d_level.yarg.scores_yarg import GOLD
from d_level.values import is_missing

NOTE_PTS = 50
SUS_PTS_BEAT = 25
SOLO_NOTE_PTS = 100
MAX_MULT = 4

STAR_KEYS = (1, 2, 3, 4, 5, "gold")
STAR_MULTS = np.array((0.06, 0.12, 0.20, 0.47, 0.78, 1.15), dtype=np.float32)
SOLO_MULTS = np.array((0.05, 0.10, 0.20, 0.35, 0.65, 0.95), dtype=np.float32)

PRESENCE_SCALE = {"unison": 1.0, "sp": 1.2 / 1.3, "none": 1.0 / 1.3}

# YARG builds whose cutoffs are scaled by SP presence: add "release" once merged
SCALED_BUILDS = ("nightly",)


def sustain_cutoff(source_format, resolution, chart_settings=None):
    raw = (chart_settings or {}).get("sustain_cutoff_threshold")
    try:
        if raw is not None and str(raw).strip() != "":
            value = int(float(raw))
            if value >= 0:
                return max(value, 1) if source_format == "mid" else value
    except ValueError:
        pass
    if source_format == "mid":
        return resolution // 3
    return 0


def thresholds(base, solo_max, scale=1.0):
    base32, solo32 = np.float32(base), np.float32(solo_max)
    return {key: int(math.floor(float(base32 * m) * scale + float(solo32 * s)))
            for key, m, s in zip(STAR_KEYS, STAR_MULTS, SOLO_MULTS)}


def _close(a, b, tolerance):
    return abs(a - b) <= tolerance

# an SP list copying one already taken
def _copies(taken, other, tolerance):
    return len(other) == len(taken) and all(_close(a0, o0, tolerance) and _close(a1, o1, tolerance)
                                            for (a0, a1), (o0, o1) in zip(taken, other))

# a unison sP phrase when two end within tolerance
def has_unison(guitar_sp, other_sp, tolerance):
    taken = [sorted(guitar_sp)]
    for part in other_sp or ():
        part = sorted(part)
        if part and not any(_copies(t, part, tolerance) for t in taken):
            taken.append(part)
    others = [phrase for part in taken[1:] for phrase in part]
    for start, end in taken[0]:
        group = [(start, end)] + [(a, b) for a, b in others if _close(a, start, tolerance)]
        first = group[0]
        for phrase in group[1:]:
            if phrase[0] < first[0]:
                first = phrase
        if len(group) > 1 and sum(_close(b, first[1], tolerance) for _a, b in group) >= 2:
            return True
    return False

# unison / sp / none: "sp" needs a guitar note under a phrase
def sp_presence(ticks, star_power, resolution, other_sp=None):
    if not star_power or not inside_spans(ticks, star_power, end_inclusive=False).any():
        return "none"
    return "unison" if has_unison(star_power, other_sp, int(resolution) // 4 - 1) else "sp"


def stars_for(score, limits):
    earned = 0
    for k, key in enumerate(STAR_KEYS, start=1):
        if score > limits[key]:
            earned = k
        else:
            break
    return earned


def chart_score(entry, timing, source_format, chart_settings=None, other_sp=None):
    lanes = entry["notes"]["lanes"]
    n = len(lanes)
    resolution = timing["resolution"]
    ticks = np.asarray(entry["ticks"], dtype=np.int64)
    gems = np.array([int(m).bit_count() for m in lanes], dtype=np.int64)
    cutoff = sustain_cutoff(source_format, resolution, chart_settings)
    raw = np.asarray(entry["sustain"], dtype=np.int64)
    sustain = np.where(raw < cutoff, 0, raw)
    disjoint = {i: [0 if v < cutoff else v for v in ls] for i, ls in lane_lengths(entry, n).items()}
    disjoint = {i: ls for i, ls in disjoint.items() if len(set(ls)) > 1}
    bre = inside_spans(ticks, entry.get("big_rock_ending", []), end_inclusive=True)
    cap = MAX_MULT
    per_point = resolution / SUS_PTS_BEAT

    base = 0.0
    note_base = 0.0
    combo = 0
    for i in range(n):
        if bre[i]:
            continue
        mult = min(combo // 10 + 1, cap)
        if i in disjoint:
            points = NOTE_PTS * gems[i] + sum(math.ceil(v / per_point) for v in disjoint[i])
            combo += 2
        else:
            points = NOTE_PTS * gems[i] + math.ceil(sustain[i] / per_point)
            combo += 1
        base += mult * points
        note_base += points
    base = int(round(base))
    note_base = int(round(note_base))

    solo_notes = int(inside_spans(ticks, entry.get("solos", []), end_inclusive=source_format == "chart").sum())
    solo_max = solo_notes * SOLO_NOTE_PTS
    limits = thresholds(base, solo_max)
    out = {"yarg_note_count": int(n - bre.sum()), "yarg_base_score": note_base, "yarg_fc_no_sp": base,
           "yarg_solo_bonus_max": solo_max,
           "yarg_sp_presence": sp_presence(ticks, entry.get("star_power", []), resolution, other_sp)}
    for key in STAR_KEYS:
        out[f"yarg_score_{key}"] = limits[key]
    return out


def thresholds_from_row(row):
    out = {}
    for key in STAR_KEYS:
        value = row.get(f"yarg_score_{key}")
        if value is None or (isinstance(value, float) and math.isnan(value)):
            return None
        out[key] = int(value)
    return out


def gap(stars, score, limits):
    if stars is None or score is None or limits is None or stars >= GOLD:
        return None
    key = STAR_KEYS[int(stars)]
    return max(limits[key] + 1 - int(score), 0)


def stars_against(score, limits):
    if limits is None or score is None or (isinstance(score, float) and math.isnan(score)):
        return None
    return stars_for(int(score), limits)


def report_star_scores(yarg_scores):
    out = {k: yarg_scores[k] + 1 for k in (1, 2, 3, 4, 5)}
    out[6] = yarg_scores["gold"] + 1
    return out


def next_star_gap(row):
    stars, score = row.get("Stars"), row.get("Score")
    if is_missing(stars) or is_missing(score):
        return None
    return gap(int(stars), int(score), thresholds_from_row(row))


# nothing to take off a score before comparing it with the star thresholds
def solo_bonus_estimate(_solo_max, _pct, _fc):
    return 0