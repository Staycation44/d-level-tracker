"""
BUILD: parses every song in the song folders into a cache for library build

Lead guitar is extracted at every level (Easy, Medium, Hard, Expert) / no other part is read
The song folders are walked once, following symlinked / junctioned folders (each real folder once) and matching song.ini / notes.* names case-insensitively
Dotfiles (.DS_Store, ._ AppleDouble copies) are skipped

A folder with both notes.mid and notes.chart uses the midi, with the chart as a fallback if the midi can't be parsed
.sng containers are unpacked in memory / .yargsong (encrypted) is counted but not read
Rock Band songs (YARG only, Clone Hero doesn't load them):
- RB3 CON packages (rb3con_parser): found by STFS magic
- extracted CONs/PKGs (dta_parser): a songs.dta in a folder named songs, with a folder + .mid/mid.edat per song
- update / upgrade midis (rb_mods): songs_updates and songs_upgrades folders anywhere in the song folders, 
  and songs_upgrades inside CONs, laid over the songs they name before they're read

Additions to each cached song:
- checksums (MD5 for Clone Hero, 'sha1:'-prefixed SHA-1 for YARG)
- container ('rb3con' / 'rbdta' for Rock Band songs, None for song folders and .sng),
- Rock Band songs: SongId in meta (the numeric song_id RB3 keys scores on), rb_mods (['update', 'upgrade'] laid over)
- chart_settings (resolution and the song.ini sustain cutoff), timing,
- per lead guitar level the score data (ticks, sustains, Star Power, solos, Big Rock Endings)
- other_sp: YARG's unison check

Songs that failed to parse are listed as 'unparsed' with their checksums, since they may still play
"""

import concurrent.futures
import csv
import functools
import hashlib
import os
import pathlib

import tqdm

from d_level.library.fretwork.functions import duplicates, instruments, library_walk
from d_level.library.fretwork.parsers import (
    chart_parser,
    ini_parser,
    dta_parser,
    mid_parser,
    pool,
    rb3con_parser,
    rb_mods,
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

# the extensions sniffed for a CON package's STFS magic
CON_EXTS = ('',)

# threads hashing the notes files
HASH_WORKERS = 8

WARNING_KINDS = frozenset({
    'InvalidTempo', 'InvalidResolution', 'InvalidEvent',   # bad values skipped, defaults used
    'MultipleChart', 'ChartFallback',                      # which notes file was used
    'MidiRepaired', 'LegacyStarPower',                     # read, with a note on how
})

# folder -> its resolved path, each folder resolved once per build
@functools.lru_cache(maxsize=None)
def _resolved_dir(folder):
    return str(pathlib.Path(folder).resolve())

# notes file -> its song folder, resolved
def _folder(notes_file):
    return _resolved_dir(str(pathlib.Path(notes_file).parent))

# 'found_at' maps each song folder / container file
def scan_library(roots):
    ini_files, chart_files, mid_files, sng_files, rb3con_files, dta_files = [], [], [], [], [], []
    update_dirs, upgrade_dirs = [], []
    unsupported = {ext: 0 for ext in UNSUPPORTED_EXTS}
    ini_dirs, note_dirs = set(), set()
    found_at = {}

    def found(path):
        found_at.setdefault(str(pathlib.Path(path).resolve()), str(path))

    # the bar counts folders, so a big library shows it's moving
    walk = tqdm.tqdm(library_walk.walk_library(roots), desc="Scanning library", unit=" folders", leave=False,
                     disable=None)
    for dirpath, _dirnames, filenames in walk:
        if rb_mods.is_updates_dir(dirpath, filenames):
            update_dirs.append(pathlib.Path(dirpath))
        elif rb_mods.is_upgrades_dir(dirpath, filenames):
            upgrade_dirs.append(pathlib.Path(dirpath))
        for name in filenames:
            if name.startswith('.'):        # .DS_Store, ._ AppleDouble copies: never a song file
                continue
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
                found(dta_files[-1])
            elif rb3con_parser.is_rb3con_filename(name):
                rb3con_files.append(pathlib.Path(dirpath, name))
                found(rb3con_files[-1])
            else:
                ext = os.path.splitext(name)[1].lower()
                if ext in SNG_EXTS:
                    sng_files.append(pathlib.Path(dirpath, name))
                    found(sng_files[-1])
                elif ext in unsupported:
                    unsupported[ext] += 1
                elif ext in CON_EXTS and rb3con_parser.sniff_rb3con(os.path.join(dirpath, name)):
                    rb3con_files.append(pathlib.Path(dirpath, name))
                    found(rb3con_files[-1])

    song_dirs = ini_dirs | note_dirs
    for dirpath in tqdm.tqdm(song_dirs, total=len(song_dirs), desc="Resolving song folders", unit=" folders",
                             leave=False, disable=None):
        # resolved once here and cached
        found_at.setdefault(_resolved_dir(str(pathlib.Path(dirpath))), str(dirpath))

    return {
        'ini': ini_files,
        'chart': chart_files,
        'mid': mid_files,
        'sng': sng_files,
        'rb3con': rb3con_files,
        'dta': dta_files,
        'updates': update_dirs,
        'upgrades': upgrade_dirs,
        'no_ini_folders': len(note_dirs - ini_dirs),
        'unsupported': unsupported,
        'found_at': found_at,
    }

# song_path
def found_at_for(scan, song_path):
    return scan['found_at'].get(str(song_path).split('::', 1)[0], str(song_path))


def build_note_index(scan, errors):
    mid_streams = mid_parser.mid_loop(scan['mid'], errors)

    # keyed the same way the parsers key song_path
    mid_dirs = {_folder(f) for f in scan['mid']}
    charts_to_parse = []
    for chart_file in scan['chart']:
        folder = _folder(chart_file)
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


# one notes file -> ((MD5, SHA-1), None), or (None, the error reading it)
def _hash_notes(notes_file):
    try:
        data = pathlib.Path(notes_file).read_bytes()
    except OSError as exc:
        return None, exc
    return (hashlib.md5(data).hexdigest(), hashlib.sha1(data).hexdigest()), None


def notes_checksums(scan, errors=None):
    files = [(kind, notes_file) for kind in ('mid', 'chart') for notes_file in scan[kind]]
    checksums = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=HASH_WORKERS) as threads:
        results = threads.map(_hash_notes, [notes_file for _kind, notes_file in files])
        for (kind, notes_file), (sums, exc) in zip(files, tqdm.tqdm(results, total=len(files), desc="Hashing notes",
                                                                    unit="file", leave=False)):
            if exc is not None:
                if errors is not None:
                    errors.append((str(notes_file), 'ChecksumError', str(exc) or repr(exc)))
                continue
            folder = _folder(notes_file)
            # MD5 for CH / SHA1 for YARG
            checksums.setdefault(folder, {})[f'notes.{kind}'] = sums[0]
            checksums[folder][f'sha1:notes.{kind}'] = sums[1]
    return checksums


def _meta(row):
    meta = {k: row[k] for k in META_KEYS} | {'Difficulty': row['Difficulty']}
    if row.get('SongId') is not None:
        meta['SongId'] = row['SongId']
    return meta


# the Rock Band overlays before any song is read -> (mods {shortname: Mods}, mods by CON, CON packages to parse)
# a CON with packed upgrades and no songs.dta is an upgrade pack, not a song package
def rb_overlays(scan, errors):
    index = rb3con_parser.con_index_loop(scan['rb3con']) if scan['rb3con'] else {}
    con_upgrades = {con: found['upgrades'] for con, found in index.items() if found and found['upgrades']}
    mods, _errors = rb_mods.collect(scan['updates'], scan['upgrades'], con_upgrades, errors)
    by_file, packages = {}, []
    for con in scan['rb3con']:
        found = index.get(str(pathlib.Path(con).resolve()))
        if found is not None and found['songs'] is None and found['upgrades']:
            continue
        packages.append(con)
        if found is not None and found['songs']:
            mine = {name: mods[name] for name in found['songs'] if name in mods}
            if mine:
                by_file[str(pathlib.Path(con).resolve())] = mine
    return mods, by_file, packages


def _settings(row):
    return dict((row or {}).get('ScoreSettings') or {})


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


# errors -> (failures, warnings): a notes.mid error is a warning when the song's chart fallback read it
def split_errors(errors):
    fell_back = {error_song_key(label) for label, kind, _message in errors if kind == 'ChartFallback'}
    failures, warnings = [], []
    for row in errors:
        recovered = (error_song_key(row[0]) in fell_back
                     and str(row[0]).lower().rsplit('!', 1)[-1].endswith(_MID_NAME))
        (warnings if is_warning(row) or recovered else failures).append(row)
    return failures, warnings


# -----------
# duplicates
# -----------

def _kind(path, record=None):
    return "pack" if (record or {}).get('container') else duplicates.kind_of(path)


def _copy_record(scan, path, checksums, settings, kind):
    return {'path': path, 'found_at': found_at_for(scan, path), 'kind': kind,
            'checksums': dict(checksums or {}), 'settings': dict(settings or {})}


# pass 1 - song folders, before parsing
def skip_duplicate_folders(scan, ini_rows, errors):
    checksums = notes_checksums(scan, errors)
    files_by_folder = {}
    for notes_file in scan['mid'] + scan['chart']:
        files_by_folder.setdefault(_folder(notes_file), []).append(notes_file)

    candidates = []
    for folder, files in files_by_folder.items():
        if folder not in ini_rows:
            continue  # no song.ini: not a song
        notes = duplicates.game_notes_file(files)
        sha1 = checksums.get(folder, {}).get(duplicates.sha1_key(pathlib.PurePath(str(notes)).name)) if notes else ""
        candidates.append(duplicates.Candidate(folder, sha1 or "", "folder"))

    groups = duplicates.group(candidates)
    dropped = duplicates.skipped(groups)
    copies = {kept: [_copy_record(scan, other, checksums.get(other), _settings(ini_rows.get(other)), "folder")
                     for other in others]
              for kept, others in groups.items()}

    def keep(notes_file):
        return _folder(notes_file) not in dropped

    scan['mid'] = [f for f in scan['mid'] if keep(f)]
    scan['chart'] = [f for f in scan['chart'] if keep(f)]
    return {folder: sums for folder, sums in checksums.items() if folder not in dropped}, copies


# a parsed song's key: SHA-1 of the notes file
def song_key(song):
    checksums = song.get('checksums') or {}
    name = 'notes.chart' if song.get('source_format') == 'chart' else 'notes.mid'
    return checksums.get(duplicates.sha1_key(name), "")


# an unparsed song's key: its midi's SHA-1, else chart's
def unparsed_key(record):
    checksums = record.get('checksums') or {}
    return checksums.get('sha1:notes.mid') or checksums.get('sha1:notes.chart') or ""


# pass 2 - every song and unparsed song
def skip_duplicate_songs(scan, songs, unparsed, copies):
    candidates = [duplicates.Candidate(path, song_key(song), _kind(path, song)) for path, song in songs.items()]
    candidates += [duplicates.Candidate(path, unparsed_key(rec), _kind(path, rec), parsed=False)
                   for path, rec in unparsed.items()]
    groups = duplicates.group(candidates)
    for kept, others in groups.items():
        for other in others:
            record = songs.pop(other, None) or unparsed.pop(other)
            copies.setdefault(kept, []).append(_copy_record(scan, other, record.get('checksums'),
                                                            record.get('settings'), _kind(other, record)))
            copies[kept].extend(copies.pop(other, []))
    return len(duplicates.skipped(groups))


# ------
# build
# ------

# every parser loop in the build shares one process pool
def build_cache(roots, errors_path=None):
    with pool.shared() as executor:
        # start the worker processes now
        for _ in range(os.cpu_count() or 1):
            executor.submit(int)
        return _build_cache(roots, errors_path)


def _build_cache(roots, errors_path=None):
    _resolved_dir.cache_clear()     # folders may have moved since the last build in this process
    roots = library_walk.library_roots(roots)
    missing = [root for root in roots if not root.is_dir()]
    if missing:
        raise ValueError(f"Song folder not found: {missing[0]}")
    if not roots:
        raise ValueError("No song folders to read")

    errors = []

    print(f"\nBuilding the song cache for {', '.join(str(r) for r in roots)}")

    scan = scan_library(roots)

    ini_rows = ini_parser.ini_loop(scan['ini'], errors)
    folder_ini_count = len(ini_rows)

    # duplicates, pass 1: folders holding the same notes file
    folder_checksums, copies = skip_duplicate_folders(scan, ini_rows, errors)
    dropped_folders = sum(len(c) for c in copies.values())

    sng_ini_rows, sng_note_streams = sng_parser.sng_loop(
        scan['sng'], errors)
    ini_rows.update(sng_ini_rows)

    mods, mods_by_con, con_packages = rb_overlays(scan, errors)
    rb3con_rows, rb3con_streams, rb3con_failed, rb3con_bad = rb3con_parser.rb3con_loop(con_packages, errors,
                                                                                    mods_by_file=mods_by_con)
    dta_rows, dta_streams, dta_failed, dta_bad = dta_parser.dta_loop(scan['dta'], errors, mods=mods)
    ini_rows.update(rb3con_rows)
    ini_rows.update(dta_rows)

    if not ini_rows:
        raise ValueError(f"No parseable song files found in {', '.join(str(r) for r in roots)}")

    note_index = build_note_index(scan, errors)
    note_index.update(sng_note_streams)
    note_index.update(rb3con_streams)
    note_index.update(dta_streams)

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
                    'settings': _settings(ini_row),
                }
            continue

        songs[song_path] = {
            'song_path': song_path,
            'meta': _meta(ini_row),
            'source_format': stream['source_format'],
            'container': stream.get('container'),
            'instruments': stream['instruments'],
            'checksums': stream.get('checksums') or folder_checksums.get(song_path, {}),
            'chart_settings': stream.get('chart_settings'),
            'timing': stream.get('timing'),
            'other_sp': stream.get('other_sp') or [],
            'settings': _settings(ini_row),
        }
        if stream.get('rb_mods'):
            songs[song_path]['rb_mods'] = stream['rb_mods']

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
            'settings': _settings(meta_row),
        }

    # Rock Band songs that failed inside a package that opened, or packages that couldn't be read at all
    for container, failed in ((rb3con_parser.CONTAINER, rb3con_failed), (dta_parser.CONTAINER, dta_failed)):
        for song_path, meta_row in failed.items():
            if song_path not in songs:
                unparsed[song_path] = {'song_path': song_path, 'meta': _meta(meta_row), 'checksums': {},
                                       'container': container, 'errors': errors_by_song.get(song_path, []),
                                       'settings': _settings(meta_row)}
    for package in rb3con_bad:
        meta_row, checksums = rb3con_parser.rb3con_unparsed(package)
        if meta_row is not None:
            unparsed[package] = {'song_path': package, 'meta': _meta(meta_row), 'checksums': checksums,
                                 'container': rb3con_parser.CONTAINER,
                                 'errors': errors_by_song.get(error_song_key(package), []),
                                 'settings': _settings(meta_row)}
    for package in dta_bad:
        unparsed[package] = {'song_path': package,
                             'meta': {'Name': str(pathlib.Path(package).parent.parent.name), 'Artist': 'unk',
                                      'Charter': 'unk', 'Release': 'Custom', 'Difficulty': {}},
                             'checksums': {}, 'container': dta_parser.CONTAINER,
                             'errors': errors_by_song.get(error_song_key(package), []), 'settings': {}}

    # duplicates, pass 2
    dropped_songs = skip_duplicate_songs(scan, songs, unparsed, copies)
    for records in (songs, unparsed):
        for song_path, record in records.items():
            record['found_at'] = found_at_for(scan, song_path)
            record['copies'] = copies.get(song_path, [])

    for song in songs.values():
        for instrument_key, levels in song['instruments'].items():
            for level_key in levels:
                instrument_counts[instrument_key][level_key] += 1

    duplicate_count = dropped_folders + dropped_songs
    built = {'songs': songs, 'unparsed': unparsed, 'duplicates': duplicate_count}

    failures, warnings = split_errors(errors)

    print("\nSong cache complete:")
    print(f"    Song.ini count        {folder_ini_count}")
    if scan['sng']:
        print(f"    .sng count            {len(scan['sng'])}")
    if scan['rb3con']:
        print(f"    rb3con count          {len(scan['rb3con'])} ({len(rb3con_rows)} songs)")
    if scan['dta']:
        print(f"    songs.dta count       {len(scan['dta'])} ({len(dta_rows)} songs)")
    if mods:
        merged = [song.get('rb_mods') or [] for song in songs.values()]
        print(f"    RB updates applied    {sum('update' in m for m in merged)}"
              f" ({len(scan['updates'])} songs_updates folder{'s' if len(scan['updates']) != 1 else ''})")
        print(f"    RB upgrades applied   {sum('upgrade' in m for m in merged)}")
    skipped_upgrade_packs = len(scan['rb3con']) - len(con_packages)
    if skipped_upgrade_packs:
        print(f"    Upgrade-only CONs     {skipped_upgrade_packs}")
    if scan['no_ini_folders']:
        print(f"    Chart/mid, no ini     {scan['no_ini_folders']}")
    for ext, count in scan['unsupported'].items():
        if count:
            print(f"    {ext + ' (unsupported)':<22}{count}")
    print(f"    Errors (not read)     {len(failures)}")
    print(f"    Warnings (read)       {len(warnings)}")
    print(f"    Duplicates skipped    {duplicate_count}")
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