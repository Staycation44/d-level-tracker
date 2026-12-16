"""
INI_PARSER: song.ini metadata: name, artist, charter, lead guitar diff, and release icon tag
plus the song.ini scoring settings (ScoreSettings), compared across copies of the same chart by the library table
"""

import pathlib
import re

import tqdm

from d_level.library.fretwork.functions import instruments
from d_level.library.fretwork.parsers import pool, text_decode

# song.ini settings that change a chart's score, as written in song.ini (None when absent)
SCORE_SETTING_KEYS = ("sustain_cutoff_threshold", "multiplier_note", "hopo_frequency")

DETAG = re.compile(r"<.*?>")


def parse_ini(file):
    ini = {}
    for line in text_decode.read_text(file).splitlines():
        line = line.strip()
        if not line or line[0] in ';#[':
            continue
        if '=' not in line:
            continue
        key, value = line.split('=', 1)
        ini[key.strip().lower()] = value.strip()
    return ini


def ini_metadata_from_pairs(ini, song_path):
    if not ini:
        raise ValueError(f"No key = value metadata found for {song_path}")

    name = DETAG.sub("", ini.get('name', 'unk'))
    artist = DETAG.sub("", ini.get('artist', 'unk'))
    charter = DETAG.sub("", ini.get('charter', 'unk'))

    difficulties = {
        instrument_key: ini.get(diff_tag)
        for instrument_key, diff_tag in instruments.DIFF_TAGS.items()
    }

    return {
        'SongPath': song_path,
        'Name': name,
        'Artist': artist,
        'Charter': charter,
        'Difficulty': difficulties,
        'Icon': ini.get('icon', ''),
        'ScoreSettings': {key: ini.get(key) for key in SCORE_SETTING_KEYS},
    }


def sibling_ini(notes_path):
    folder = pathlib.Path(notes_path).parent
    ini_path = next((p for p in folder.iterdir() if p.name.lower() == 'song.ini' and p.is_file()), None)
    if ini_path is None:
        return {}
    try:
        return parse_ini(ini_path)
    except Exception:
        return {}


def ini_metadata(file):
    ini = parse_ini(file)
    song_path = str(file.parent.resolve())
    return ini_metadata_from_pairs(ini, song_path)


def ini_loop(files, errors=None):
    ini_out = {}
    for file in tqdm.tqdm(files, desc="Reading song.ini", unit="file", leave=False, disable=None):
        try:
            row = ini_metadata(file)
            ini_out[row['SongPath']] = row
        except Exception as exc:
            if errors is not None:
                errors.append(pool.error_row(file, exc))

    return ini_out