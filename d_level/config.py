"""
CONFIG: files structure and purpose in pipeline (INPUT/WORKING/OUTPUT) + settings.py load/check

settings.py is read from the intstall folder, anything missing/unset goes to a default

Where every pipeline file lives:
    settings.py           INPUT    user settings
    snapshots/            INPUT    score history files
        clonehero/                 scoredata_<time>.bin.gz
        yarg_nightly/              yarg_<time>.db.gz
        yarg_release/              yarg_<time>.db.gz
    working/              WORKING  rebuilt when needed / used in production of reports
        library.csv                complete library with MD5/SHA and scoring info per game, key input for reports 
        unanalyzed.csv             songs/charts missing EMHX levels/guitar part
        flags.csv                  d not rising flags
        state.json                 library status hashed/counts - check for rebuild
        yarg_library.csv           separate YARG library when set/needed
    reports/              OUTPUT   clonehero_report.xlsx, yarg_<profile>_report.xlsx
    caches/               WORKING  the song cache and its parse report: main.pkl, main_errors.csv, rebuilds as needed
"""

import dataclasses
import importlib.util
import pathlib
import sys

from d_level import PROJECT_DIR
from d_level.errors import SetupError
from d_level.levels import LEVELS
from d_level.yarg.scores_yarg import BUILDS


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
    LIBRARY_PATH: str = None            # required by the update; None here so a missing one is reported there
    SCOREDATA_PATH: str = None
    YARG_BUILD: str = "auto"            # "auto", "nightly" or "release"
    YARG_SCORES_PATH: str = None
    YARG_PROFILE: object = None         # None, a profile name, a list of names, or "all"
    YARG_MIN_PLAYS: int = 20            # "all" reports the profiles with at least this many guitar plays
    YARG_LIBRARY_PATH: str = None
    WORKING_LEVEL: str = "auto"         # "auto" or a level
    DETAIL_LEVELS: object = "auto"      # "auto", a level, or a list of levels


def _check(settings):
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
    if settings.YARG_BUILD not in ("auto",) + BUILDS:
        raise SetupError(f"settings.py: YARG_BUILD must be 'auto', 'nightly' or 'release', not {settings.YARG_BUILD!r}")


def _module(path, required):
    path = pathlib.Path(path or PATHS.settings_file).resolve()
    loaded = sys.modules.get("settings")
    if loaded is not None and pathlib.Path(getattr(loaded, "__file__", "") or "").resolve() == path:
        return loaded
    if not path.is_file():
        if not required:
            return None
        raise SetupError(f"settings.py not found at {path} - it belongs in the D Level Tracker folder, beside update_ch.bat")
    spec = importlib.util.spec_from_file_location("settings", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    sys.modules["settings"] = module
    return module


def load_settings(path=None, required=True):
    module = _module(path, required)
    values = {f.name: getattr(module, f.name) for f in dataclasses.fields(Settings) if hasattr(module, f.name)}
    values["YARG_BUILD"] = values.get("YARG_BUILD") or "auto"
    settings = Settings(**values)
    _check(settings)
    return settings