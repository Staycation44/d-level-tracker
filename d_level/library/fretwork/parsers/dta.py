"""
DTA: shared songs.dta text parsing for rb3con_parser and dta_parser (from fretwork, lead guitar only)

songs.dta holds one top-level entry per song:
    (shortname (name "Title") (artist "Artist") (author "Charter") (game_origin rb3_dlc)
               (song (name songs/x/x) (midi_file songs/x/x.mid)) (rank (guitar 250) ...) ...)

( ) { } [ ] all nest the same way here, everything parses into nested lists of str

song_pairs() gives the same ini-style {key: value} pairs song.ini does, so ini_parser builds the metadata row:
    name / artist / charter   (name ...) / (artist ...) / (author ...)  - YARG reads author as the charter
    diff_guitar               the (rank (guitar N)) value on the 0-6 song.ini scale (RANK_DIFF_MAPS)
    icon                      game_origin mapped to an rb.txt key, so Release names the official game
                              Rock Band Network songs (ugc / ugc_plus origin, or (ugc 1), with a UGC_ song id) -> rbn
                              the same flags without a UGC_ id, and #ifdef origins, are customs (YARG's rule) -> Custom

DIFFICULTY references: 
onyx (github.com/mtolly/onyx)
RB3 Difficulty Slider (github.com/StackOverflow0x/RB3-Difficulty-Slider)
DTA field reference: rock-band-customs.gitlab.io/authoring-dtas.html
"""

from d_level.library.fretwork.functions import instruments

OPENERS = '({['
CLOSERS = ')}]'
_DELIMS = OPENERS + CLOSERS + ';"\''


# Raised for malformed DTA text
class DtaError(ValueError):
    pass


def tokenize(text):
    tokens = []
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c.isspace():
            i += 1
        elif c == ';':
            while i < n and text[i] not in '\r\n':
                i += 1
        elif c in OPENERS:
            tokens.append('(')
            i += 1
        elif c in CLOSERS:
            tokens.append(')')
            i += 1
        elif c in '"\'':
            j = text.find(c, i + 1)
            j = n if j == -1 else j
            tokens.append(text[i + 1:j])
            i = j + 1
        else:
            j = i
            while j < n and not text[j].isspace() and text[j] not in _DELIMS:
                j += 1
            tokens.append(text[i:j])
            i = j
    return tokens


def parse(text):
    tokens = tokenize(text)
    pos = [0]

    def parse_expr():
        if pos[0] >= len(tokens):
            raise DtaError("unexpected end of DTA data")
        tok = tokens[pos[0]]
        if tok == '(':
            pos[0] += 1
            items = []
            while pos[0] < len(tokens) and tokens[pos[0]] != ')':
                items.append(parse_expr())
            if pos[0] >= len(tokens):
                raise DtaError("unbalanced brackets in DTA data")
            pos[0] += 1
            return items
        pos[0] += 1
        return tok

    top = []
    while pos[0] < len(tokens):
        if tokens[pos[0]] == ')':
            raise DtaError("unbalanced brackets in DTA data")
        top.append(parse_expr())
    return top


# top-level (shortname ...) entries only, stray symbols (#define lines) skipped
def song_entries(tree):
    return [entry for entry in tree if isinstance(entry, list) and entry and isinstance(entry[0], str)]


def find(tree, key):
    for item in tree:
        if isinstance(item, list) and item and isinstance(item[0], str) and item[0].lower() == key:
            return item[1:]
    return None


def find_value(tree, key, default=None):
    found = find(tree, key)
    return found[0] if found else default


# plain text value for a field, skipping nested commands/arrays
def find_text(tree, key, default=None):
    found = find(tree, key)
    if not found:
        return default
    for item in reversed(found):
        if isinstance(item, str):
            return item
        branch = _if_else_branch(item)
        if branch is not None:
            return branch
    return default


def _if_else_branch(item):
    if (isinstance(item, list) and len(item) == 4 and isinstance(item[0], str)
            and item[0].lower() == 'if_else' and isinstance(item[3], str)):
        return item[3]
    return None


# re-decodes a string per the entry's (encoding ...) tag - text is first read as latin1
def decode_string(song_entry, value):
    if value is None:
        return None
    raw = value.encode('latin1')
    declared = find_value(song_entry, 'encoding')
    encoding = str(declared).strip().lower() if isinstance(declared, str) else None
    if encoding in ('utf8', 'utf-8', None):
        try:
            return raw.decode('utf-8')
        except UnicodeDecodeError:
            pass
    return value


# ------------------------
# Song metadata
# ------------------------

# RB3 guitar rank -> 0-6 tier breakpoints
RANK_DIFF_MAPS = {'guitar': [139, 176, 221, 267, 333, 409]}

# dta rank key -> instrument key (lead guitar only)
RANK_KEY_TO_INSTRUMENT = {'guitar': 'guitar'}

# game_origin -> rb.txt key, where the two spellings differ (otherwise underscores are dropped: rb3_dlc -> rb3dlc)
ORIGIN_ALIASES = {'lego': 'lrb', 'greenday': 'gdrb', 'beatles': 'tbrb', 'acdc': 'rbacdc'}
UGC_ORIGINS = {'ugc', 'ugc_plus'}
RBN_ICON = 'rbn'
RBN_ID_PREFIX = 'UGC_'


def rank_to_tier(diff_map, rank):
    tier = 0
    for threshold in (1, *diff_map):
        if threshold > rank:
            break
        tier += 1
    return tier - 1 if tier else 0


def difficulties_from_rank(song_entry):
    diffs = {}
    for pair in find(song_entry, 'rank') or []:
        if not isinstance(pair, list) or len(pair) < 2:
            continue
        instrument_key = RANK_KEY_TO_INSTRUMENT.get(str(pair[0]).lower())
        if instrument_key is None:
            continue
        try:
            rank = int(float(pair[1]))
        except (TypeError, ValueError):
            continue
        diffs[instruments.DIFF_TAGS[instrument_key]] = str(rank_to_tier(RANK_DIFF_MAPS[instrument_key], rank))
    return diffs


# game_origin -> an rb.txt icon key, or None (Custom)
# per YARG.Core (RBCONEntry): a ugc origin or (ugc 1) is Rock Band Network when the song id starts UGC_, else a custom
def origin_icon(song_entry):
    values = find(song_entry, 'game_origin') or []
    words = [v for v in values if isinstance(v, str)]
    if not words or any(w.startswith('#') for w in words):      # #ifdef CUSTOMSOURCE ... - a custom
        return None
    origin = words[0].strip().lower()
    ugc_flag = str(find_value(song_entry, 'ugc', '')).strip().lower() in ('1', 'true')
    if origin == 'customs':
        return None
    if origin in UGC_ORIGINS or (origin == 'rb2' and ugc_flag):
        return RBN_ICON if str(song_entry[0]).upper().startswith(RBN_ID_PREFIX) else None
    return ORIGIN_ALIASES.get(origin, origin.replace('_', ''))

# (song_id N) -> N, RB3 score key
def song_id(song_entry):
    value = find_text(song_entry, 'song_id')
    if value is None:
        return None
    value = str(value).strip()
    return int(value) if value.isdigit() else None


# the key for save's scores: the numeric (song_id N), 
# for a custom with a text song_id uses RB3Enhanced's number
def song_key(song_entry):
    number = song_id(song_entry)
    if number is not None:
        return number
    text = find_text(song_entry, 'song_id')
    return rb3e_song_id(str(text).strip()) if text is not None and str(text).strip() else None


# RB3Enhanced's id for a song_id that isn't a number 
# (SongHooks.c CorrectSongID: non-standard CRC-32, mod 9999999, + 2130000000)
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
    for b in str(text).encode('latin1', errors='replace'):
        crc = _RB3E_CRC[(crc ^ b) & 0xFF] ^ (crc >> 8)
    return crc % 9999999 + 2130000000


# song entry -> ini-style pairs for ini_parser.ini_metadata_from_pairs
def song_pairs(song_entry):
    pairs = difficulties_from_rank(song_entry)
    for dta_key, ini_key in (('name', 'name'), ('artist', 'artist'), ('author', 'charter')):
        value = decode_string(song_entry, find_text(song_entry, dta_key))
        if value:
            pairs[ini_key] = value
    icon = origin_icon(song_entry)
    if icon:
        pairs['icon'] = icon
    return pairs