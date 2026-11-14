"""
SCORING_YARG - YARG's scoring rules applied to a cached lead guitar chart (the YARG library columns, yarg_*)

Read from YARG's source: GuitarEngine.CalculateChartScores, BaseEngine / BaseEngine.Generic (scoring, solos,
star thresholds), FiveFretGuitarPlayer and BasePlayer (the multipliers), MoonSongLoader.Guitar (disjoint
chords) and the .mid / .chart readers (sustain cutoff).

    notes        50 points per gem, times the combo multiplier
    multiplier   1x for combo 1-9, 2x from 10, 3x from 20, 4x from 30, SP doubles while active
    sustains     ceil(length / (resolution / 25)) points - 25 a beat, whatever the tempo, times the multiplier
    cutoff       a sustain shorter than the cutoff is dropped before scoring: song.ini
                 sustain_cutoff_threshold when set (0 counts as 1), otherwise resolution/3 in .mid and none in.chart
    base score   every note and sustain of a full combo with no Star Power, multipliers applied (different from CH's 1x)
    solo bonus   up to 100 points per solo note (a chord is one note), nothing below 60% of a solo hit
                 then 100 x hit x (pct - 0.6) / 0.4, rounded down to a multiple of 50
    stars        threshold k = floor(base x m[k] + max solo bonus x s[k]) for 1-5 stars + Gold
                 a star is earned once score is above its threshold
    BRE          notes inside a BRE phrase can't be hit or missed / they score nothing
                 left out of the base and the solos, and don't count in YARG's note total
"""

import math

import numpy as np

from d_level.library.phrases import inside_spans
from d_level.yarg.scores_yarg import GOLD
from d_level.values import is_missing

NOTE_POINTS = 50
SUSTAIN_POINTS_PER_BEAT = 25
SOLO_POINTS_PER_NOTE = 100
MAX_MULTIPLIER = 4

STAR_KEYS = (1, 2, 3, 4, 5, "gold")
STAR_MULTIPLIERS = (0.06, 0.12, 0.20, 0.47, 0.78, 1.15)        # guitar
SOLO_MULTIPLIERS = (0.05, 0.10, 0.20, 0.35, 0.65, 0.95)


def sustain_cutoff(source_format, resolution, chart_settings=None):
    raw = (chart_settings or {}).get("sustain_cutoff_threshold")
    try:
        if raw is not None and str(raw).strip() != "":
            value = int(float(raw))
            if value >= 0:
                return max(value, 1) if source_format == "mid" else value, "song.ini"
    except ValueError:
        pass
    if source_format == "mid":
        return resolution // 3, "mid default"
    return 0, "none"


def thresholds(base, solo_max):
    return {key: int(math.floor(base * m + solo_max * s))
            for key, m, s in zip(STAR_KEYS, STAR_MULTIPLIERS, SOLO_MULTIPLIERS)}


def stars_for(score, limits):
    earned = 0
    for k, key in enumerate(STAR_KEYS, start=1):
        if score > limits[key]:
            earned = k
        else:
            break
    return earned


def lane_lengths(entry, n):
    raw = entry.get("sustain_lanes") or {}
    items = raw.items() if isinstance(raw, dict) else raw
    out = {}
    for idx, lengths in items:
        idx = int(idx)
        if 0 <= idx < n:
            out[idx] = [int(v) for v in (lengths.values() if isinstance(lengths, dict) else lengths)]
    return out


def chart_score(entry, timing, source_format, chart_settings=None):
    lanes = entry["notes"]["lanes"]
    n = len(lanes)
    resolution = timing["resolution"]
    ticks = np.asarray(entry["ticks"], dtype=np.int64)
    gems = np.array([bin(int(m)).count("1") for m in lanes], dtype=np.int64)
    cutoff, _source = sustain_cutoff(source_format, resolution, chart_settings)
    raw = np.asarray(entry["sustain"], dtype=np.int64)
    sustain = np.where(raw < cutoff, 0, raw)
    disjoint = {i: [0 if v < cutoff else v for v in ls] for i, ls in lane_lengths(entry, n).items()}
    disjoint = {i: ls for i, ls in disjoint.items() if len(set(ls)) > 1}
    bre = inside_spans(ticks, entry.get("big_rock_ending", []), end_inclusive=True)
    cap = MAX_MULTIPLIER
    per_point = resolution / SUSTAIN_POINTS_PER_BEAT

    base = 0.0
    note_base = 0.0
    combo = 0
    for i in range(n):
        if bre[i]:
            continue
        mult = min(combo // 10 + 1, cap)
        if i in disjoint:
            points = NOTE_POINTS * gems[i] + sum(math.ceil(v / per_point) for v in disjoint[i])
            combo += 2
        else:
            points = NOTE_POINTS * gems[i] + math.ceil(sustain[i] / per_point)
            combo += 1
        base += mult * points
        note_base += points
    base = int(round(base))
    note_base = int(round(note_base))

    solo_notes = int((inside_spans(ticks, entry.get("solos", []), end_inclusive=source_format == "chart") & ~bre).sum())
    solo_max = solo_notes * SOLO_POINTS_PER_NOTE
    limits = thresholds(base, solo_max)
    out = {"yarg_note_count": int(n - bre.sum()), "yarg_base_score": note_base, "yarg_fc_no_sp": base}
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
