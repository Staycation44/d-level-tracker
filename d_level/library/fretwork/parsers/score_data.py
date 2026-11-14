"""
SCORE_DATA: the raw data a scoring model needs, shared by the chart and midi parsers
"""

import numpy as np

# song.ini setting the scoring models needs
SETTING_TAGS = ('sustain_cutoff_threshold',)   

# song res & settings tag
def chart_settings(resolution, ini):
    ini = ini or {}
    return {'resolution': resolution, **{tag: ini.get(tag) for tag in SETTING_TAGS}}

# [(tick, is_on)] -> [(start, end)] of phrases
def marker_spans(events):
    spans, start = [], None
    for tick, is_on in events:
        if is_on and start is None:
            start = tick
        elif not is_on and start is not None:
            spans.append((start, tick))
            start = None
    return spans


def level_additions(lengths_by_tick, star_power, solos, big_rock_ending=()):
    ticks = sorted(lengths_by_tick)
    sustain = np.zeros(len(ticks), dtype=np.uint32)
    lanes_out = {}
    for i, tick in enumerate(ticks):
        lengths = lengths_by_tick[tick]
        longest = max(lengths.values()) if lengths else 0
        sustain[i] = max(int(longest), 0)
        if len(set(lengths.values())) > 1:
            lanes_out[i] = {int(lane): int(length) for lane, length in sorted(lengths.items())}
    return {
        'ticks': np.asarray(ticks, dtype=np.uint32),
        'sustain': sustain,
        'sustain_lanes': lanes_out,
        'star_power': sorted((int(a), int(b)) for a, b in star_power),
        'solos': sorted((int(a), None if b is None else int(b)) for a, b in solos),
        'big_rock_ending': sorted((int(a), int(b)) for a, b in big_rock_ending),   # .mid only, YARG uses
    }


def song_timing(resolution, clean_tempos, time_signatures):
    by_tick = {}
    for tick, num, den in time_signatures:
        if num > 0 and den > 0:
            by_tick[int(tick)] = (int(num), int(den))
    by_tick.setdefault(0, (4, 4))
    return {
        'resolution': int(resolution),
        'tempos': sorted((int(t), float(b)) for t, b in clean_tempos.items()),
        'time_signatures': [(t, n, d) for t, (n, d) in sorted(by_tick.items())],
    }


def solo_spans(markers):
    spans, start = [], None
    for tick, is_start in sorted(markers, key=lambda m: (m[0], m[1])):
        if is_start and start is None:
            start = tick
        elif not is_start and start is not None:
            spans.append((start, tick))
            start = None
    if start is not None:
        spans.append((start, None))
    return spans