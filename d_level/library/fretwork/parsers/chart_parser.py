"""
CHART_PARSER: notes.chart -> lead guitar note streams, per level

Five-fret levels:
one uint8 lane mask per tick (bits 0-4 GRBYO, bit 7 open) as 'notes' {'time_ms', 'lanes'}
scoring data added: 'ticks', 'sustain' (N lengths), 'sustain_lanes', 'star_power' (S 2), 'solos' (E solo / soloend)

Modifiers (N 5 forced, N 6 tap) ignored

Only lead guitar ([*Single]) is read, plus other parts' Star Power (S 2) for YARG's unison check
a file with other parts but no lead guitar gives a song with no instruments
.chart has no Big Rock Endings (YARG reads from .mid)
The song gets 'chart_settings' and 'timing'

A non-numeric tick, note, sustain or Star Power field skips that line or field, with an InvalidEvent warning
A non-numeric tempo line is skipped with an InvalidTempo warning
"""

import pathlib

from d_level.library.fretwork.functions import instruments
from d_level.library.fretwork.parsers import (
    ini_parser,
    pool,
    score_data,
    text_decode,
    timing,
)

OPEN_NOTE = 7
NOTE_TO_BIT = {0: 0, 1: 1, 2: 2, 3: 3, 4: 4, OPEN_NOTE: instruments.OPEN_BIT}

DEFAULT_RESOLUTION = 192

STAR_POWER_TYPE = 2

def _as_list(value):
    return value if isinstance(value, list) else [value]


def parse_chart_text(text):
    c_dict = {}
    c_sect = None

    for line in text.splitlines():
        line = line.strip()

        if line.startswith('[') and line.endswith(']'):
            c_sect = line[1:-1]
            c_dict[c_sect] = {}

        elif ' = ' in line and c_sect is not None:
            key, value = line.split(' = ', 1)
            key = key.strip()
            value = value.strip()

            if key in c_dict[c_sect]:
                if not isinstance(c_dict[c_sect][key], list):
                    c_dict[c_sect][key] = [c_dict[c_sect][key]]
                c_dict[c_sect][key].append(value)
            else:
                c_dict[c_sect][key] = value

    return c_dict


# -> ({tick: bpm}, [unreadable "tick = marker" lines])
def _chart_tempos(sync_track):
    tempos, dropped = {}, []
    for tick, markers in sync_track.items():
        for marker in _as_list(markers):
            if marker.startswith('B'):
                parts = marker.split()
                t = _int_or_none(tick)
                bpm = _int_or_none(parts[1]) if len(parts) > 1 else None
                if t is None or bpm is None:
                    dropped.append(f"{tick} = {marker}")
                else:
                    tempos[t] = bpm / 1000
    return tempos, dropped


def _int_or_none(text):
    try:
        return int(text)
    except ValueError:
        return None


def _extract_section(section, instrument_key, to_ms_array, invalid=None):
    allow_opens = instruments.SUPPORTS_OPEN_NOTES[instrument_key]
    invalid = invalid if invalid is not None else []

    masks_by_tick = {}
    lengths_by_tick, star_power, solo_markers = {}, [], []   # score data additions

    for tick_str, events in section.items():
        events = _as_list(events)
        tick = _int_or_none(tick_str)
        if tick is None:
            invalid.append(f"{tick_str} = {events[0]}")
            continue

        mask = 0
        lengths = {}
        for event in events:
            parts = event.split()
            if len(parts) >= 2 and parts[0] == 'N':
                n_val = _int_or_none(parts[1])
                if n_val is None:
                    invalid.append(f"{tick_str} = {event}")
                    continue
                if n_val in NOTE_TO_BIT and (allow_opens or n_val != OPEN_NOTE):
                    bit = NOTE_TO_BIT[n_val]
                    mask |= 1 << bit
                    length = _int_or_none(parts[2]) if len(parts) >= 3 else 0
                    if length is None:
                        invalid.append(f"{tick_str} = {event}")
                        length = 0
                    lengths[bit] = max(lengths.get(bit, 0), length)
            elif len(parts) >= 3 and parts[0] == 'S':
                phrase_type, phrase_len = _int_or_none(parts[1]), _int_or_none(parts[2])
                if phrase_type is None or (phrase_type == STAR_POWER_TYPE and phrase_len is None):
                    invalid.append(f"{tick_str} = {event}")
                elif phrase_type == STAR_POWER_TYPE:
                    star_power.append((tick, tick + phrase_len))
            elif len(parts) >= 2 and parts[0] == 'E' and parts[1] in ('solo', 'soloend'):
                solo_markers.append((tick, parts[1] == 'solo'))

        if mask:  # skip ticks that only carried modifiers or phrases
            masks_by_tick[tick] = mask
            lengths_by_tick[tick] = lengths

    if not masks_by_tick:
        return None
    return {'notes': timing.masks_to_stream(masks_by_tick, to_ms_array),
            **score_data.level_additions(lengths_by_tick, star_power, score_data.solo_spans(solo_markers))}


# a section's Star Power phrases (S 2 <length>)
def _section_star_power(section):
    spans = []
    for tick_str, events in section.items():
        for event in _as_list(events):
            parts = event.split()
            if len(parts) >= 3 and parts[0] == 'S' and _int_or_none(parts[1]) == STAR_POWER_TYPE:
                tick, length = _int_or_none(tick_str), _int_or_none(parts[2])
                if tick is not None and length is not None:
                    spans.append((tick, tick + length))
    return spans


# the other parts' Star Power, for YARG unison
def other_star_power(c_dict):
    found = []
    for part in instruments.UNISON_CHART_PARTS:
        section = next((c_dict[name] for name in (f'{instruments.LEVEL_DISPLAY_NAMES[lvl]}{part}'
                                                   for lvl in instruments.LEVEL_KEYS) if c_dict.get(name)), None)
        if section:
            found.append(_section_star_power(section))
    return score_data.other_star_power(found)


def _chart_resolution(song_section):
    raw = song_section.get('Resolution')
    if isinstance(raw, list):
        raw = raw[-1]  # duplicated key - last one wins, same as the ini parser
    if raw is None:
        return DEFAULT_RESOLUTION, f"no Resolution in [Song], assumed {DEFAULT_RESOLUTION}"
    try:
        res = int(float(raw.strip().strip('"')))
    except (ValueError, OverflowError):  # non-numeric, nan, inf
        res = 0
    if res <= 0:
        return DEFAULT_RESOLUTION, f"invalid Resolution {raw!r} in [Song], assumed {DEFAULT_RESOLUTION}"
    return res, None


def _chart_notes_from_dict(c_dict, song_path, warn_label=None, ini=None):
    warn_label = warn_label if warn_label is not None else song_path

    for required in ('Song', 'SyncTrack'):
        if required not in c_dict:
            raise ValueError(f"Missing required section '{required}' in {warn_label}")

    tick_res, res_warning = _chart_resolution(c_dict['Song'])
    raw_tempos, bad_tempos = _chart_tempos(c_dict['SyncTrack'])
    to_ms_array, warnings = timing.converter(raw_tempos, tick_res, warn_label)
    warnings += [(warn_label, 'InvalidTempo', f"skipped unreadable tempo line {line!r}") for line in bad_tempos]
    if res_warning:
        warnings.append((warn_label, 'InvalidResolution', res_warning))
    settings = score_data.chart_settings(tick_res, ini)

    instruments_out = {}
    for instrument_key in instruments.INSTRUMENT_KEYS:
        levels_out = {}

        for level_key in instruments.LEVEL_KEYS:
            section = None
            for section_name in instruments.CHART_SECTIONS[instrument_key][level_key]:
                section = c_dict.get(section_name)
                if section:
                    break

            if not section:
                continue  # this instrument/level combo isn't in the file

            invalid = []
            stream = _extract_section(section, instrument_key, to_ms_array, invalid)
            if invalid:
                warnings.append((warn_label, 'InvalidEvent',
                                 f"[{section_name}] {len(invalid)} line(s) with a non-numeric field "
                                 f"skipped or read as no sustain / no phrase, first: {invalid[0]!r}"))
            if stream is not None:
                levels_out[level_key] = stream

        if levels_out:
            instruments_out[instrument_key] = levels_out

    # a song with other parts but no lead guitar is still a song, cached with no instruments
    if not instruments_out and not any(c_dict.get(name) for name in instruments.SKIPPED_CHART_SECTIONS):
        raise ValueError(f"No recognized instrument section with usable notes found in {warn_label}")

    return {
        'song_path': song_path,
        'source_format': 'chart',
        'instruments': instruments_out,
        'chart_settings': settings,
        'timing': score_data.song_timing(tick_res),
        'other_sp': other_star_power(c_dict),
        'warnings': warnings,  # popped into the build errors CSV by chart_loop
    }


def chart_notes(chart_source):
    c_dict = parse_chart_text(text_decode.read_text(chart_source))
    song_path = str(pathlib.Path(chart_source).parent.resolve())
    return _chart_notes_from_dict(c_dict, song_path, warn_label=str(chart_source), ini=ini_parser.sibling_ini(chart_source))


def chart_notes_from_text(text, song_path, warn_label=None, ini=None):
    c_dict = parse_chart_text(text)
    return _chart_notes_from_dict(c_dict, song_path, warn_label=warn_label, ini=ini)


def _chart_notes_worker(file):
    try:
        return chart_notes(file), None
    except Exception as exc:
        return None, pool.error_row(file, exc)


def chart_loop(files, errors=None, max_workers=None):
    results = pool.run_parallel(_chart_notes_worker, files, "Parsing charts", "file", max_workers)
    return pool.collect_streams(results, errors)