"""
INI_PARSER: song.ini metadata: name, artist, charter, lead guitar diff, and release icon tag
plus the song.ini scoring settings (ScoreSettings), compared across copies of the same chart by the library table
"""

import pathlib
import re

import tqdm

from d_level.library.fretwork.functions import instruments
from d_level.library.fretwork.parsers import pool, text_decode

BASE_DIR = pathlib.Path(__file__).resolve().parent.parent
SOURCES_DIR = BASE_DIR / "sources"

SOURCE_FILES = [
    "gh.txt",          # Guitar Hero officials
    "rb.txt",          # Rock Band officials
    "sources.txt",     # Clone Hero community icons list
]

# song.ini settings that change a chart's score, as written in song.ini (None when absent)
SCORE_SETTING_KEYS = ("sustain_cutoff_threshold", "multiplier_note", "hopo_frequency")

_RELEASE_SOURCES = None

def load_sources(path):
    table = {}
    with open(path, encoding='utf-8', errors='replace') as data:
        for line in data:
            line = line.strip()
            if ' = ' in line:
                key, value = line.split(' = ', 1)
                table[key] = value
    return table


def release_sources():
    global _RELEASE_SOURCES
    if _RELEASE_SOURCES is None:
        _RELEASE_SOURCES = []
        for filename in SOURCE_FILES:
            path = SOURCES_DIR / filename
            if path.exists():
                _RELEASE_SOURCES.append(load_sources(path))
            else:
                print(f"  [warn] source table missing, Release will be incomplete: {path}")
    return _RELEASE_SOURCES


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
    icon = ini.get('icon', '')

    difficulties = {
        instrument_key: ini.get(diff_tag)
        for instrument_key, diff_tag in instruments.DIFF_TAGS.items()
    }

    release = next((source[icon] for source in release_sources() if icon in source), "Custom")

    return {
        'SongPath': song_path,
        'Name': name,
        'Artist': artist,
        'Charter': charter,
        'Difficulty': difficulties,
        'Release': release,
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