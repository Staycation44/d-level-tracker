"""
DTA_PARSER: extracted Rock Band packs -> the same metadata row / note stream shapes as a song folder (from fretwork)

An extracted CON (what YARG loads as an "unpacked" CON) is a songs.dta in a folder named songs, plus a folder per song:
    <pack>/songs/songs.dta
    <pack>/songs/<shortname>/<shortname>.mid

PS3 packages (.pkg) use the same layout, with .mid.edat
thanks to Supersonicboss1 for getting this started!

Only that layout is read: a songs.dta anywhere else (unpacked GH2 ARKs, Onyx DIY config/ folders) is skipped

One songs.dta may hold many songs, so song_path for each is f"{songs.dta path}::{shortname}" (same idea as rb3con)
A song that fails inside a pack is logged and listed on its own, the rest of the pack still loads

MIDI LOOKUP: (song (midi_file ...)) is relative to the pack root (the folder holding songs/), then the dta's own folder,
then (song (name ...)) + .mid, then the first .mid in songs/<shortname>/
Each .mid path is also tried as .mid.edat (from pkg), .mid preferred when both exist

An unencrypted .mid.edat is a plain MIDI file. An encrypted one (NPD header) can't be read and fails that song
"""

import hashlib
import pathlib

from d_level.library.fretwork.functions import library_walk
from d_level.library.fretwork.parsers import dta, ini_parser, mid_parser, pool, rb_mods

CONTAINER = 'rbdta'
DTA_FILENAME = 'songs.dta'
PACK_FOLDER = 'songs'
EDAT_SUFFIX = '.edat'
MIDI_SUFFIXES = ('.mid', '.mid' + EDAT_SUFFIX)
EDAT_MAGIC = b'NPD'


# Raised for a song whose chart can't be located or read
class DtaPackError(ValueError):
    pass

# a .mid path
def _midi_candidates(rel):
    return [rel, rel + EDAT_SUFFIX] if rel.lower().endswith('.mid') else [rel]

# .mid before .mid.edat, then by name
def _midi_sort_key(path):
    return (path.name.lower().endswith(EDAT_SUFFIX), path.name.lower())


def _read_midi_bytes(midi, song_path):
    data = midi.read_bytes()
    if data[:len(EDAT_MAGIC)] == EDAT_MAGIC:
        raise DtaPackError(f"{song_path}: {midi.name} is an encrypted EDAT (NPD header) - "
                           f"only unencrypted .mid.edat files can be read")
    return data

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
            for candidate in _midi_candidates(rel):
                found = library_walk.find_ci(root, candidate)
                if found is not None:
                    return found
    folder = library_walk.find_ci(roots[-1], song_id, want_dir=True)
    if folder is not None:
        mids = sorted((p for p in folder.iterdir() if p.is_file() and p.name.lower().endswith(MIDI_SUFFIXES)),
                      key=_midi_sort_key)
        if mids:
            return mids[0]
    return None


# the metadata row, with SongId
def _meta_row(song_entry, song_path, mods=None):
    pairs = dta.song_pairs(song_entry)
    pairs.setdefault('name', song_path.rsplit('::', 1)[-1])
    row = ini_parser.ini_metadata_from_pairs(pairs, song_path)
    row['SongId'] = (mods.song_id if mods is not None and mods.song_id else None) or dta.song_key(song_entry)
    return row

# one song entry -> (songs, song_errors, failed), the same shape rb3con_songs gives per package
def dta_song(dta_path, song_id, song_entry, mods=None):
    dta_path = pathlib.Path(dta_path)
    song_path = f"{dta_path}::{song_id}"
    meta_row = _meta_row(song_entry, song_path, mods)

    midi = _resolve_midi(_roots(dta_path), song_id, dta.find(song_entry, 'song') or [])
    if midi is None:
        raise DtaPackError(f"{song_path}: no .mid or .mid.edat found for this song (checked midi_file, song name, songs/{song_id}/)")

    data = _read_midi_bytes(midi, song_path)
    overlays = rb_mods.load(mods)
    note_stream = mid_parser.mid_notes_from_bytes(data, song_path, warn_label=f"{song_path}!{midi.name}",
                                                  overlays=overlays)
    keyed = rb_mods.keyed_bytes(data, overlays)
    note_stream['checksums'] = {'notes.mid': hashlib.md5(keyed).hexdigest(), 'sha1:notes.mid': hashlib.sha1(keyed).hexdigest()}
    note_stream['container'] = CONTAINER
    note_stream['rb_mods'] = mods.labels() if mods is not None else []
    return meta_row, note_stream

# songs.dta -> (tasks, errors): one (dta_path, song_id, entry, mods) per song definition
def pack_tasks(dta_path, mods=None):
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
        tasks.append((str(dta_path), song_id, entry, (mods or {}).get(song_id)))
    if not tasks:
        raise DtaPackError(f"{dta_path}: no song definitions found")
    return tasks, errors


def _dta_song_worker(task):
    dta_path, song_id, entry, mods = task
    song_path = f"{dta_path}::{song_id}"
    try:
        return dta_song(*task), None
    except Exception as exc:
        try:
            meta = _meta_row(entry, song_path, mods)
        except Exception:
            meta = None
        return None, (pool.error_row(song_path, exc), meta)

# songs.dta files -> (ini_rows, note_index, failed_songs, failed_packages), as rb3con_loop
def dta_loop(files, errors=None, max_workers=None, mods=None):
    errors = errors if errors is not None else []
    tasks, failed_packages = [], []
    for file in files:
        try:
            pack, pack_errors = pack_tasks(file, mods)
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