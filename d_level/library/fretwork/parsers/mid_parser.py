"""
MID_PARSER: notes.mid -> lead guitar note streams, per level (the same shape as chart_parser)

Each five-fret level is a pitch block in one track (lane N at base + N, open at base - 1 with ENHANCED_OPENS)
Force markers (base + 5, base + 6) and tap phrases are ignored

Phase Shift SysEx open phrases turn every note inside them into an open note as YARG.Core and Moonscraper read them

Sustains from note on / off, Star Power (116), solos (103) + Big Rock Endings (120) all read as YARG.Core reads them
Clone Hero has no Big Rock Endings, so only YARG's scoring reads them. A BRE counts with or without a coda event.

A track with 103 but no 116 gets a LegacyStarPower warning

A file mido can't read, or would misread (running status straight after a SysEx)
is rewritten by mid_repair.py and read again, with a MidiRepaired warning

Only lead guitar (PART GUITAR / T1 GEMS) is read, plus other parts' Star Power (116) for YARG's unison check
A file with other parts but no lead guitar gives a song with no instruments

Rock Band update / upgrade MIDIslaid over a song's MIDI before it's read when present
"""

import io
import pathlib

import mido

from d_level.library.fretwork.functions import instruments
from d_level.library.fretwork.parsers import (
    ini_parser,
    mid_repair,
    pool,
    score_data,
    timing,
)

LANE_PITCH_TO_INFO = {
    base + lane: (level_key, lane)
    for level_key, base in instruments.MID_PITCH_BASE.items()
    for lane in range(5)
}

OPEN_PITCH_TO_LEVEL = {
    base - 1: level_key
    for level_key, base in instruments.MID_PITCH_BASE.items()
}

ENH_OPEN = 'ENHANCED_OPENS'

STAR_POWER_PITCH = 116
SOLO_PITCH = 103
BIG_ROCK_ENDING_PITCH = 120

PS_HEADER = (0x50, 0x53, 0x00, 0x00)
PS_DIFFICULTY_TO_LEVEL = {0: 'easy', 1: 'medium', 2: 'hard', 3: 'expert'}
PS_OPEN = 0x01
PS_LENGTH = 7
PS_START, PS_END = 0x01, 0x00
PS_ALL = 0xFF


def _mid_tempos(mid):
    tempos = {}
    dropped = []

    for track in mid.tracks:
        abs_tick = 0
        for msg in track:
            abs_tick += msg.time
            if msg.type == 'set_tempo':
                if msg.tempo > 0:
                    tempos[abs_tick] = 60_000_000 / msg.tempo  # last writer wins on tie
                else:
                    dropped.append((abs_tick, 0.0))

    return tempos, dropped


def _ps_phrase_event(data, abs_tick, kind, since, spans):
    if len(data) != PS_LENGTH or tuple(data[:4]) != PS_HEADER or data[5] != kind:
        return
    difficulty = PS_ALL if data[4] == 0x7F else data[4]
    if data[6] == PS_START:
        since.setdefault(difficulty, abs_tick)
    elif data[6] == PS_END and difficulty in since:
        spans.append((difficulty, since.pop(difficulty), abs_tick))

# levels sysex opens apply to
def _ps_levels(difficulty):
    if difficulty == PS_ALL:
        return instruments.LEVEL_KEYS
    return [PS_DIFFICULTY_TO_LEVEL[difficulty]] if difficulty in PS_DIFFICULTY_TO_LEVEL else []


def _ps_level_spans(spans):
    out = {level_key: [] for level_key in instruments.LEVEL_KEYS}
    for difficulty, start, end in spans:
        for level_key in _ps_levels(difficulty):
            out[level_key].append((start, end))
    return out

# open phrase range
def _ps_open_ranges(open_spans):
    return _ps_level_spans((difficulty, start, end - 1 if end > start else end)
                           for difficulty, start, end in open_spans)

# a track's Star Power phrases (pitch 116)
def _track_star_power(track):
    events, abs_tick = [], 0
    for msg in track:
        abs_tick += msg.time
        if msg.type in ('note_on', 'note_off') and msg.note == STAR_POWER_PITCH:
            events.append((abs_tick, msg.type == 'note_on' and msg.velocity > 0))
    return score_data.marker_spans(events)


# the other parts' Star Power, for YARG unison
def other_star_power(track_map):
    found = []
    for names in instruments.UNISON_MID_TRACKS:
        track = next((track_map[name] for name in names if name in track_map), None)
        if track is not None:
            found.append(_track_star_power(track))
    return score_data.other_star_power(found)


def _extract_track(track, instrument_key, to_ms_array, warn=None):
    allow_opens = instruments.SUPPORTS_OPEN_NOTES[instrument_key]
    enhanced_opens = False

    masks_by_tick = {level_key: {} for level_key in instruments.LEVEL_KEYS}
    pending_opens = []
    marker_events = {}
    lengths = {level_key: {} for level_key in instruments.LEVEL_KEYS}
    open_lengths = {level_key: {} for level_key in instruments.LEVEL_KEYS}
    held = {}
    ps_open_since_raw, ps_open_raw = {}, []
    abs_tick = 0

    def close(pitch, end):
        start = held.pop(pitch)
        if pitch in LANE_PITCH_TO_INFO:
            level_key, lane = LANE_PITCH_TO_INFO[pitch]
            target, bit = lengths[level_key], lane
        else:
            level_key, bit = OPEN_PITCH_TO_LEVEL[pitch], instruments.OPEN_BIT
            target = open_lengths[level_key]
        slot = target.setdefault(start, {})
        slot[bit] = max(slot.get(bit, 0), end - start)

    for msg in track:
        abs_tick += msg.time

        if msg.type in ('note_on', 'note_off') and (msg.note in LANE_PITCH_TO_INFO or msg.note in OPEN_PITCH_TO_LEVEL):
            if msg.note in held:
                close(msg.note, abs_tick)
            if msg.type == 'note_on' and msg.velocity > 0:
                held[msg.note] = abs_tick

        if msg.type == 'note_on' and msg.velocity > 0:
            lane_info = LANE_PITCH_TO_INFO.get(msg.note)

            if lane_info is not None:
                level_key, lane = lane_info
                level_masks = masks_by_tick[level_key]
                level_masks[abs_tick] = level_masks.get(abs_tick, 0) | (1 << lane)

            elif allow_opens and msg.note in OPEN_PITCH_TO_LEVEL:
                pending_opens.append((abs_tick, OPEN_PITCH_TO_LEVEL[msg.note]))

        elif msg.type == 'text' and ENH_OPEN in msg.text.upper():
            enhanced_opens = True

        if msg.type in ('note_on', 'note_off') and msg.note in (STAR_POWER_PITCH, SOLO_PITCH, BIG_ROCK_ENDING_PITCH):
            marker_events.setdefault(msg.note, []).append((abs_tick, msg.type == 'note_on' and msg.velocity > 0))
        if msg.type == 'sysex' and allow_opens:
            _ps_phrase_event(msg.data, abs_tick, PS_OPEN, ps_open_since_raw, ps_open_raw)

    for pitch in list(held):
        close(pitch, held[pitch])

    if allow_opens and enhanced_opens:
        for open_tick, level_key in pending_opens:
            level_masks = masks_by_tick[level_key]
            level_masks[open_tick] = level_masks.get(open_tick, 0) | (1 << instruments.OPEN_BIT)
        for level_key, by_tick in open_lengths.items():
            for tick, slot in by_tick.items():
                lengths[level_key].setdefault(tick, {}).update(slot)

    star_power = score_data.marker_spans(marker_events.get(STAR_POWER_PITCH, []))
    solos = score_data.marker_spans(marker_events.get(SOLO_PITCH, []))
    big_rock_ending = score_data.marker_spans(marker_events.get(BIG_ROCK_ENDING_PITCH, []))
    if solos and not star_power and warn is not None:
        warn('LegacyStarPower', f"{instrument_key} has pitch 103 phrases but no 116 - 103 may be Star Power here")

    if allow_opens and ps_open_raw:
        open_mask = 1 << instruments.OPEN_BIT
        for level_key, ranges in _ps_open_ranges(ps_open_raw).items():
            level_masks = masks_by_tick[level_key]
            for tick, mask in level_masks.items():
                if mask != open_mask and any(first <= tick <= last for first, last in ranges):
                    level_masks[tick] = open_mask
                    slot = lengths[level_key].get(tick)
                    if slot:
                        lengths[level_key][tick] = {instruments.OPEN_BIT: max(slot.values())}

    levels_out = {}
    for level_key, level_masks in masks_by_tick.items():
        if not level_masks:
            continue
        entry = {'notes': timing.masks_to_stream(level_masks, to_ms_array)}
        level_lengths = {tick: {bit: length for bit, length in lengths[level_key].get(tick, {}).items()
                                if level_masks[tick] >> bit & 1}
                         for tick in level_masks}
        entry.update(score_data.level_additions(level_lengths, star_power, solos, big_rock_ending))
        levels_out[level_key] = entry
    return levels_out or None


def mid_notes(mid_source):
    song_path = str(pathlib.Path(mid_source).parent.resolve())
    return mid_notes_from_bytes(pathlib.Path(mid_source).read_bytes(), song_path, warn_label=str(mid_source),
                                ini=ini_parser.sibling_ini(mid_source))


def _read_midi(data):
    if mid_repair.sysex_carries(data):
        fixed, repaired = mid_repair.repair(data)
        return mido.MidiFile(file=io.BytesIO(fixed), clip=True), repaired
    try:
        return mido.MidiFile(file=io.BytesIO(data), clip=True), None
    except (EOFError, OSError, ValueError, KeyError, IndexError) as exc:
        try:
            fixed, repaired = mid_repair.repair(data)
            return mido.MidiFile(file=io.BytesIO(fixed), clip=True), repaired
        except Exception:
            if type(exc) not in (EOFError, OSError):
                raise exc
            raise type(exc)(
                f"{len(data)}-byte file - corrupt or truncated midi ({type(exc).__name__} from mido)"
            ) from exc


# overlay tracks
def merge_tracks(mid, overlay):
    for track in overlay.tracks[1:]:
        name = track.name
        if not name:
            mid.tracks.append(track)
            continue
        index = next((i for i in range(1, len(mid.tracks)) if mid.tracks[i].name == name), None)
        if index is None:
            mid.tracks.append(track)
        elif name != 'VENUE':
            mid.tracks[index] = track
    return mid


def mid_notes_from_bytes(data, song_path, warn_label=None, ini=None, overlays=()):
    warn_label = warn_label if warn_label is not None else song_path
    mid, repaired = _read_midi(data)
    overlay_repairs = []
    for label, raw in overlays:
        overlay, fixed = _read_midi(raw)
        merge_tracks(mid, overlay)
        if fixed is not None:
            overlay_repairs.append(f"{label}: " + ("; ".join(fixed) or "events rewritten with explicit status bytes"))

    tick_res = mid.ticks_per_beat
    tempos, dropped = _mid_tempos(mid)
    to_ms_array, warnings = timing.converter(tempos, tick_res, warn_label, dropped)
    settings = score_data.chart_settings(tick_res, ini)

    def warn(kind, message):
        warnings.append((warn_label, kind, message))

    if repaired is not None:
        warn('MidiRepaired', "read after repair (mido can't read the file as written, or would misread it): "
             + ("; ".join(repaired) or "events rewritten with explicit status bytes"))
    if overlay_repairs:
        warn('MidiRepaired', "update / upgrade MIDI read after repair: " + " | ".join(overlay_repairs))

    track_map = {t.name.strip(): t for t in mid.tracks if t.name}

    instruments_out = {}
    for instrument_key in instruments.INSTRUMENT_KEYS:
        track = None
        for name in instruments.MID_TRACK_NAMES[instrument_key]:
            if name in track_map:
                track = track_map[name]
                break

        if track is None:
            continue

        levels = _extract_track(track, instrument_key, to_ms_array, warn)
        if levels is not None:
            instruments_out[instrument_key] = levels

    # a song with other parts but no lead guitar is still a song: it's cached with no instruments
    if not instruments_out and not any(name in track_map for name in instruments.SKIPPED_MID_TRACKS):
        cut = [note for note in (repaired or []) if 'cut off' in note or 'past the end' in note]
        if cut:
            raise EOFError(
                f"{len(data)}-byte file - truncated midi, no usable instrument track after repair "
                f"({'; '.join(cut)}). Tracks left: {list(track_map.keys())}"
            )
        raise ValueError(
            f"No recognized instrument track with usable notes found. "
            f"Available tracks: {list(track_map.keys())}"
        )

    return {
        'song_path': song_path,
        'source_format': 'mid',
        'instruments': instruments_out,
        'chart_settings': settings,
        'timing': score_data.song_timing(tick_res),
        'other_sp': other_star_power(track_map),
        'warnings': warnings,
    }


def _mid_notes_worker(file):
    try:
        return mid_notes(file), None
    except Exception as exc:
        return None, pool.error_row(file, exc)


def mid_loop(files, errors=None, max_workers=None):
    results = pool.run_parallel(_mid_notes_worker, files, "Parsing midis", "file", max_workers)
    return pool.collect_streams(results, errors)