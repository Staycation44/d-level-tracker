"""
TIMING - Shared tick -> ms conversion for the chart and midi parsers
"""

import math

import numpy as np

DEFAULT_BPM = 120.0  # MIDI default, and what the games assume before a song's first tempo marker


def clean_tempos(tempos):
    clean = {}
    dropped = []
    for tick, bpm in tempos.items():
        if isinstance(bpm, (int, float)) and math.isfinite(bpm) and bpm > 0:
            clean[tick] = float(bpm)
        else:
            dropped.append((tick, bpm))
    if not clean or min(clean) > 0:
        clean[0] = DEFAULT_BPM
    return clean, sorted(dropped)


def tempo_map(tempos, tick_res):
    sorted_ticks = sorted(tempos)

    ticks = np.asarray(sorted_ticks, dtype=np.int64)
    ms_per_beat = np.array([60000.0 / tempos[t] for t in sorted_ticks], dtype=np.float64)

    if ticks.size > 1:
        spans = (np.diff(ticks) / tick_res) * ms_per_beat[:-1]
        cum = np.concatenate(([0.0], np.cumsum(spans)))
    else:
        cum = np.zeros(ticks.size, dtype=np.float64)

    return ticks, cum, ms_per_beat


def ticks_to_ms(tick_values, tick_res, ticks, cum, ms_per_beat):
    values = np.asarray(tick_values, dtype=np.int64)
    if values.size == 0:
        return np.empty(0, dtype=np.float64)

    idx = np.searchsorted(ticks, values, side='right') - 1
    np.clip(idx, 0, None, out=idx)

    return cum[idx] + ((values - ticks[idx]) / tick_res) * ms_per_beat[idx]


def converter(tempos, tick_res, warn_label, dropped=()):
    tempos, invalid = clean_tempos(tempos)
    arrays = tempo_map(tempos, tick_res)
    warnings = [
        (warn_label, 'InvalidTempo', f"skipped tempo marker at tick {tick} ({bpm} BPM)")
        for tick, bpm in sorted([*dropped, *invalid])
    ]

    def to_ms_array(tick_values):
        return ticks_to_ms(tick_values, tick_res, *arrays)

    return to_ms_array, warnings


def masks_to_stream(masks_by_tick, to_ms_array):
    ordered_ticks = sorted(masks_by_tick)
    return {
        'time_ms': to_ms_array(ordered_ticks).astype(np.float32),   # float32 shrinks the cache size, D is almost identical
        'lanes': np.array([masks_by_tick[t] for t in ordered_ticks], dtype=np.uint8),
    }