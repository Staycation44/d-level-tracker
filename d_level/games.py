"""
GAMES:

a Clone Hero update (python -m d_level ch)
    OR
a YARG update (python -m d_level yarg)
    OR
a Rock Band 3 update (python -m d_level rb3)

Each game's scores are matched on that game's keys (CH and YARG checksums, RB3 song ids) and scored by its scoring
rules through its view of the library: clonehero/game_ch.py, yarg/game_yarg.py and rb3/game_rb3.py define these

What a game has to provide is written down below (HOOKS) and checked when this module is imported
a game module missing a piece fails at start-up, by name, rather than part-way through a report
"""

import dataclasses
import re

from d_level.clonehero import game_ch
from d_level.errors import SetupError
from d_level.rb3 import game_rb3
from d_level.score_model import GOLD
from d_level.yarg import game_yarg

UNSET = object()                # for_settings: no profile given, so read the one settings.py names

# Game.hooks (game_ch / game_yarg / game_rb3): what's particular to a game's report
HOOKS = (
    "library_view",             # (library, unanalyzed, game roots or None)
    "profiles",                 # (settings, score_path, paths) -> [profile name or None] to report
    "read_scores",              # (score_path, settings, paths, profile) -> score_model.Scores
    "history",                  # (Scores) -> score_model.History: the sessions (+YARG days) the report reads
    "caption",                  # (info, level) -> the game's part of the report caption
    "plays_and_seconds",        # (score_file, info, {key: seconds}) -> lifetime plays and playtime
    "play_scopes",              # (score_file) -> {song key: {(instrument code, level index)}}
    )                           # CH counts plays per song / YARG counts instrument/chart combo

# hooks only some games have, looked up when used
OPTIONAL_HOOKS = (
    "title_tag",                # (info, level) -> (text, color) after each tab's title: YARG's engine preset
    "game_library",             # (settings) -> cache.SongLibrary or None: RB3's own song cache (RB3_SONG_PATHS)
    "with_game_songs",          # (library, unanalyzed, game library, game unanalyzed): that cache's songs first
    "solo_bonus",               # (solo max, %, fc) -> the solo bonus in a stored score, left out of stars: CH
    "match_by_name",            # (library view, unanalyzed view, info): sheet runs: YARG scores joined by name
)


@dataclasses.dataclass(frozen=True)
class Game:
    key: str                        # 'clonehero', 'yarg', or 'rb3'
    name: str
    star_values: tuple              # every star rating, top first (the rows of the star tables)
    star_names: dict                # YARG & RB3 6 = Gold★

    hooks: object                   # what's particular to this game's report: game_ch, game_yarg or game_rb3 (HOOKS)
    targets: list                   # the star targets, at every level (targets.py)
    cli: str = None                 # 'ch', 'yarg', or 'rb3': the update's command, report file and library_folders game
    profile_setting: str = None     # the setting naming the player profile to report (YARG_PROFILE); None: the
                                    # game has no profiles
    profile: str = None             # that profile, once for_settings has read it (None: the one with the most plays)
    gold_expert_only: bool = False  # the game has no Gold below Expert (RB3): Gold★ counts Expert charts
    song_folders: bool = True       # reads its song folders. False (RB3): any library song with a song id counts
    caption_counts: bool = False    # its caption hook already says where the songs came from (RB3)

    @property
    def command(self):
        return f"python -m d_level {self.cli}"

    # tab headers
    @property
    def title_suffix(self):
        return f" - {self.name}"

    def star_label(self, value):
        return self.star_names.get(value, f"{value}★")

    # the game's own song cache, None without one
    def game_library(self, settings):
        hook = getattr(self.hooks, "game_library", None)
        return hook(settings) if hook is not None else None

    # the solo bonus in a stored score (0: the game's star cutoffs already cover it)
    def solo_bonus(self, solo_max, pct, fc):
        hook = getattr(self.hooks, "solo_bonus", None)
        return hook(solo_max, pct, fc) if hook is not None else 0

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
        return dataclasses.replace(self, profile=profile)

    def report_name(self):
        tag = re.sub(r'[<>:"/\\|?*\s]+', "_", str(self.profile)).strip("._") if self.profile else ""
        return f"{self.cli}_{tag}_report.xlsx" if tag else f"{self.cli}_report.xlsx"

    def read_scores(self, score_path, settings, paths):
        return self.hooks.read_scores(score_path, settings, paths, self.profile)


# a star target
@dataclasses.dataclass(frozen=True)
class Target:
    name: str
    stars: int = None
    fc: bool = False


# the star targets, in tab order
STARS_5, FC = Target("5★", stars=5), Target("FC", fc=True)
TARGETS_CH = [STARS_5, Target("6★", stars=6), Target("7★", stars=7), FC]
TARGETS_YARG = [STARS_5, Target("Gold★", stars=GOLD), FC]
TARGETS_RB3 = [STARS_5, Target("Gold★", stars=GOLD), FC]

CH = Game(key="clonehero", name="Clone Hero", star_values=(7, 6, 5, 4, 3, 2, 1, 0), star_names={},
          hooks=game_ch, targets=TARGETS_CH, cli="ch")
YARG = Game(key="yarg", name="YARG", star_values=(GOLD, 5, 4, 3, 2, 1, 0), star_names={GOLD: "Gold★"},
            hooks=game_yarg, targets=TARGETS_YARG, cli="yarg", profile_setting="YARG_PROFILE")
RB3 = Game(key="rb3", name="Rock Band 3", star_values=(GOLD, 5, 4, 3, 2, 1, 0), star_names={GOLD: "Gold★"},
           hooks=game_rb3, targets=TARGETS_RB3, cli="rb3", gold_expert_only=True, song_folders=False,
           caption_counts=True)
GAMES = {g.cli: g for g in (CH, YARG, RB3)}

for _game in GAMES.values():
    _missing = [name for name in HOOKS if not callable(getattr(_game.hooks, name, None))]
    if _missing:
        raise SetupError(f"{_game.name}: hooks has no {', '.join(_missing)}")
    _broken = [name for name in OPTIONAL_HOOKS
               if hasattr(_game.hooks, name) and not callable(getattr(_game.hooks, name))]
    if _broken:
        raise SetupError(f"{_game.name}: hooks {', '.join(_broken)} isn't a function")


def get(key):
    if isinstance(key, Game):
        return key
    if key not in GAMES:
        raise SetupError(f"expected 'ch', 'yarg' or 'rb3', not {key!r}")
    return GAMES[key]