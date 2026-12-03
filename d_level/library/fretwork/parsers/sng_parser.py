"""
SNG_PARSER - .sng containers (spec: github.com/mdsitton/SngFileFormat)
the same metadata row and note stream as a song folder
Only notes.mid / notes.chart are read out of a container (midi preferred, per the games)
Each song carries the MD5 of the whole container and of the notes file inside it
"""

import hashlib
import pathlib
import struct

import numpy as np

from d_level.library.fretwork.parsers import (
    chart_parser,
    ini_parser,
    mid_parser,
    pool,
    text_decode,
)

MAGIC = b'SNGPKG'

WANTED_FILES = {'notes.mid', 'notes.chart'}


class SngError(ValueError):
    """Raised for a malformed/unrecognized .sng container."""


def _read_exact(f, n, what):
    data = f.read(n)
    if len(data) != n:
        raise SngError(f"truncated while reading {what} ({len(data)}/{n} bytes)")
    return data


def _u32(f, what='uint32'):
    return struct.unpack('<I', _read_exact(f, 4, what))[0]


def _u64(f, what='uint64'):
    return struct.unpack('<Q', _read_exact(f, 8, what))[0]


def _i32(f, what='int32'):
    return struct.unpack('<i', _read_exact(f, 4, what))[0]


def _read_header(f):
    magic = _read_exact(f, 6, 'magic')
    if magic != MAGIC:
        raise SngError(f"not an SNG container (bad magic {magic!r})")
    version = _u32(f, 'version')
    xor_mask = _read_exact(f, 16, 'xorMask')
    return version, xor_mask


def _require_room_for_count(section_len, what):
    if section_len < 8:
        raise SngError(f"{what} section too short to hold its own count field ({section_len} bytes)")

def _require_within_section(f, section_end, what):
    if f.tell() > section_end:
        raise SngError(f"{what} section ran past its declared length by {f.tell() - section_end} bytes")


def _read_metadata_section(f):
    section_len = _u64(f, 'metadata section length')
    section_end = f.tell() + section_len
    _require_room_for_count(section_len, 'metadata')
    count = _u64(f, 'metadata count')
    pairs = {}
    for _ in range(count):
        key = _read_exact(f, _i32(f, 'metadata key length'), 'metadata key').decode('utf-8', errors='replace')
        value = _read_exact(f, _i32(f, 'metadata value length'), 'metadata value').decode('utf-8', errors='replace')
        pairs[key] = value
    _require_within_section(f, section_end, 'metadata')
    f.seek(section_end)
    return pairs


def _read_file_index_section(f):
    section_len = _u64(f, 'file index section length')
    section_end = f.tell() + section_len
    _require_room_for_count(section_len, 'file index')
    count = _u64(f, 'file count')
    entries = []
    for _ in range(count):
        name_len = _read_exact(f, 1, 'filename length')[0]
        name = _read_exact(f, name_len, 'filename').decode('utf-8', errors='replace')
        contents_len = _u64(f, 'file contents length')
        contents_index = _u64(f, 'file contents index')
        entries.append((name, contents_len, contents_index))
    _require_within_section(f, section_end, 'file index')
    f.seek(section_end)
    return entries

def _unmask(masked, xor_mask):
    if not masked:
        return b''
    data = np.frombuffer(masked, dtype=np.uint8)
    idx = np.arange(len(data), dtype=np.uint32)
    mask_bytes = np.frombuffer(xor_mask, dtype=np.uint8)
    key = mask_bytes[idx % 16] ^ (idx & 0xFF).astype(np.uint8)
    return (data ^ key).tobytes()

def _read_sng(path):
    with open(path, 'rb') as f:
        _version, xor_mask = _read_header(f)
        metadata = _read_metadata_section(f)
        entries = _read_file_index_section(f)
        _u64(f, 'file data section length')       # skipped: the index holds absolute offsets

        files = {}
        for name, length, index in entries:
            lname = name.lower()
            if lname not in WANTED_FILES or lname in files:
                continue
            f.seek(index)
            masked = _read_exact(f, length, f"'{name}' contents")
            files[lname] = _unmask(masked, xor_mask)

    return metadata, files


# the container's MD5 is streamed
def _checksums(path, files):
    with open(path, 'rb') as f:
        checksums = {'sng': hashlib.file_digest(f, 'md5').hexdigest()}
    for name in ('notes.mid', 'notes.chart'):
        if name in files:
            checksums[name] = hashlib.md5(files[name]).hexdigest()
            checksums[f'sha1:{name}'] = hashlib.sha1(files[name]).hexdigest()
    return checksums


def sng_song(path):
    path = pathlib.Path(path)
    song_path = str(path.resolve())

    raw_meta, files = _read_sng(path)
    if not files:
        raise SngError(f"{path}: no notes.mid or notes.chart found inside container")

    ini = {key.strip().lower(): value for key, value in raw_meta.items()}
    meta_row = ini_parser.ini_metadata_from_pairs(ini, song_path)

    checksums = _checksums(path, files)

    warnings = []
    note_stream = None
    mid_exc = None

    if 'notes.mid' in files:
        try:
            note_stream = mid_parser.mid_notes_from_bytes(
                files['notes.mid'], song_path, warn_label=f"{path}!notes.mid", ini=ini)
            warnings.extend(note_stream.pop('warnings', []))
            if 'notes.chart' in files:
                warnings.append((f"{path}!notes.chart", 'MultipleChart',
                                 "container also has notes.mid - notes.mid used, notes.chart ignored"))
        except Exception as exc:
            if 'notes.chart' not in files:
                raise
            mid_exc = exc
            warnings.append(pool.error_row(f"{path}!notes.mid", exc))
            warnings.append((f"{path}!notes.chart", 'ChartFallback',
                             "notes.mid failed to parse - using notes.chart instead"))

    if note_stream is None:
        try:
            chart_text = text_decode.decode_text(files['notes.chart'])
            note_stream = chart_parser.chart_notes_from_text(
                chart_text, song_path, warn_label=f"{path}!notes.chart", ini=ini)
        except Exception as exc:
            if mid_exc is None:
                raise
            raise SngError(
                f"notes.mid: {type(mid_exc).__name__}: {mid_exc} / "
                f"notes.chart fallback: {type(exc).__name__}: {exc}"
            ) from exc
        warnings.extend(note_stream.pop('warnings', []))

    note_stream['warnings'] = warnings
    note_stream['checksums'] = checksums
    return meta_row, note_stream


def sng_unparsed(path):
    path = pathlib.Path(path)
    try:
        raw_meta, files = _read_sng(path)
    except Exception:
        raw_meta, files = {}, {}
    try:
        checksums = _checksums(path, files)
    except OSError:
        return None, {}
    ini = {key.strip().lower(): value for key, value in raw_meta.items()}
    try:
        meta_row = ini_parser.ini_metadata_from_pairs(ini, str(path.resolve()))
    except Exception:
        meta_row = None
    return meta_row, checksums


def _sng_song_worker(file):
    try:
        return ([sng_song(file)], []), None
    except Exception as exc:
        return None, pool.error_row(file, exc)


def sng_loop(files, errors=None, max_workers=None):
    results = pool.run_parallel(_sng_song_worker, files, "Parsing sng", "file", max_workers)
    return pool.collect_songs(results, errors)
