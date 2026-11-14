"""
YARG_SCORES: YARG's scores.db, read into the same ScoreFile shape as Clone Hero's scoredata.bin

YARG keeps every play in a SQLite database (written by sqlite-net), in its data folder (nightly & release are separate)

    GameRecords (one row per play):
    - Date (.NET ticks of local time)
    - SongChecksum (SHA-1 of the notes file)
    - SongSpeed (1.0 = 100%)
    - PlayedWithReplay / HasBots
    - song name / artist / charter

    PlayerScores (one row per player in that play):
    - PlayerId, Instrument, Difficulty, EnginePresetIdScore
    - Stars, NotesHit, NotesMissed, IsFc, IsReplay, Percent (0-1, null on old rows)

    + Players: Id, Name (the profile; YARG writes the row when the profile first saves a score)

Read from YARG's source (YARG.Core and the game's Scores folder), checked against a nightly db (Oct 2026)

Rules:
    - one profile per report, a snapshot taken before that profile existed reads as no scores
    - a profile is its player Id(s), not its name: PlayerScores.PlayerId is the profile's Id, which YARG creates once
      and keeps through a rename (the Players row's Name is overwritten at the next score saved). The name in
      settings.py is looked up in the current database (Database.player_ids) and every backup is then read by Id,
      so a rename keeps its history. Two Ids under one name (a profile made again under its old name) are one profile
    - replays and games with bots are left out, engine presets stored to identify main used
    - per chart (song x instrument x difficulty), the best notes-hit % and the best score
    - read into the shared score model for same process downstream
    - stars: 0-5, 6 = Gold (Silver and Brutal exist in YARG's code but nothing awards them yet)
"""

import contextlib
import dataclasses
import datetime
import hashlib
import pathlib
import re
import sqlite3
import sys
import uuid

from d_level import levels
from d_level import score_model

GOLD = 6
BUILDS = ("nightly", "release")

# YARG Instrument codes (YARG.Core/InstrumentEnums.cs)
INSTRUMENT_TO_CODE = {0: score_model.LEAD}
YARG_INSTRUMENTS = {0: "five-fret guitar", 1: "five-fret bass", 2: "five-fret rhythm", 3: "five-fret co-op",
                    4: "five-lane keys", 10: "six-fret guitar", 11: "six-fret bass", 12: "six-fret rhythm",
                    13: "six-fret co-op", 20: "four-lane drums", 21: "pro drums", 22: "five-lane drums",
                    23: "elite drums", 30: "pro guitar 17", 31: "pro guitar 22", 32: "pro bass 17",
                    33: "pro bass 22", 34: "pro keys", 40: "vocals", 41: "harmony", 42: "party vocals"}
UNREPORTED_OFFSET = 1000

# YARG difficulty codes: every one a play can carry (_play checks against them); Beginner and Expert+ aren't reported
DIFFICULTY = {0: "beginner", 1: "easy", 2: "medium", 3: "hard", 4: "expert", 5: "expert+"}
DIFFICULTY_TO_LEVEL = {code: levels.index(name) for code, name in DIFFICULTY.items() if name in levels.LEVELS}

STAR_NAMES = {**{n: f"{n}★" for n in range(GOLD)}, GOLD: "Gold"}

# Built-in engine presets, YARG gives each the MD5 of its name
BUILT_IN_PRESETS = ("Default", "Casual", "Precision", "Solo Taps")


def preset_id(name):
    return str(uuid.UUID(bytes_le=hashlib.md5(name.encode("utf-8")).digest()))


PRESET_NAMES = {preset_id(n): n for n in BUILT_IN_PRESETS}

REQUIRED = {
    "GameRecords": {"Id", "Date", "SongChecksum", "GameVersion", "SongName", "SongArtist", "SongCharter",
                    "SongSpeed", "PlayedWithReplay", "HasBots"},
    "PlayerScores": {"Id", "GameRecordId", "PlayerId", "Instrument", "Difficulty", "EnginePresetId", "Score",
                     "Stars", "NotesHit", "NotesMissed", "IsFc", "IsReplay", "Percent"},
    "Players": {"Id", "Name"},
}

_TICKS_EPOCH = datetime.datetime(1, 1, 1)
_TAGS = re.compile(r"<[^>]*>")


class YargFormatError(ValueError):
    """scores.db does not match the known layout; nothing is reported from it."""

# one players result
@dataclasses.dataclass(frozen=True)
class Play:
    game_id: int
    when: datetime.datetime          # local time, as YARG stores it
    sha1: str                        # lowercase hex
    player: str
    instrument: int                  # YARG codes above
    difficulty: int                  # YARG codes above
    preset: str
    score: int
    stars: int
    hit: int
    missed: int
    fc: bool
    percent: float                   # 0-100
    speed: int                       # %, rounded
    version: str
    title: str
    artist: str
    charter: str                     # color tags removed

# song's results in the ScoreEntry shape + yarg specifics
@dataclasses.dataclass(frozen=True)
class YargEntry(score_model.ScoreEntry):
    plays: int = 0                   # plays of this song/inst combo
    preset: str = ""                 # engine preset of the play


def ticks_to_datetime(ticks):
    return _TICKS_EPOCH + datetime.timedelta(microseconds=int(ticks) // 10)


def preset_name(preset, custom=None):
    if preset in PRESET_NAMES:
        return PRESET_NAMES[preset]
    if custom and preset in custom:
        return custom[preset]
    return f"Custom ({preset[:8]})"


def clean_text(value):
    return _TAGS.sub("", value or "").strip()


# -----------------
# locating the db
# -----------------

def data_folder(build):
    return score_model.game_data_folder("YARC", "YARG", pathlib.Path("YARC", "YARG")) / build

# version selection (nightly/release)
def default_db_path(build="auto"):
    candidates = [(b, data_folder(b) / "scores" / "scores.db") for b in (BUILDS if build == "auto" else (build,))]
    found = [(p.stat().st_mtime, b, p) for b, p in candidates if p.is_file()]
    if not found:
        b, p = candidates[0]
        return p, b
    _mtime, b, p = max(found)
    return p, b


def build_of(path):
    """nightly / release from the path, when it's in YARG's data folder"""
    parts = [p.lower() for p in pathlib.Path(path).parts]
    for b in BUILDS:
        if b in parts:
            return b
    return ""


# ---------
# reading
# ---------

@contextlib.contextmanager
def connect(path):
    uri = pathlib.Path(path).resolve().as_uri() + "?mode=ro"
    con = sqlite3.connect(uri, uri=True)
    try:
        yield con
    finally:
        con.close()


def check_schema(con):
    tables = {name for (name,) in con.execute("select name from sqlite_master where type = 'table'")}
    for table, needed in REQUIRED.items():
        if table not in tables:
            raise YargFormatError(f"no {table} table - not a YARG score database, or its format has changed")
        have = {row[1] for row in con.execute(f'pragma table_info("{table}")')}
        missing = needed - have
        if missing:
            raise YargFormatError(f"{table} has no {', '.join(sorted(missing))} column - the score database "
                                  "format may have changed in a YARG update; nothing was read")


def _play(row):
    (game_id, ticks, checksum, version, title, artist, charter, speed, player, instrument, difficulty,
     preset, score, stars, hit, missed, fc, percent) = row
    where = f"game {game_id}"
    if not isinstance(checksum, bytes) or len(checksum) != 20:
        raise YargFormatError(f"{where}: song checksum is not a 20-byte SHA-1")
    if stars is None or not 0 <= stars <= GOLD:
        raise YargFormatError(f"{where}: stars {stars} outside 0-5 and Gold (6) - YARG may have started "
                              "awarding a new rank; nothing was read")
    if difficulty not in DIFFICULTY:
        raise YargFormatError(f"{where}: unknown difficulty {difficulty}")
    hit, missed = int(hit or 0), int(missed or 0)
    if percent is None:                                   # added to the table later; older rows have counts only
        percent = hit / (hit + missed) if hit + missed else 0.0
    if not 0.0 <= percent <= 1.0 + 1e-9:
        raise YargFormatError(f"{where}: percent {percent} outside 0-1")
    return Play(
        game_id=game_id, when=ticks_to_datetime(ticks), sha1=checksum.hex(), player=str(player),
        instrument=int(instrument), difficulty=int(difficulty), preset=str(preset or "").lower(),
        score=int(score), stars=int(stars), hit=hit, missed=missed, fc=bool(fc), percent=min(percent, 1.0) * 100,
        speed=int(round((speed if speed is not None else 1.0) * 100)), version=version or "",
        title=clean_text(title), artist=clean_text(artist), charter=clean_text(charter))


# been a long time lol
QUERY = """
    select g.Id, g.Date, g.SongChecksum, g.GameVersion, g.SongName, g.SongArtist, g.SongCharter, g.SongSpeed,
           p.PlayerId, p.Instrument, p.Difficulty, p.EnginePresetId, p.Score, p.Stars, p.NotesHit,
           p.NotesMissed, p.IsFc, p.Percent
    from PlayerScores p join GameRecords g on g.Id = p.GameRecordId
    where coalesce(p.IsReplay, 0) = 0 and coalesce(g.PlayedWithReplay, 0) = 0 and coalesce(g.HasBots, 0) = 0
    order by g.Date, g.Id, p.Id
"""


@dataclasses.dataclass(frozen=True)
class Database:
    path: pathlib.Path
    build: str
    players: dict                    # id -> name
    plays: tuple                     # Play, oldest first
    left_out: dict                   # reason -> rows not kept (replays, bots)

    def counts_by_player(self, guitar_only=False):
        out = {}
        for p in self.plays:
            if guitar_only and p.instrument not in INSTRUMENT_TO_CODE:
                continue
            out[p.player] = out.get(p.player, 0) + 1
        return out

    def profiles_with_plays(self, minimum=1):
        named = {}
        for pid, n in self.counts_by_player(guitar_only=True).items():
            name = (self.players.get(pid) or "").strip()
            if name:
                shown, total = named.get(name.lower(), (name, 0))
                named[name.lower()] = (shown, total + n)
        return [name for name, total in sorted(named.values(), key=lambda t: (-t[1], t[0].lower()))
                if total >= minimum]

    def _named(self, name):
        return [pid for pid, n in self.players.items() if (n or "").strip().lower() == name.strip().lower()]

    def has_profile(self, name):
        return bool(self._named(name))

    def profile(self, name=None):
        if name:
            matches = self._named(name)
            if not matches:
                raise YargFormatError(f"no YARG profile named {name!r} (profiles: "
                                      f"{', '.join(sorted(n for n in self.players.values() if n))})")
            return matches[0]
        counts = self.counts_by_player(guitar_only=True) or self.counts_by_player()
        if not counts:
            return None
        return max(counts, key=lambda pid: (counts[pid], self.players.get(pid) or ""))

    # the player Ids a profile's scores are under -> frozenset: every Id with that name, or for no name the player
    # with the most guitar plays (and any other Id of the same name). None: no name given and no plays at all
    def player_ids(self, name=None):
        if name:
            self.profile(name)                             # raises for a name no profile has
            return frozenset(self._named(name))
        pid = self.profile()
        if pid is None:
            return None
        named = (self.players.get(pid) or "").strip()
        return frozenset(self._named(named)) | {pid} if named else frozenset({pid})

    def digest(self):
        h = hashlib.sha256()
        for p in self.plays:
            h.update(repr(dataclasses.astuple(p)).encode("utf-8"))
        return h.hexdigest()

    @property
    def last_played(self):
        return self.plays[-1].when if self.plays else None


def read(path):
    path = pathlib.Path(path)
    if not path.is_file():
        raise FileNotFoundError(f"no YARG score database at {path}")
    with connect(path) as con:
        check_schema(con)
        players = {str(pid): name for pid, name in con.execute("select Id, Name from Players")}
        left_out = {
            "replays": con.execute("select count(*) from PlayerScores where coalesce(IsReplay, 0) != 0").fetchone()[0],
            "bots or replay games": con.execute(
                "select count(*) from PlayerScores p join GameRecords g on g.Id = p.GameRecordId "
                "where coalesce(p.IsReplay, 0) = 0 and (coalesce(g.HasBots, 0) != 0 "
                "or coalesce(g.PlayedWithReplay, 0) != 0)").fetchone()[0],
        }
        plays = tuple(_play(row) for row in con.execute(QUERY))
    return Database(path=path, build=build_of(path), players=players, plays=plays, left_out=left_out)


# --------------------
# plays -> ScoreFile
# --------------------

def code_for(instrument):
    return INSTRUMENT_TO_CODE.get(instrument, UNREPORTED_OFFSET + instrument)


def level_for(difficulty):
    return DIFFICULTY_TO_LEVEL.get(difficulty, UNREPORTED_OFFSET + difficulty)

# best score for CH comparability
def best_entry(chart_plays):
    full = [p for p in chart_plays if p.speed >= 100]
    pool = full or chart_plays
    by_pct = max(pool, key=lambda p: (p.fc, p.percent, p.score, p.when))
    by_score = max(pool, key=lambda p: (p.score, p.percent, p.when))
    first = chart_plays[0]
    return YargEntry(
        code=code_for(first.instrument), difficulty=level_for(first.difficulty),
        percent=int(by_pct.percent + 1e-9), fc=any(p.fc for p in pool), percent_raw=by_pct.percent,
        speed=by_pct.speed, stars=max(p.stars for p in pool), flag=0, score=by_score.score,
        plays=len(chart_plays), preset=by_pct.preset)


HEADER = b"YARG"


# whose plays: None every player's, one player Id, or a set of Ids (a profile: Database.player_ids)
def _belongs(player):
    if player is None:
        return lambda p: True
    if isinstance(player, str):
        return lambda p: p.player == player
    ids = frozenset(player)
    return lambda p: p.player in ids


def plays_of(plays, player=None):
    mine = _belongs(player)
    return [p for p in plays if mine(p)]


# the name a player's scores are shown under (None: unnamed)
def player_name(db, player):
    ids = [player] if isinstance(player, str) else sorted(player or ())
    return next((db.players[pid] for pid in ids if db.players.get(pid)), None)


def empty_file():
    return score_model.ScoreFile(header=HEADER, songs=(), source=sys.modules[__name__])


# one song's plays, by (instrument, difficulty) -> its SongScores
def _song(sha1, by_scope):
    entries = tuple(best_entry(group) for _scope, group in sorted(by_scope.items()))
    return score_model.SongScores(key=sha1, plays=sum(len(g) for g in by_scope.values()), entries=entries)


def _file(plays):
    charts = {}
    for p in plays:
        charts.setdefault(p.sha1, {}).setdefault((p.instrument, p.difficulty), []).append(p)
    return score_model.ScoreFile(header=HEADER, songs=tuple(_song(sha1, by_scope) for sha1, by_scope in charts.items()),
                                 source=sys.modules[__name__])


def score_file(db, player=None):
    return _file(plays_of(db.plays, player))


# every player's own score file, from one pass over the plays -> {player Id: ScoreFile}
def score_files(db):
    by_player = {}
    for p in db.plays:
        by_player.setdefault(p.player, []).append(p)
    return {pid: _file(plays) for pid, plays in by_player.items()}


# date stamped scores so D level tracks full history
# One pass over the plays: a day rebuilds only the songs played that day, the rest are carried over
def play_days(db, player=None):
    plays = plays_of(db.plays, player)
    last_of_day = {}
    for i, p in enumerate(plays):                      # db.plays is in date order
        last_of_day[p.when.date()] = i
    ends = set(last_of_day.values())
    charts, songs, touched, at_end = {}, {}, set(), {}
    for i, p in enumerate(plays):
        charts.setdefault(p.sha1, {}).setdefault((p.instrument, p.difficulty), []).append(p)
        touched.add(p.sha1)
        if i in ends:
            for sha1 in touched:
                songs[sha1] = _song(sha1, charts[sha1])
            touched.clear()
            at_end[i] = score_model.ScoreFile(header=HEADER, songs=tuple(songs[sha1] for sha1 in charts),
                                              source=sys.modules[__name__])
    return [(plays[i].when, at_end[i]) for _day, i in sorted(last_of_day.items())]



def lookup_entry(_song, e):
    return {"score": e.score, "stars": e.stars, "pct": e.percent, "fc": e.fc, "plays": e.plays, "speed": e.speed,
            "pct_exact": e.percent_raw, "preset": e.preset}

# ScoreFile of one profile
def profile_file(db, name=None):
    if name and not db.has_profile(name):
        return empty_file()
    return score_file(db, db.profile(name))

# count plays by preset for profile
def presets_used(db, player=None, code=None, level=None):
    counts = {}
    for p in plays_of(db.plays, player):
        if (code is not None and code_for(p.instrument) != code) \
                or (level is not None and level_for(p.difficulty) != level):
            continue
        counts[p.preset] = counts.get(p.preset, 0) + 1
    return dict(sorted(counts.items(), key=lambda kv: -kv[1]))


def main_preset(db, player=None, code=None):
    counts, last = {}, {}
    for p in plays_of(db.plays, player):
        if code is not None and code_for(p.instrument) != code:
            continue
        counts[p.preset] = counts.get(p.preset, 0) + 1
        last[p.preset] = max(last.get(p.preset, p.when), p.when)
    if not counts:
        return None
    return max(counts, key=lambda k: (counts[k], last[k]))