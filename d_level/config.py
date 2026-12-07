"""
CONFIG: files structure and purpose in pipeline (INPUT/WORKING/OUTPUT) + settings.py load/check

settings.py is read from the install folder, anything missing/unset goes to a default

Where every pipeline file lives:
    settings.py           INPUT    user settings
    snapshots/                     score history files
        clonehero/        INPUT    scoredata_<time>.bin.gz
        yarg_nightly/     INPUT    yarg_<time>.db.gz
        yarg_release/     INPUT    yarg_<time>.db.gz
        yarg/             INPUT    yarg_<time>.db.gz, from a portable YARG download or YARG_DATA_PATH
    working/                       rebuilt when needed / used in production of reports
        library.csv       WORKING  complete library with MD5/SHA and scoring info per game, key input for reports
        unanalyzed.csv    WORKING  songs/charts missing EMHX levels/guitar part
        flags.csv         WORKING  duplicate charts, charts with no notes, copies with different scoring settings
        state.json        WORKING  library status hashed/counts, and the table's version - check for rebuild
    reports/              OUTPUT   ch_report.xlsx, yarg_<profile>_report.xlsx
    caches/               WORKING  the song cache and its parse report: main.pkl, main_errors.csv, rebuilds as needed

The song folders come from Clone Hero's and YARG's own settings (library/folders.py), one library for both games
"""

import dataclasses
import importlib.util
import pathlib
import sys

from d_level import PROJECT_DIR
from d_level.errors import SetupError
from d_level.levels import LEVELS
from d_level.library.fretwork.functions import song_folders
from d_level.yarg.scores_yarg import BUILDS

LIBRARY_GAMES = ("both", "ch", "yarg")

# settings.py is loaded under this module name
SETTINGS_MODULE = "d_level_user_settings"


@dataclasses.dataclass(frozen=True)
class Paths:
    root: pathlib.Path

    @property
    def settings_file(self):
        return self.root / "settings.py"

    @property
    def snapshots(self):
        return self.root / "snapshots"

    @property
    def snapshots_ch(self):
        return self.snapshots / "clonehero"

    @property
    def working(self):
        return self.root / "working"

    @property
    def state_file(self):
        return self.working / "state.json"

    @property
    def reports(self):
        return self.root / "reports"

    @property
    def caches(self):
        return self.root / "caches"

    def cache(self, library="main"):
        return self.caches / f"{library}.pkl"

    def cache_errors(self, library="main"):
        return self.caches / f"{library}_errors.csv"

    def table(self, kind, library="main"):
        return self.working / (f"{kind}.csv" if library == "main" else f"{library}_{kind}.csv")


PATHS = Paths(PROJECT_DIR)

# defaults / overwritten by settings on load
@dataclasses.dataclass(frozen=True)
class Settings:
    LIBRARY_GAMES: str = "both"             # "both", "ch" or "yarg": whose song folders make the library
    CH_PORTABLE_PATH: str = None            # Clone Hero somewhere non-standard (portable, or a moved Documents folder)
    YARG_DATA_PATH: str = None              # YARG's data folder, if non-standard
    YARG_BUILD: str = "auto"                # "auto", "nightly" or "release" (which scores are reported)
    YARG_PROFILE: object = None             # None, a profile name, a list of names, or "all"
    YARG_MIN_PLAYS: int = 20                # "all" reports the profiles with at least this many guitar plays
    YARG_KEEP: int = 5                      # YARG backups kept (the newest n, plus any holding more plays), None/0 all
    WORKING_LEVEL: str = "auto"             # "auto" or a level
    DETAIL_LEVELS: object = "auto"          # "auto", a level, or a list of levels


def _check(settings):
    if settings.LIBRARY_GAMES not in LIBRARY_GAMES:
        raise SetupError(f"settings.py: LIBRARY_GAMES must be \"both\", \"ch\" or \"yarg\", not {settings.LIBRARY_GAMES!r}")
    problem = song_folders.check_location_settings("settings.py", settings.CH_PORTABLE_PATH, settings.YARG_DATA_PATH)
    if problem:
        raise SetupError(problem)
    if settings.WORKING_LEVEL != "auto" and settings.WORKING_LEVEL not in LEVELS:
        raise SetupError(f"settings.py: WORKING_LEVEL {settings.WORKING_LEVEL!r}: expected \"auto\" or one of "
                         f"{', '.join(LEVELS)}")
    detail = settings.DETAIL_LEVELS
    if detail is not None and detail != "auto":
        bad = [lvl for lvl in ([detail] if isinstance(detail, str) else detail) if lvl not in LEVELS]
        if bad:
            raise SetupError(f"settings.py: DETAIL_LEVELS: unknown level(s) {bad}; expected \"auto\" or a list of "
                             f"{', '.join(LEVELS)}")
    profile = settings.YARG_PROFILE
    names = profile if isinstance(profile, (list, tuple)) else [profile]
    if not (profile is None or (names and all(isinstance(n, str) for n in names))):
        raise SetupError("settings.py: YARG_PROFILE must be a profile name, a list of names, \"all\", or None, "
                         f"not {profile!r}")
    minimum = settings.YARG_MIN_PLAYS
    if isinstance(minimum, bool) or not isinstance(minimum, int) or minimum < 1:
        raise SetupError(f"settings.py: YARG_MIN_PLAYS must be a whole number, 1 or more, not {minimum!r}")
    keep = settings.YARG_KEEP
    if keep is not None and (isinstance(keep, bool) or not isinstance(keep, int) or keep < 0):
        raise SetupError(f"settings.py: YARG_KEEP must be a whole number (0 or None keeps every backup), not {keep!r}")
    if settings.YARG_BUILD not in ("auto",) + BUILDS:
        raise SetupError(f"settings.py: YARG_BUILD must be 'auto', 'nightly' or 'release', not {settings.YARG_BUILD!r}")


def _module(path):
    path = pathlib.Path(path or PATHS.settings_file).resolve()
    loaded = sys.modules.get(SETTINGS_MODULE)
    if loaded is not None and pathlib.Path(getattr(loaded, "__file__", "") or "").resolve() == path:
        return loaded
    if not path.is_file():
        raise SetupError(f"settings.py not found at {path}")
    spec = importlib.util.spec_from_file_location(SETTINGS_MODULE, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    sys.modules[SETTINGS_MODULE] = module
    return module


def load_settings(path=None):
    module = _module(path)
    values = {f.name: getattr(module, f.name) for f in dataclasses.fields(Settings) if hasattr(module, f.name)}
    values["YARG_BUILD"] = values.get("YARG_BUILD") or "auto"
    values["LIBRARY_GAMES"] = values.get("LIBRARY_GAMES") or "both"
    settings = Settings(**values)
    _check(settings)
    return settings