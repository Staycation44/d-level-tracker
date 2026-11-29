"""
BUILD: parses every song under a song folder into a cache for library build

Lead guitar is extracted at every level (Easy, Medium, Hard, Expert) / no other part is read
The library is walked once, following symlinked / junctioned folders (each real folder once) and matching song.ini / notes.* names case-insensitively

A folder with both notes.mid and notes.chart uses the midi, with the chart as a fallback if the midi can't be parsed
.sng containers are unpacked in memory / .yargsong (encrypted) is counted but not read
Rock Band songs (YARG only, Clone Hero doesn't load them):
- RB3 CON packages (rb3con_parser): found by a _rb3con / .rb3con name or by their STFS magic
- extracted CONs (dta_parser): a songs.dta in a folder named songs, with a folder + .mid per song
  their songs are keyed '{package or songs.dta path}::{song id}' and carry container = 'rb3con' / 'rbdta'
  update / upgrade midis (songs_updates, songs_upgrades) aren't read, so YARG keys an updated song differently

Additions to each cached song:
- checksums (MD5 for Clone Hero, 'sha1:'-prefixed SHA-1 for YARG),
- container ('rb3con' / 'rbdta' for Rock Band songs, None for song folders and .sng),
- chart_settings (resolution and the song.ini sustain cutoff), timing,
- per lead guitar level the score data (ticks, sustains, Star Power, solos, Big Rock Endings)

Songs that failed to parse are listed as 'unparsed' with their checksums, since they may still play
"""

import csv
import hashlib
import os
import pathlib

from d_level.library.fretwork.functions import instruments, library_walk
from d_level.library.fretwork.parsers import (
    chart_parser,
    ini_parser,
    dta_parser,
    mid_parser,
    rb3con_parser,
    sng_parser,
)

# The song.ini fields kept in the cache, aside from the lead guitar Difficulty
META_KEYS = ('Name', 'Artist', 'Charter', 'Release')

# names matched case-insensitively on every platform
_INI_NAME = "song.ini"
_CHART_NAME = "notes.chart"
_MID_NAME = "notes.mid"

# .sng (multi song container)
SNG_EXTS = ('.sng',)

# .yargsong is deliberately left out, encrypted
UNSUPPORTED_EXTS = ('.yargsong',)

WARNING_KINDS = frozenset({
    'InvalidTempo', 'InvalidResolution', 'InvalidEvent',   # bad values skipped, defaults used
    'MultipleChart', 'ChartFallback',                      # which notes file was used
    'MidiRepaired', 'LegacyStarPower',                     # read, with a note on how
})


def scan_library(search_path):
    ini_files, chart_files, mid_files, sng_files, rb3con_files, dta_files = [], [], [], [], [], []
    unsupported = {ext: 0 for ext in UNSUPPORTED_EXTS}
    ini_dirs, note_dirs = set(), set()

    for dirpath, _dirnames, filenames in library_walk.walk_library(search_path):
        for name in filenames:
            key = name.lower()
            if key == _INI_NAME:
                ini_files.append(pathlib.Path(dirpath, name))
                ini_dirs.add(dirpath)
            elif key == _CHART_NAME:
                chart_files.append(pathlib.Path(dirpath, name))
                note_dirs.add(dirpath)
            elif key == _MID_NAME:
                mid_files.append(pathlib.Path(dirpath, name))
                note_dirs.add(dirpath)
            elif dta_parser.is_rb_pack_dta(dirpath, name):
                dta_files.append(pathlib.Path(dirpath, name))
            elif rb3con_parser.is_rb3con_filename(name):
                rb3con_files.append(pathlib.Path(dirpath, name))
            else:
                ext = os.path.splitext(name)[1].lower()
                if ext in SNG_EXTS:
                    sng_files.append(pathlib.Path(dirpath, name))
                elif ext in unsupported:
                    unsupported[ext] += 1
                elif rb3con_parser.sniff_rb3con(os.path.join(dirpath, name), ext):
                    rb3con_files.append(pathlib.Path(dirpath, name))

    return {
        'ini': ini_files,
        'chart': chart_files,
        'mid': mid_files,
        'sng': sng_files,
        'rb3con': rb3con_files,
        'dta': dta_files,
        'no_ini_folders': len(note_dirs - ini_dirs),
        'unsupported': unsupported,
    }


def build_note_index(scan, errors):
    mid_streams = mid_parser.mid_loop(scan['mid'], errors)

    # keyed the same way the parsers key song_path
    mid_dirs = {str(pathlib.Path(f).parent.resolve()) for f in scan['mid']}
    charts_to_parse = []
    for chart_file in scan['chart']:
        folder = str(pathlib.Path(chart_file).parent.resolve())
        if folder in mid_streams:
            errors.append((str(chart_file), 'MultipleChart',
                           "folder also has notes.mid - notes.mid used, notes.chart ignored"))
            continue
        charts_to_parse.append(chart_file)

    chart_streams = chart_parser.chart_loop(charts_to_parse, errors)

    # chart fallback
    for song_path in chart_streams:
        if song_path in mid_dirs:
            errors.append((song_path, 'ChartFallback',
                           "notes.mid failed to parse - using notes.chart instead"))

    note_index = {}
    note_index.update(chart_streams)
    note_index.update(mid_streams)  # never overlaps, charts next to a parsed midi are skipped above
    return note_index


def notes_checksums(scan, errors=None):
    checksums = {}
    for kind in ('mid', 'chart'):
        for notes_file in scan[kind]:
            folder = str(pathlib.Path(notes_file).parent.resolve())
            try:
                data = pathlib.Path(notes_file).read_bytes()
            except OSError as exc:
                if errors is not None:
                    errors.append((str(notes_file), 'ChecksumError', str(exc) or repr(exc)))
                continue
            # MD5 for CH / SHA1 for YARG
            checksums.setdefault(folder, {})[f'notes.{kind}'] = hashlib.md5(data).hexdigest()
            checksums[folder][f'sha1:notes.{kind}'] = hashlib.sha1(data).hexdigest()
    return checksums


def _meta(row):
    return {k: row[k] for k in META_KEYS} | {'Difficulty': row['Difficulty']}


def error_song_key(label):
    label = str(label).split('!')[0]
    if '::' in label:               # RB song: '{package or songs.dta path}::{song id}'
        return label
    path = pathlib.Path(label)
    if path.name.lower() in (_INI_NAME, _CHART_NAME, _MID_NAME):
        path = path.parent
    return str(path.resolve())


def is_warning(row):
    return row[1] in WARNING_KINDS


def build_cache(search_path, errors_path=None):
    if not pathlib.Path(search_path).is_dir():
        raise ValueError(f"Song folder not found: {search_path}")

    errors = []

    print(f"\nBuilding the song cache for {search_path}")

    scan = scan_library(search_path)

    ini_rows = ini_parser.ini_loop(scan['ini'], errors)
    folder_ini_count = len(ini_rows)

    sng_ini_rows, sng_note_streams = sng_parser.sng_loop(
        scan['sng'], errors)
    ini_rows.update(sng_ini_rows)

    rb3con_rows, rb3con_streams, rb3con_failed, rb3con_bad = rb3con_parser.rb3con_loop(scan['rb3con'], errors)
    dta_rows, dta_streams, dta_failed, dta_bad = dta_parser.dta_loop(scan['dta'], errors)
    ini_rows.update(rb3con_rows)
    ini_rows.update(dta_rows)

    if not ini_rows:
        raise ValueError(f"No parseable song files found under {search_path}")

    note_index = build_note_index(scan, errors)
    note_index.update(sng_note_streams)
    note_index.update(rb3con_streams)
    note_index.update(dta_streams)
    folder_checksums = notes_checksums(scan, errors)

    songs = {}
    instrument_counts = {
        key: {level: 0 for level in instruments.LEVEL_KEYS}
        for key in instruments.INSTRUMENT_KEYS
    }

    errors_by_song = {}
    for label, kind, message in errors:
        errors_by_song.setdefault(error_song_key(label), []).append((kind, message))
    unparsed = {}

    for song_path, ini_row in ini_rows.items():
        stream = note_index.get(song_path)
        if stream is None:
            if song_path in folder_checksums:
                unparsed[song_path] = {
                    'song_path': song_path,
                    'meta': _meta(ini_row),
                    'checksums': folder_checksums[song_path],
                    'errors': errors_by_song.get(song_path, []),
                }
            continue

        song_instruments = stream['instruments']
        for instrument_key, levels in song_instruments.items():
            for level_key in levels:
                instrument_counts[instrument_key][level_key] += 1

        songs[song_path] = {
            'song_path': song_path,
            'meta': _meta(ini_row),
            'source_format': stream['source_format'],
            'container': stream.get('container'),
            'instruments': song_instruments,
            'checksums': stream.get('checksums') or folder_checksums.get(song_path, {}),
            'chart_settings': stream.get('chart_settings'),
            'timing': stream.get('timing'),
        }

    for sng_file in scan['sng']:
        song_path = str(pathlib.Path(sng_file).resolve())
        if song_path in songs or song_path in unparsed:
            continue
        meta_row, checksums = sng_parser.sng_unparsed(sng_file)
        if not checksums:
            continue
        if meta_row is None:
            meta_row = {'Name': pathlib.Path(sng_file).stem, 'Artist': 'unk', 'Charter': 'unk',
                        'Release': 'Custom', 'Difficulty': {}}
        unparsed[song_path] = {
            'song_path': song_path,
            'meta': _meta(meta_row),
            'checksums': checksums,
            'errors': errors_by_song.get(song_path, []),
        }

    # Rock Band songs that failed inside a package that opened, or packages that couldn't be read at all
    for container, failed in ((rb3con_parser.CONTAINER, rb3con_failed), (dta_parser.CONTAINER, dta_failed)):
        for song_path, meta_row in failed.items():
            if song_path not in songs:
                unparsed[song_path] = {'song_path': song_path, 'meta': _meta(meta_row), 'checksums': {},
                                       'container': container, 'errors': errors_by_song.get(song_path, [])}
    for package in rb3con_bad:
        meta_row, checksums = rb3con_parser.rb3con_unparsed(package)
        if meta_row is not None:
            unparsed[package] = {'song_path': package, 'meta': _meta(meta_row), 'checksums': checksums,
                                 'container': rb3con_parser.CONTAINER,
                                 'errors': errors_by_song.get(error_song_key(package), [])}
    for package in dta_bad:
        unparsed[package] = {'song_path': package,
                             'meta': {'Name': str(pathlib.Path(package).parent.parent.name), 'Artist': 'unk',
                                      'Charter': 'unk', 'Release': 'Custom', 'Difficulty': {}},
                             'checksums': {}, 'container': dta_parser.CONTAINER,
                             'errors': errors_by_song.get(error_song_key(package), [])}

    built = {'songs': songs, 'unparsed': unparsed}

    failures = [row for row in errors if not is_warning(row)]
    warnings = [row for row in errors if is_warning(row)]

    print("\nSong cache complete:")
    print(f"    Song.ini count        {folder_ini_count}")
    if scan['sng']:
        print(f"    .sng count            {len(scan['sng'])}")
    if scan['rb3con']:
        print(f"    rb3con count          {len(scan['rb3con'])} ({len(rb3con_rows)} songs)")
    if scan['dta']:
        print(f"    songs.dta count       {len(scan['dta'])} ({len(dta_rows)} songs)")
    if scan['no_ini_folders']:
        print(f"    Chart/mid, no ini     {scan['no_ini_folders']}")
    for ext, count in scan['unsupported'].items():
        if count:
            print(f"    {ext + ' (unsupported)':<22}{count}")
    print(f"    Errors (not read)     {len(failures)}")
    print(f"    Warnings (read)       {len(warnings)}")
    print(f"    Cached songs          {len(songs)}")
    if unparsed:
        print(f"    Unparsed (hashed)     {len(unparsed)}")

    print("\nLead guitar charts per level:")
    print(instruments.level_matrix(instrument_counts))

    if errors and errors_path is not None:
        pathlib.Path(errors_path).parent.mkdir(parents=True, exist_ok=True)
        with open(errors_path, 'w', newline='', encoding='utf-8') as f:
            writer = csv.writer(f)
            writer.writerow(['path', 'error', 'message'])
            writer.writerows(failures + warnings)
        print(f"\nError detail: {pathlib.Path(errors_path).resolve()}")

    print()
    return built