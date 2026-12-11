"""
SCORES_RB3: RB3 save file data -> each song's best results

PS3 / RPCS3: dev_hdd0/home/<user>/savedata/BLUS30463.../, stored unencrypted by RPCS3 as SAVE.DAT
PS3 console's save has to be decrypted first, e.g. with Apollo Save Tool (SAVE.DAT)
save.dat (Xbox 360), either the extracted file or the save package as it comes off the console (band file as a CON)

RB3DX and RB3Enhanced keep vanilla RB3's save layout

Layout, from the RB3 decompilation, github.com/DarkRTA/rb3:

    song_id            int32     the songs.dta (song_id N) - 0 for an empty slot (the whole record is zero)
    instrument_mask    uint16    the band score's instruments
    review             uint8     the player's 0-5 song rating
    last_played        uint32    DateTime code: sec + 60 min + 3600 hour + 86400 day(1-31) + 2764800 month(0-11) + 33177600 (year - 2000)
    play_count         int32
    lesson bits        3 x 4 x uint32 (pro guitar, pro bass, pro keys per difficulty) - 2 x 4 before save rev 0x90
    11 parts           drums, bass, guitar, vocals, harmony, keys, pro drums, pro guitar, pro bass, pro keys, band:
        high_score     int32     the best score at ANY difficulty
        high_diff      uint8     the difficulty it was set on (0 Easy - 3 Expert)
        4 difficulties x 8 bytes:
            stars      uint8     0-6 (6 = gold)
            accuracy   uint8     notes hit %, 0-100
            streak     uint16
            flags      uint8     0x01 hit the BRE, 0x04 full combo, 0x10 perfect drum rolls, 0x80 not yet uploaded
            3 bytes              HOPO %, solo % (vocals: awesomes, double, triple)

    record size        470 bytes (save rev >= 0x90), 454 before
                       on a real rev-152 save each record follows its song id as a key: 474 bytes a slot

Stars, accuracy and streak is kept as best
the best % and the best stars on a chart can come from different plays
The score is kept per part, not per difficulty

1000 song cap in RB3 saves
"""

import dataclasses
import datetime
import pathlib
import sys
import zlib

import numpy as np

PARTS = ("drums", "bass", "guitar", "vocals", "harmony", "keys", "pro_drums", "pro_guitar", "pro_bass", "pro_keys",
         "band")
GUITAR = PARTS.index("guitar")
VOCAL_PARTS = (PARTS.index("vocals"), PARTS.index("harmony"))
LEVELS = ("easy", "medium", "hard", "expert")
GOLD = 6

FLAG_BRE, FLAG_FULL_COMBO, FLAG_DRUM_ROLLS, FLAG_UNSYNCED = 0x01, 0x04, 0x10, 0x80

RECORD_SIZES = {470: 3, 454: 2}
KEY_SIZE = 4                               # song id
MAX_SLOTS = 1000
PART_SIZE = 4 + 1 + 4 * 8                  # high score

LAYOUTS = tuple((size + key, key) for key in (KEY_SIZE, 0) for size in RECORD_SIZES)

# DateTime::ToCode radices
SEC_DAY, SEC_MONTH, SEC_YEAR = 86400, 0x2A3000, 0x1FA4000
YEARS = (2008, 2100)                # valid years

class Rb3SaveError(ValueError):
    """the file holds no song records this reader recognizes"""


@dataclasses.dataclass(frozen=True)
class PartResult:
    stars: int
    accuracy: int
    streak: int
    flags: int
    extra: tuple

    @property
    def full_combo(self):
        return bool(self.flags & FLAG_FULL_COMBO)

    @property
    def played(self):
        return bool(self.stars or self.accuracy or self.streak or self.flags)


@dataclasses.dataclass(frozen=True)
class SongRecord:
    slot: int
    song_id: int
    instrument_mask: int
    review: int
    last_played: datetime.datetime         # None when 0 / not a date
    play_count: int
    high_scores: tuple                     # per part: (score, difficulty index)
    results: tuple                         # per part: 4 PartResults, Easy to Expert

    def result(self, part, level):
        return self.results[part][level]

    # the part's best score, when it was set at this difficulty (else None: the save doesn't hold it)
    def score(self, part, level):
        score, diff = self.high_scores[part]
        return score if score and diff == level else None


@dataclasses.dataclass(frozen=True)
class SaveScores:
    path: pathlib.Path
    records: tuple                         # SongRecord, non-empty slots only, in slot order
    offset: int                            # where the record block starts in the (decompressed) file
    record_size: int
    endian: str                            # '>' or '<' (a real PS3 / RPCS3 save is little-endian)
    lookups_matched: int                   # songs whose (id, last played) were also found in the slot table
    compressed_at: int = None              # offset of the zlib stream the records were in, if they were
    key_size: int = 0                      # bytes of song id before each record (4 in a real save)
    seed_at: int = None                    # where the obfuscation seed was, if the records were obfuscated

    def by_song(self):
        return {r.song_id: r for r in self.records}


def date_from_code(code):
    if not code:
        return None
    year, rest = divmod(int(code), SEC_YEAR)
    month, rest = divmod(rest, SEC_MONTH)
    day, rest = divmod(rest, SEC_DAY)
    hour, rest = divmod(rest, 3600)
    minute, second = divmod(rest, 60)
    try:
        return datetime.datetime(year + 2000, month + 1, day, hour, minute, second)
    except ValueError:
        return None


def date_to_code(when):
    return ((when.year - 2000) * SEC_YEAR + (when.month - 1) * SEC_MONTH + when.day * SEC_DAY
            + when.hour * 3600 + when.minute * 60 + when.second)


# ------------------
# record layout
# ------------------

def _layout(size):
    lessons = RECORD_SIZES[size]
    parts_at = 4 + 2 + 1 + 4 + 4 + 4 * 4 * lessons
    assert parts_at + len(PARTS) * PART_SIZE == size
    return parts_at


def decode(buf, offset, size=470, endian=">", slot=0):
    parts_at = offset + _layout(size)
    b = bytes(buf[offset:offset + size])
    if len(b) < size:
        raise Rb3SaveError(f"record at {offset} runs past the end of the file")
    sid = int.from_bytes(b[0:4], "big" if endian == ">" else "little", signed=True)
    order = "big" if endian == ">" else "little"
    high, results = [], []
    for p in range(len(PARTS)):
        at = parts_at - offset + p * PART_SIZE
        high.append((int.from_bytes(b[at:at + 4], order, signed=True), b[at + 4]))
        levels = []
        for d in range(4):
            q = at + 5 + d * 8
            levels.append(PartResult(b[q], b[q + 1], int.from_bytes(b[q + 2:q + 4], order), b[q + 4],
                                     tuple(b[q + 5:q + 8])))
        results.append(tuple(levels))
    return SongRecord(slot=slot, song_id=sid, instrument_mask=int.from_bytes(b[4:6], order), review=b[6],
                      last_played=date_from_code(int.from_bytes(b[7:11], order)),
                      play_count=int.from_bytes(b[11:15], order, signed=True),
                      high_scores=tuple(high), results=tuple(results))


# ------------------
# finding the block
# ------------------

def _ints(rows, at, width, endian, signed=False):
    cols = rows[:, at:at + width].astype(np.int64)
    if endian == "<":
        cols = cols[:, ::-1]
    value = np.zeros(len(rows), dtype=np.int64)
    for i in range(width):
        value = value * 256 + cols[:, i]
    if signed:
        value = np.where(value >= 1 << (8 * width - 1), value - (1 << (8 * width)), value)
    return value


def _date_ok(codes):
    year, rest = np.divmod(codes, SEC_YEAR)
    month, rest = np.divmod(rest, SEC_MONTH)
    day = rest // SEC_DAY
    real = (year + 2000 >= YEARS[0]) & (year + 2000 <= YEARS[1]) & (month <= 11) & (day >= 1) & (day <= 31)
    return (codes == 0) | real


# rows (n x slot) -> (plausible song record, all-zero slot)
def _plausible(rows, size, endian, key=0):
    empty = ~rows.any(axis=1)
    if key:
        same = _ints(rows, 0, key, endian, signed=True) == _ints(rows, key, 4, endian, signed=True)
        rows = rows[:, key:]
    else:
        same = True
    parts_at = _layout(size)
    ok = same & (_ints(rows, 0, 4, endian, signed=True) > 0)
    ok &= _ints(rows, 6, 1, endian) <= 5
    ok &= _date_ok(_ints(rows, 7, 4, endian))
    plays = _ints(rows, 11, 4, endian, signed=True)
    ok &= (plays >= 0) & (plays < 1_000_000)
    for p in range(len(PARTS)):
        at = parts_at + p * PART_SIZE
        ok &= _ints(rows, at, 4, endian, signed=True) >= 0
        ok &= rows[:, at + 4] <= 3
        for d in range(4):
            q = at + 5 + d * 8
            ok &= (rows[:, q] <= GOLD) & (rows[:, q + 1] <= 100)
            if p not in VOCAL_PARTS:
                ok &= (rows[:, q + 5] <= 100) & (rows[:, q + 6] <= 100)
    return ok & ~empty, empty


WEAK_RUN = 50


# the best block in data
def _counted(raw, start, counts, endian):
    if start < 4:
        return False
    return int.from_bytes(raw[start - 4:start].tobytes(), "big" if endian == ">" else "little") in counts


def find_block(data):
    raw = np.frombuffer(bytes(data), dtype=np.uint8)
    best = None
    for endian in (">", "<"):
        for size, key in LAYOUTS:
            for residue in range(min(size, len(raw))):
                n = (len(raw) - residue) // size
                if n < 1:
                    continue
                rows = raw[residue:residue + n * size].reshape(n, size)
                good, empty = _plausible(rows, size - key, endian, key)
                if not good.any():
                    continue
                run_start, run_good = None, 0
                for i in range(n + 1):
                    fits = i < n and (good[i] or empty[i])
                    if fits and run_start is None:
                        run_start, run_good = i, 0
                    if fits:
                        run_good += bool(good[i])
                        continue
                    if run_start is not None and run_good:
                        start = residue + run_start * size
                        rank = (_counted(raw, start, (run_good, i - run_start), endian), run_good, key > 0,
                                (i - run_start) * size, endian == ">")
                        if best is None or rank > best[0]:
                            best = (rank, start, size, endian, i - run_start, run_good, key)
                    run_start = None
    if best is None:
        return None
    _rank, offset, size, endian, slots, good, key = best
    return offset, size, endian, slots, good, key


def lookups_matched(data, records, endian):
    want = {(r.song_id, date_to_code(r.last_played) if r.last_played else 0) for r in records}
    if not want:
        return 0
    order = "big" if endian == ">" else "little"
    raw = bytes(data)
    best = 0
    for residue in range(8):
        found = set()
        for at in range(residue, len(raw) - 7, 8):
            pair = (int.from_bytes(raw[at:at + 4], order, signed=True), int.from_bytes(raw[at + 4:at + 8], order))
            if pair in want:
                found.add(pair)
        best = max(best, len(found))
    return best


def _records(data, offset, size, endian, slots, key=0):
    out = []
    for slot in range(min(slots, MAX_SLOTS * 2)):
        at = offset + slot * size
        if not any(data[at:at + size]):
            continue
        out.append(decode(data, at + key, size - key, endian, slot))
    return tuple(out)


# ------------
# score stuff
# ------------

def rand2_bytes(seed, n):
    s = 1 if seed == 0 else abs(seed)
    out = bytearray(n)
    for i in range(n):
        t = (s % 127773) * 16807 - (s // 127773) * 2836
        s = t if t > 0 else t + 0x7FFFFFFF
        out[i] = s & 0xFF
    return bytes(out)


def unobfuscate(data, seed_at, endian="<", length=None):
    seed = int.from_bytes(data[seed_at:seed_at + 4], "little" if endian == "<" else "big", signed=True)
    body = data[seed_at + 4:] if length is None else data[seed_at + 4:seed_at + 4 + length]
    key = np.frombuffer(rand2_bytes(seed, len(body)), dtype=np.uint8)
    return (np.frombuffer(body, dtype=np.uint8) ^ key).tobytes()


SEED_PROBE = 4096
ZERO_RUN = 16


def seed_candidates(data):
    raw = np.frombuffer(data, dtype=np.uint8)
    nonzero = raw != 0
    starts = np.nonzero(nonzero[ZERO_RUN:] & ~nonzero[:-ZERO_RUN].astype(bool))[0] + ZERO_RUN
    found = []
    for at in starts:
        if raw[at - ZERO_RUN:at].any() or at + 4 + SEED_PROBE > len(raw):
            continue
        before = float((raw[at + 4:at + 4 + SEED_PROBE] == 0).mean())
        if before > 0.2:
            continue
        for endian in ("<", ">"):
            probe = np.frombuffer(unobfuscate(data, int(at), endian, SEED_PROBE), dtype=np.uint8)
            if float((probe == 0).mean()) > 0.5:
                found.append((int(at), endian))
    return found


def _zlib_streams(data, limit=200):
    tried = 0
    for i in range(len(data) - 2):
        if data[i] == 0x78 and data[i + 1] in (0x01, 0x5E, 0x9C, 0xDA):
            tried += 1
            if tried > limit:
                return
            try:
                out = zlib.decompressobj().decompress(data[i:])
            except zlib.error:
                continue
            if len(out) >= 454:
                yield i, out


def _rank(found):
    return (found[4], found[3]) if found else (-1, -1)


def read_bytes(data, path=None):
    data = bytes(data)
    plain, found = data, None
    compressed_at = seed_at = None
    for at, endian in seed_candidates(plain):
        inner = unobfuscate(plain, at, endian)
        inside = find_block(inner[:(MAX_SLOTS + 1) * max(size for size, _key in LAYOUTS) + 8])
        if inside is not None and _rank(inside) > _rank(found):
            found, data, seed_at = inside, inner, at
    if found is None:
        found = find_block(plain)
    if seed_at is None and (found is None or found[3] < WEAK_RUN):
        for at, inner in _zlib_streams(plain):
            inside = find_block(inner)
            if inside is not None and _rank(inside) > _rank(found):
                found, data, compressed_at = inside, inner, at
                break
    if found is None:
        raise Rb3SaveError(f"{path or 'save file'}: no Rock Band 3 song records found - not an RB3 save")
    offset, size, endian, slots, _good, key = found
    records = _records(data, offset, size, endian, slots, key)
    return SaveScores(path=pathlib.Path(path) if path else None, records=records, offset=offset,
                      record_size=size - key, endian=endian, lookups_matched=lookups_matched(data, records, endian),
                      compressed_at=compressed_at, key_size=key, seed_at=seed_at)


SAVE_NAMES = ("save.dat", "band3")


# an Xbox 360 save package (STFS) -> the save file inside it
def unpack_360(path):
    from d_level.library.fretwork.parsers import rb3con_parser
    with open(path, "rb") as f:
        if f.read(4) not in rb3con_parser.STFS_MAGICS:
            return None
    stfs = rb3con_parser._Stfs(str(path))
    try:
        files = [(p, e) for p, e in stfs.paths.items() if not e.isdirectory]
        if not files:
            raise Rb3SaveError(f"{path}: an Xbox 360 package with no files in it")
        named = [(p, e) for p, e in files if p.rsplit("/", 1)[-1].lower() in SAVE_NAMES]
        _inner, entry = (named or sorted(files, key=lambda pe: -pe[1].size))[0]
        return stfs.read_file(entry)
    finally:
        stfs.close()


def read(path):
    path = pathlib.Path(path)
    inner = unpack_360(path)
    return read_bytes(path.read_bytes() if inner is None else inner, path)


def summary(scores):
    guitar = [r for r in scores.records if any(res.played for res in r.results[GUITAR])]
    lines = [f"{len(scores.records)} songs in the save ({len(guitar)} with guitar results), "
             f"block at byte {scores.offset}, {scores.record_size}-byte records, "
             f"{'big' if scores.endian == '>' else 'little'}-endian"
             + (", keyed by song id" if scores.key_size else "")
             + (f", obfuscated (seed at byte {scores.seed_at})" if scores.seed_at is not None else "")
             + (f", inside a zlib stream at byte {scores.compressed_at}" if scores.compressed_at is not None else "")]
    if scores.key_size == 0:
        lines.append(f"slot table check: {scores.lookups_matched} of {len(scores.records)} songs found there")
    if len(scores.records) >= MAX_SLOTS:
        lines.append("the save is full (1000 songs): RB3 is now dropping the least recently played songs' results")
    return "\n".join(lines)


# ------------------------------
# the tracker score model
# -----------------------------

# save records -> a score_model.ScoreFile of lead guitar
def score_file(records):
    from d_level import score_model
    songs = []
    for r in records:
        entries = []
        for level in range(len(LEVELS)):
            res = r.results[GUITAR][level]
            if not res.played:
                continue
            entries.append(score_model.ScoreEntry(code=score_model.LEAD, difficulty=level, percent=res.accuracy,
                                                  fc=res.full_combo, percent_raw=res.accuracy, speed=100,
                                                  stars=res.stars, score=r.score(GUITAR, level)))
        songs.append(score_model.SongScores(key=str(r.song_id), plays=r.play_count, entries=tuple(entries)))
    return score_model.ScoreFile(songs=tuple(songs), source=sys.modules[__name__])


def lookup_entry(song, e):
    return {"score": e.score, "stars": e.stars, "pct": e.percent, "fc": e.fc, "plays": song.plays, "speed": e.speed,
            "pct_exact": None, "preset": None}


# ------------------
# song ids
# ------------------

# RB3Enhanced's id for a song_id that isn't a number
def _rb3e_crc_table():
    out = []
    for i in range(256):
        r = i
        for _ in range(8):
            r = (0 if r & 1 else 0xEDB88320) ^ (r >> 1)
        out.append(r ^ 0xFF000000)
    return out


_RB3E_CRC = _rb3e_crc_table()


def rb3e_song_id(text):
    crc = 0
    for b in str(text).encode("latin1", errors="replace"):
        crc = _RB3E_CRC[(crc ^ b) & 0xFF] ^ (crc >> 8)
    return crc % 9999999 + 2130000000