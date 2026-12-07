"""
POOL: shared plumbing for the parsers' loops: a process pool behind one progress bar

Progress bars clear when done (leave=False) and stay hidden when there's no terminal (a scheduled run)

ONE POOL PER BUILD: shared() keeps one process pool open for a whole build/analyze
"""

import concurrent.futures as cf
import contextlib
import os

import tqdm

_SHARED = None


def error_row(label, exc):
    return (str(label), type(exc).__name__, str(exc) or repr(exc))


def resolve_workers(max_workers):
    if max_workers is not None:
        return max(1, int(max_workers))
    return max(1, (os.cpu_count() or 1) - 1)

# one process pool for the whole library build/analyze
@contextlib.contextmanager
def shared(max_workers=None):
    global _SHARED
    if _SHARED is not None:
        yield _SHARED[0]
        return
    workers = resolve_workers(max_workers)
    pool = cf.ProcessPoolExecutor(max_workers=workers)
    _SHARED = (pool, workers)
    try:
        yield pool
    finally:
        _SHARED = None
        pool.shutdown(cancel_futures=True)


def current():
    return _SHARED[0] if _SHARED is not None else None


# worker(item) -> (result, error) for every item
def run_parallel(worker, items, desc, unit, max_workers=None):
    items = list(items)
    if not items:
        return
    if _SHARED is not None:
        pool, workers = _SHARED
        yield from _mapped(pool, worker, items, workers, desc, unit)
        return
    workers = resolve_workers(max_workers)
    with cf.ProcessPoolExecutor(max_workers=workers) as pool:
        yield from _mapped(pool, worker, items, workers, desc, unit)


def _mapped(pool, worker, items, workers, desc, unit):
    chunksize = max(1, len(items) // (workers * 4))
    results = pool.map(worker, items, chunksize=chunksize)
    yield from tqdm.tqdm(results, total=len(items), desc=desc, unit=unit, leave=False, disable=None)


def collect_streams(results, errors=None):
    errors = errors if errors is not None else []
    streams = {}
    for stream, error in results:
        if stream is None:
            errors.append(error)
            continue
        errors.extend(stream.pop('warnings', []))
        streams[stream['song_path']] = stream
    return streams


def collect_songs(results, errors=None):
    errors = errors if errors is not None else []
    ini_rows, note_index = {}, {}
    for result, error in results:
        if result is None:
            errors.append(error)
            continue
        songs, song_errors = result
        errors.extend(song_errors)
        for meta_row, note_stream in songs:
            errors.extend(note_stream.pop('warnings', []))
            song_path = meta_row['SongPath']
            ini_rows[song_path] = meta_row
            note_index[song_path] = note_stream
    return ini_rows, note_index