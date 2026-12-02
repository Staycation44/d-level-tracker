"""
SCORES (Clone Hero): reading Clone Hero's score file, scoredata.bin

SCOREDATA.BIN:
Written from the file's layout, coolcarp's project described an older version of this file
All integers are little-endian

    header 4 | song count 4
    per song:  checksum 16 | score count 1 | plays 3 | score count x 16-byte blocks
    per block: instrument 2 | difficulty 1 | percent 2 | speed 2
               stars 1 | flag 4 | score 4

    instrument codes: 0 lead (the only one reported), 1 bass, 2 rhythm, 3 co-op, 4 six-fret lead, 6 drums,
                      7 keys, 8 second player (assumed from scores stored), 9 pro drums
    difficulty codes: 0 easy, 1 medium, 2 hard, 3 expert

The parser checks that:
    - the header is a format version (any value other than 41 65 34 01 is refused)
    - the file holds exactly the declared number of songs (no bytes missing or left over)
    - stars outside 0-7 or a percent above 100 (excl 356% FC) are refused

FCs are stored as 356% - converted to 100% with fc=True, so no later stage sees the sentinel
song speed is stored in percent (100% for 1x, 200% for 2x, etc)

scoresext.bin was explored, but only contains additions to v1.1 (PFC indicator and ghost meter tracking)
"""

import pathlib
import struct
import sys
import time

from d_level import score_model

KNOWN_HEADER = bytes.fromhex("41653401")
FC_SENTINEL = 356

_HEAD = struct.Struct("<4sI")         # header, song count
_SONG = struct.Struct("<16sB3s")      # checksum, score count, plays (uint24)
_BLOCK = struct.Struct("<HBHHBII")    # instrument, difficulty, percent, speed, stars, flag, score



class ScoreFormatError(ValueError):
    """scoredata.bin does not match the known layout."""


if (_HEAD.size, _SONG.size, _BLOCK.size) != (8, 20, 16):
    raise ScoreFormatError(f"struct sizes {_HEAD.size}/{_SONG.size}/{_BLOCK.size}, expected 8/20/16")


def _entry(raw, where):
    code, difficulty, pct, speed, stars, flag, score = raw
    fc = pct == FC_SENTINEL
    if not fc and pct > 100:
        raise ScoreFormatError(f"{where}: percent {pct} is above 100 and not the FC value {FC_SENTINEL}")
    if stars > 7:
        raise ScoreFormatError(f"{where}: stars {stars} outside 0-7")
    return score_model.ScoreEntry(code=code, difficulty=difficulty, percent=100 if fc else pct, fc=fc,
                      percent_raw=pct, speed=speed, stars=stars, flag=flag, score=score)


def parse_bytes(data):
    data = bytes(data)
    if len(data) < _HEAD.size:
        raise ScoreFormatError(f"file is {len(data)} bytes, shorter than its 8-byte header")
    header, count = _HEAD.unpack_from(data, 0)
    if header != KNOWN_HEADER:
        raise ScoreFormatError(
            f"unknown header {header.hex(' ')} (known: {KNOWN_HEADER.hex(' ')}); "
            "the score file format may have changed")

    pos, songs = _HEAD.size, []
    for i in range(count):
        if pos + _SONG.size > len(data):
            raise ScoreFormatError(f"song {i + 1} of {count}: file ends at byte {len(data)}, missing bytes")
        checksum, n, plays = _SONG.unpack_from(data, pos)
        pos += _SONG.size
        if pos + n * _BLOCK.size > len(data):
            raise ScoreFormatError(f"song {i + 1} of {count} ({checksum.hex()}): {n} score blocks run past the end")
        entries = tuple(
            _entry(_BLOCK.unpack_from(data, pos + k * _BLOCK.size), f"song {i + 1} ({checksum.hex()}) entry {k + 1}")
            for k in range(n)
        )
        pos += n * _BLOCK.size
        songs.append(score_model.SongScores(key=checksum.hex(), plays=int.from_bytes(plays, "little"), entries=entries))

    if pos != len(data):
        raise ScoreFormatError(f"{len(data) - pos} bytes left over after {count} songs")
    return score_model.ScoreFile(header=header, songs=tuple(songs), source=sys.modules[__name__])

def lookup_entry(song, e):
    return {"score": e.score, "stars": e.stars, "pct": e.percent, "fc": e.fc, "plays": song.plays, "speed": e.speed,
            "pct_exact": None, "preset": None}

# read stable scoredata.bin (wait for Clone Hero to finish writing)
def read_stable(path, attempts=5, pause=0.2):
    path = pathlib.Path(path)
    for _ in range(attempts):
        before = path.stat()
        data = path.read_bytes()
        after = path.stat()
        if (before.st_mtime_ns, before.st_size) == (after.st_mtime_ns, after.st_size) and len(data) == after.st_size:
            return data, after.st_mtime
        time.sleep(pause)
    raise OSError(f"{path} changed while being read, close CH and try again")


def parse_file(path):
    return parse_bytes(read_stable(path)[0])

# per os default location
def default_scoredata_path():
    return score_model.game_data_folder("srylain Inc_", "Clone Hero", "com.srylain.CloneHero") / "scoredata.bin"

# CH_PORTABLE_PATH\GameData\scoredata.bin
def scoredata_path(portable=None):
    if portable and (pathlib.Path(portable) / "GameData").is_dir():
        return pathlib.Path(portable) / "GameData" / "scoredata.bin"
    return default_scoredata_path()