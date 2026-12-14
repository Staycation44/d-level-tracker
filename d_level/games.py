"""
GAMES:

a Clone Hero update (python -m d_level ch)
    OR
a YARG update (python -m d_level yarg)
    OR
a Rock Band 3 update (python -m d_level rb3)

Each game's scores are matched on that game's keys (CH and YARG checksums, RB3 song ids) and scored by its scoring
rules through its view of the library: clonehero/game_ch.py, yarg/game_yarg.py and rb3/game_rb3.py define these

What a game has to provide is written down below (HOOKS, SCORING) and checked when this module is imported
a game module missing a piece fails at start-up, by name, rather than part-way through a report
"""

import dataclasses
import re

from d_level.clonehero import game_ch, scoring_ch
from d_level.errors import SetupError
from d_level.progress import targets
from d_level.rb3 import game_rb3, scoring_rb3
from d_level.yarg import game_yarg, scoring_yarg
from d_level.yarg.scores_yarg import GOLD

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
    "with_rb3_songs",           # (library, unanalyzed, rb3 library, rb3 unanalyzed): RB3's own song cache first
    "match_by_name",            # (library view, unanalyzed view, info): sheet runs: YARG scores joined by name
)

# Game.scoring (scoring_ch / scoring_yarg / scoring_rb3): the scoring rules the report reads
SCORING = (
    "next_star_gap",            # (detail row) -> points to the next star, or None
    "solo_bonus_estimate",      # (solo bonus max, %, fc) -> points to take off a score before comparing with stars
)


@dataclasses.dataclass(frozen=True)
class Game:
    key: str                        # 'clonehero', 'yarg', or 'rb3'
    name: str
    star_values: tuple              # every star rating, top first (the rows of the star tables)
    star_names: dict                # ratings shown by name rather than "n★": YARG's 6 is Gold

    scoring: object                 # this game's scoring rules: scoring_ch, scoring_yarg or scoring_rb3 (SCORING)
    hooks: object                   # what's particular to this game's report: game_ch, game_yarg or game_rb3 (HOOKS)
    targets: list                   # the star targets at Expert (targets.py)
    cli: str = None                 # 'ch', 'yarg', or 'rb3': the update's command, report file and library_folders game
    profile_setting: str = None     # the setting naming the player profile to report (YARG_PROFILE); None: the
                                    # game has no profiles
    profile: str = None             # that profile, once for_settings has read it (None: the one with the most plays)

    @property
    def command(self):
        return f"python -m d_level {self.cli}"

    # tab headers
    @property
    def title_suffix(self):
        return f" - {self.name}"

    def star_label(self, value):
        return self.star_names.get(value, f"{value}★")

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


CH = Game(key="clonehero", name="Clone Hero", star_values=(7, 6, 5, 4, 3, 2, 1, 0), star_names={},
          scoring=scoring_ch, hooks=game_ch,
          targets=targets.TARGETS_CH, cli="ch")
YARG = Game(key="yarg", name="YARG", star_values=(GOLD, 5, 4, 3, 2, 1, 0), star_names={GOLD: "Gold"},
            scoring=scoring_yarg, hooks=game_yarg,
            targets=targets.TARGETS_YARG, cli="yarg", profile_setting="YARG_PROFILE")
RB3 = Game(key="rb3", name="Rock Band 3", star_values=(GOLD, 5, 4, 3, 2, 1, 0), star_names={GOLD: "Gold"},
           scoring=scoring_rb3, hooks=game_rb3,
           targets=targets.TARGETS_YARG, cli="rb3")
GAMES = {g.cli: g for g in (CH, YARG, RB3)}

for _game in GAMES.values():
    for _part, _needed in (("hooks", HOOKS), ("scoring", SCORING)):
        _missing = [name for name in _needed if not callable(getattr(getattr(_game, _part), name, None))]
        if _missing:
            raise SetupError(f"{_game.name}: {_part} has no {', '.join(_missing)}")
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