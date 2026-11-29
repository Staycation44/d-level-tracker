"""
DTA_PARSER: extracted Rock Band packs -> the same metadata row / note stream shapes as a song folder (from fretwork)

An extracted CON (what YARG loads as an "unpacked" CON) is a songs.dta in a folder named songs, plus a folder per song:
    <pack>/songs/songs.dta
    <pack>/songs/<shortname>/<shortname>.mid
Only that layout is read: a songs.dta anywhere else (unpacked GH2 ARKs, Onyx DIY config/ folders) is skipped

One songs.dta may hold many songs, so song_path for each is f"{songs.dta path}::{shortname}" (same idea as rb3con)
A song that fails inside a pack is logged and listed on its own, the rest of the pack still loads

MIDI LOOKUP: (song (midi_file ...)) is relative to the pack root (the folder holding songs/), then the dta's own folder,
then (song (name ...)) + .mid, then the first .mid in songs/<shortname>/

Additions for the tracker version rb3con_parser: checksums of the .mid, container = 'rbdta', failed songs' metadata
"""

import hashlib
import pathlib

from d_level.library.fretwork.functions import library_walk
from d_level.library.fretwork.parsers import dta, ini_parser, mid_parser, pool

CONTAINER = 'rbdta'
DTA_FILENAME = 'songs.dta'
PACK_FOLDER = 'songs'


class DtaPackError(ValueError):
    """Raised for a song whose chart can't be located or read."""


# songs.dta inside a folder named songs (any case) - the extracted CON layout
def is_rb_pack_dta(dirpath, name):
    return name.lower() == DTA_FILENAME and pathlib.Path(dirpath).name.lower() == PACK_FOLDER


def _roots(dta_path):
    return [dta_path.parent.parent, dta_path.parent]


def _resolve_midi(roots, song_id, song_block):
    name = dta.find_text(song_block, 'name')
    rels = [r for r in (dta.find_text(song_block, 'midi_file'), name and name + '.mid') if r]
    for root in roots:
        for rel in rels:
            found = library_walk.find_ci(root, rel)
            if found is not None:
                return found
    folder = library_walk.find_ci(roots[-1], song_id, want_dir=True)
    if folder is not None:
        mids = sorted(p for p in folder.iterdir() if p.is_file() and p.suffix.lower() == '.mid')
        if mids:
            return mids[0]
    return None


def _meta_row(song_entry, song_path):
    pairs = dta.song_pairs(song_entry)
    pairs.setdefault('name', song_path.rsplit('::', 1)[-1])
    return ini_parser.ini_metadata_from_pairs(pairs, song_path)


# one song entry -> (songs, song_errors, failed), the same shape rb3con_songs gives per package
def dta_song(dta_path, song_id, song_entry):
    dta_path = pathlib.Path(dta_path)
    song_path = f"{dta_path}::{song_id}"
    meta_row = _meta_row(song_entry, song_path)

    midi = _resolve_midi(_roots(dta_path), song_id, dta.find(song_entry, 'song') or [])
    if midi is None:
        raise DtaPackError(f"{song_path}: no .mid found for this song (checked midi_file, song name, songs/{song_id}/)")

    data = midi.read_bytes()
    note_stream = mid_parser.mid_notes_from_bytes(data, song_path, warn_label=f"{song_path}!{midi.name}")
    note_stream['checksums'] = {'notes.mid': hashlib.md5(data).hexdigest(), 'sha1:notes.mid': hashlib.sha1(data).hexdigest()}
    note_stream['container'] = CONTAINER
    return meta_row, note_stream


# songs.dta -> (tasks, errors): one (dta_path, song_id, entry) per song definition
def pack_tasks(dta_path):
    dta_path = pathlib.Path(dta_path).resolve()
    text = dta_path.read_bytes().decode('latin1')
    tasks, errors, seen = [], [], set()
    for entry in dta.song_entries(dta.parse(text)):
        song_id = entry[0]
        if dta.find(entry, 'song') is None:
            continue
        if song_id in seen:
            errors.append((f"{dta_path}::{song_id}", 'DuplicateSongId',
                           "shortname defined more than once in this songs.dta - first definition used"))
            continue
        seen.add(song_id)
        tasks.append((str(dta_path), song_id, entry))
    if not tasks:
        raise DtaPackError(f"{dta_path}: no song definitions found")
    return tasks, errors


def _dta_song_worker(task):
    dta_path, song_id, entry = task
    song_path = f"{dta_path}::{song_id}"
    try:
        return dta_song(*task), None
    except Exception as exc:
        try:
            meta = _meta_row(entry, song_path)
        except Exception:
            meta = None
        return None, (pool.error_row(song_path, exc), meta)


# songs.dta files -> (ini_rows, note_index, failed_songs, failed_packages), as rb3con_loop
def dta_loop(files, errors=None, max_workers=None):
    errors = errors if errors is not None else []
    tasks, failed_packages = [], []
    for file in files:
        try:
            pack, pack_errors = pack_tasks(file)
            tasks.extend(pack)
            errors.extend(pack_errors)
        except Exception as exc:
            errors.append(pool.error_row(file, exc))
            failed_packages.append(str(pathlib.Path(file).resolve()))

    ini_rows, note_index, failed_songs = {}, {}, {}
    for task, (result, error) in zip(tasks, pool.run_parallel(_dta_song_worker, tasks, "Parsing songs.dta", "song", max_workers)):
        if result is None:
            row, meta = error
            errors.append(row)
            if meta is not None:
                failed_songs[meta['SongPath']] = meta
            continue
        meta_row, note_stream = result
        errors.extend(note_stream.pop('warnings', []))
        ini_rows[meta_row['SongPath']] = meta_row
        note_index[meta_row['SongPath']] = note_stream
    return ini_rows, note_index, failed_songs, failed_packages