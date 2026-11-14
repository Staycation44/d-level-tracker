"""
WINDOWING: the shared sliding-window mechanics for fret_density

    WINDOW_MS / STEP_MS   1s windows in 250ms steps
    windowed_sum()        per-event values summed over each [start, start + window) on a grid
    rate_stats()          the peak / average / median / std block every per-second metric reports
"""

import numpy as np

WINDOW_MS = 1000
STEP_MS = WINDOW_MS / 4

POPCOUNT = np.array([bin(i).count('1') for i in range(256)], dtype=np.int64)


def sort_stream(times, *arrays):
    times = np.asarray(times, dtype=np.float64)
    arrays = [np.asarray(arr) for arr in arrays]
    if times.size > 1 and not np.all(np.diff(times) >= 0):
        order = np.argsort(times, kind='stable')
        times = times[order]
        arrays = [arr[order] for arr in arrays]
    return (times, *arrays)


def make_grid(n_samples, step_ms=STEP_MS):
    return np.arange(n_samples, dtype=np.float64) * step_ms


def grid_to(end_ms, step_ms=STEP_MS):
    return make_grid(int(end_ms // step_ms) + 1, step_ms)


def windowed_sum(times, values, grid, window_ms=WINDOW_MS):
    if times.size == 0 or grid.size == 0:
        return np.zeros(grid.size, dtype=np.float64)

    prefix = np.concatenate(([0.0], np.cumsum(np.asarray(values, dtype=np.float64))))
    left = np.searchsorted(times, grid, side='left')
    right = np.searchsorted(times, grid + window_ms, side='left')
    return prefix[right] - prefix[left]


def _active(values, active_mask=None):
    return values[values > 0 if active_mask is None else active_mask]


def active_median(values, active_mask=None):
    active = _active(values, active_mask)
    return float(np.median(active)) if active.size else 0.0


def active_std(values, active_mask=None):
    active = _active(values, active_mask)
    return float(np.std(active)) if active.size else 0.0


def rate_stats(name, window_values, total, dur_s, active_mask=None):
    return {
        f'p{name}': float(window_values.max()) if window_values.size else 0.0,
        f'a{name}': total / dur_s if dur_s > 0 else 0.0,
        f'med{name}': active_median(window_values, active_mask),
        f'std{name}': active_std(window_values, active_mask),
    }