"""
GAMES:

a Clone Hero update (python -m d_level clonehero)
    OR
a YARG update (python -m d_level yarg)

Each game's scores are matched on its own checksums and scored by its own rules through its view of the library
clonehero/game_ch.py and yarg/game_yarg.py define these

What a game has to provide is written down below (HOOKS, SCORING, READER) and checked when this module is imported
a game module missing a piece fails at start-up, by name, rather than part-way through a report
"""

import dataclasses
import pathlib
import re

from d_level.clonehero import game_ch, scoring_ch
from d_level.errors import SetupError
from d_level.progress import targets
from d_level.yarg import game_yarg, scoring_yarg
from d_level.yarg.scores_yarg import GOLD

UNSET = object()                # for_settings: no profile given, so read the one settings.py names

# Game.hooks (game_ch / game_yarg): what's particular to a game's report
HOOKS = (
    "library_view",             # (library, unanalyzed) -> both tables keyed by this game's checksums
    "profiles",                 # (settings, score_path, paths) -> [profile name or None] to report
    "snapshot_reader",          # (profile) -> the reader of that profile's snapshots
    "read_scores",              # (score_path, settings, paths, reader) -> score_model.Scores
    "history_days",             # (info, score_file) -> [(when, ScoreFile)] between snapshots, or ()
    "caption",                  # (info, level) -> the game's part of the report caption
    "plays_and_seconds",        # (score_file, info, {key: seconds}) -> lifetime plays and playtime
    "play_scopes",              # (score_file) -> {song key: {(instrument code, level index)}} 
    )                           # CH counts plays per song / YARG counts instrument/chart combo

# Game.scoring (scoring_ch / scoring_yarg): the scoring rules the report reads
SCORING = (
    "next_star_gap",            # (detail row) -> points to the next star, or None
    "solo_bonus_estimate",      # (solo bonus max, %, fc) -> points to take off a score before comparing with stars
)
# Game.snapshot_reader (game_ch / a game_yarg.Backups): score_model.Snapshot.reader
READER = (
    "taken",                    # (file name) -> when the snapshot was taken, or None if it isn't one
    "stamp",                    # (snapshot) -> what else its parse depends on (YARG: the profile)
    "parse",                    # (snapshot) -> ScoreFile
)


@dataclasses.dataclass(frozen=True)
class Game:
    key: str                        # 'clonehero' or 'yarg': the update's command
    name: str
    star_values: tuple              # every star rating, top first (the rows of the star tables)
    star_names: dict                # ratings shown by name rather than "n★": YARG's 6 is Gold

    scoring: object                 # this game's scoring rules: scoring_ch or scoring_yarg (next_star_gap ...)
    snapshot_reader: object         # what lists and reads this game's snapshots (score_model.Snapshot.reader):
                                    # game_ch, or a game_yarg.Backups for the run's profile
    hooks: object                   # what's particular to this game's report: game_ch or game_yarg
                                    # (library_view, history_days, caption, plays_and_seconds)
    targets: list                   # the star targets at Expert (targets.py)
    library_setting: str = None     # the setting naming a song folder of this game's own (YARG_LIBRARY_PATH);
                                    # None: it reads LIBRARY_PATH
    profile_setting: str = None     # the setting naming the player profile to report (YARG_PROFILE); None: the
                                    # game has no profiles
    profile: str = None             # that profile, once for_settings has read it (None: the one with the most plays)

    @property
    def command(self):
        return f"python -m d_level {self.key}"

    # tab headers
    @property
    def title_suffix(self):
        return f" - {self.name}"

    def star_label(self, value):
        return self.star_names.get(value, f"{value}★")

    def _own_library(self, settings):
        return getattr(settings, self.library_setting) if self.library_setting else None

    def library_path(self, settings):
        return self._own_library(settings) or settings.LIBRARY_PATH

    # separate library when yarg library is set, new cache and table
    def separate_library(self, settings):
        own = self._own_library(settings)
        if not own:
            return False
        try:
            return pathlib.Path(own).resolve() != pathlib.Path(settings.LIBRARY_PATH).resolve()
        except (OSError, TypeError):
            return str(own) != str(settings.LIBRARY_PATH)

    def library_name(self, settings):
        return "yarg" if self.separate_library(settings) else "main"

    def profiles(self, settings, score_path, paths):
        return self.hooks.profiles(settings, score_path, paths)

    def for_settings(self, settings, profile=UNSET):
        if not self.profile_setting:
            return self
        if profile is UNSET:
            profile = getattr(settings, self.profile_setting) or None
            if isinstance(profile, (list, tuple)) or (isinstance(profile, str) and profile.strip().lower() == "all"):
                raise SetupError(f"{self.profile_setting} names more than one profile: report them with "
                                 f"{self.command}")
        return dataclasses.replace(self, profile=profile, snapshot_reader=self.hooks.snapshot_reader(profile))

    def report_name(self):
        tag = re.sub(r'[<>:"/\\|?*\s]+', "_", str(self.profile)).strip("._") if self.profile else ""
        return f"{self.key}_{tag}_report.xlsx" if tag else f"{self.key}_report.xlsx"

    def read_scores(self, score_path, settings, paths):
        return self.hooks.read_scores(score_path, settings, paths, self.snapshot_reader)


CH = Game(key="clonehero", name="Clone Hero", star_values=(7, 6, 5, 4, 3, 2, 1, 0), star_names={},
          scoring=scoring_ch, snapshot_reader=game_ch, hooks=game_ch,
          targets=targets.TARGETS_CH)
YARG = Game(key="yarg", name="YARG", star_values=(GOLD, 5, 4, 3, 2, 1, 0), star_names={GOLD: "Gold"},
            scoring=scoring_yarg, snapshot_reader=game_yarg.Backups(), hooks=game_yarg,
            targets=targets.TARGETS_YARG, library_setting="YARG_LIBRARY_PATH",
            profile_setting="YARG_PROFILE")
GAMES = {g.key: g for g in (CH, YARG)}

for _game in GAMES.values():
    for _part, _needed in (("hooks", HOOKS), ("scoring", SCORING), ("snapshot_reader", READER)):
        _missing = [name for name in _needed if not callable(getattr(getattr(_game, _part), name, None))]
        if _missing:
            raise SetupError(f"{_game.name}: {_part} has no {', '.join(_missing)}")


def get(key):
    if isinstance(key, Game):
        return key
    if key not in GAMES:
        raise SetupError(f"expected 'clonehero' or 'yarg', not {key!r}")
    return GAMES[key]