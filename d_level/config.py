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
        rb3/              INPUT    rb3_<time>.json.gz, the results read from a Rock Band 3 save (RB3_SAVE_PATH)
    working/                       rebuilt when needed / used in production of reports
        library.csv       WORKING  complete library with MD5/SHA and scoring info per game, key input for reports
        unanalyzed.csv    WORKING  songs/charts missing EMHX levels/guitar part
        state.json        WORKING  library status hashed/counts, and the table's version - check for rebuild
    reports/              OUTPUT   ch_report.xlsx, yarg_<profile>_report.xlsx, rb3_report.xlsx
    caches/               WORKING  the song cache and its parse report: main.pkl, main_errors.csv, rebuilds as needed

The song folders come from Clone Hero's and YARG's settings (library/folders.py), one library for both games
Rock Band 3 rates from that library, its reference table, and its own song cache when RB3_SONG_PATHS is set
"""

import dataclasses
import importlib.util
import math
import pathlib
import sys
import traceback
import warnings

from d_level import PROJECT_DIR
from d_level.errors import SetupError
from d_level.levels import LEVELS
from d_level.library.fretwork.functions import song_folders

LIBRARY_GAMES = ("both", "ch", "yarg")
YARG_BUILDS = ("nightly", "release")
RB3_VARIANTS = ("rb3dx", "vanilla")
CHART_DISPLAYS = ("charter", "source")

# what the report includes
RATINGS = ("both", "d_level", "dd")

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
    LIBRARY_GAMES: str = "both"             # "both", "ch", or "yarg": library definition
    CH_PORTABLE_PATH: str = None            # Clone Hero somewhere non-standard
    YARG_DATA_PATH: str = None              # YARG's data folder, if non-standard
    YARG_BUILD: str = "auto"                # "auto", "nightly", or "release" (which scores are reported)
    YARG_PROFILE: object = None             # None, a profile name, a list of names, or "all"
    YARG_KEEP: int = 5                      # YARG backups kept
    WORKING_LEVEL: str = "auto"             # "auto" or a level
    DETAIL_LEVELS: object = "auto"          # "auto", a level, or a list of levels
    CACHE_LOCK: bool = False                # True: reuse the song cache without checking the song folders
    RATING: str = "both"                    # "both", "d_level" or "dd" for the report
    MIN_DD_GAIN: float = 1.0                # dd gains and dd stretch: the least dd a chart must add to be listed
    RB3_SAVE_PATH: str = None               # the RB3 save: RPCS3 / PS3 SAVE.DAT, or an Xbox 360 band3/save.dat
    RB3_VARIANT: str = "rb3dx"              # "rb3dx" or "vanilla": the charts the reference table rates
    RB3_SONG_PATHS: object = None           # None, or a folder / list of folders of RB3 songs for separate cache
    RB3_CACHE_LOCK: bool = False            # True: reuse the RB3 song cache without checking RB3_SONG_PATHS
    CHART_DISPLAY: str = "charter"          # "charter" or "source": what the lists show beside each chart
    SPEEDUPS: bool = True                   # False: results above 100% speed are left out (CH / YARG)
    FRETWORK_SHEETS: object = None          # None, or a fretwork analyze spreadsheet / list of them (full paths)


# the fix for a Windows path in plain quotes
RAW_PATH_HINT = "put r in front of its quotes, r\"C:\\...\" (or use forward slashes, \"C:/...\")"

# the settings that hold paths:
PATH_SETTINGS = ("CH_PORTABLE_PATH", "YARG_DATA_PATH", "RB3_SAVE_PATH", "RB3_SONG_PATHS", "FRETWORK_SHEETS")
_CONTROL = {"\n": "\\n", "\t": "\\t", "\r": "\\r", "\a": "\\a", "\b": "\\b", "\f": "\\f", "\v": "\\v",
            "\0": "\\0"}


# a path setting whose text holds a control character
def _mangled_path(settings):
    for name in PATH_SETTINGS:
        for text in _path_list(getattr(settings, name)) or ():
            found = next((shown for ch, shown in _CONTROL.items() if ch in text), None)
            if found:
                return (f"settings.py: {name} has a backslash Python reads as a special character ({found}): "
                        f"{RAW_PATH_HINT}")
    return None


TEXT_SETTINGS = ("CH_PORTABLE_PATH", "YARG_DATA_PATH", "RB3_SAVE_PATH")
SWITCHES = ("CACHE_LOCK", "RB3_CACHE_LOCK", "SPEEDUPS")
ONE_OF = {"LIBRARY_GAMES": LIBRARY_GAMES, "YARG_BUILD": ("auto", *YARG_BUILDS), "WORKING_LEVEL": ("auto", *LEVELS),
          "RATING": RATINGS, "RB3_VARIANT": RB3_VARIANTS, "CHART_DISPLAY": CHART_DISPLAYS}


def _must(name, what, value):
    return SetupError(f"settings.py: {name} must be {what}, not {value!r}")


def _check(settings):
    for name in TEXT_SETTINGS:
        if not isinstance(value := getattr(settings, name), (str, type(None))):
            raise _must(name, "a path in quotes, or None", value)
    for name in SWITCHES:
        if not isinstance(value := getattr(settings, name), bool):
            raise _must(name, "True or False", value)
    for name, allowed in ONE_OF.items():
        if (value := getattr(settings, name)) not in allowed:
            quoted = [f'"{v}"' for v in allowed]
            raise _must(name, f"{', '.join(quoted[:-1])} or {quoted[-1]}", value)
    problem = _mangled_path(settings) or song_folders.check_location_settings(
        "settings.py", settings.CH_PORTABLE_PATH, settings.YARG_DATA_PATH)
    if problem:
        raise SetupError(problem)
    detail = settings.DETAIL_LEVELS
    chosen = detail if isinstance(detail, (list, tuple)) else [detail]
    if detail not in (None, "auto") and any(lvl not in LEVELS for lvl in chosen):
        raise _must("DETAIL_LEVELS", f"\"auto\", a level or a list of levels ({', '.join(LEVELS)})", detail)
    profile = settings.YARG_PROFILE
    names = profile if isinstance(profile, (list, tuple)) else [profile]
    if not (profile is None or (names and all(isinstance(n, str) for n in names))):
        raise _must("YARG_PROFILE", "a profile name, a list of names, \"all\", or None", profile)
    keep = settings.YARG_KEEP
    if keep is not None and (isinstance(keep, bool) or not isinstance(keep, int) or keep < 0):
        raise _must("YARG_KEEP", "a whole number (0 or None keeps every backup)", keep)
    least = settings.MIN_DD_GAIN
    if isinstance(least, bool) or not isinstance(least, (int, float)) or not math.isfinite(least) or least < 0:
        raise _must("MIN_DD_GAIN", "a number, 0 or higher", least)
    if rb3_song_paths(settings) is None:
        raise _must("RB3_SONG_PATHS", "None, a folder in quotes, or a list of folders", settings.RB3_SONG_PATHS)
    if fretwork_sheets(settings) is None:
        raise _must("FRETWORK_SHEETS", "None, a spreadsheet's full path in quotes, or a list of them",
                    settings.FRETWORK_SHEETS)


def _path_list(value):
    if value is None:
        return []
    items = [value] if isinstance(value, str) else value
    if not isinstance(items, (list, tuple)) or not all(isinstance(p, str) and p.strip() for p in items):
        return None
    return [p.strip() for p in items]


def rb3_song_paths(settings):
    return _path_list(settings.RB3_SONG_PATHS)


def fretwork_sheets(settings):
    return _path_list(settings.FRETWORK_SHEETS)


def _module(path):
    path = pathlib.Path(path or PATHS.settings_file).resolve()
    loaded = sys.modules.get(SETTINGS_MODULE)
    if loaded is not None and pathlib.Path(getattr(loaded, "__file__", "") or "").resolve() == path:
        return loaded
    if not path.is_file():
        raise SetupError(f"settings.py not found at {path}")
    spec = importlib.util.spec_from_file_location(SETTINGS_MODULE, path)
    module = importlib.util.module_from_spec(spec)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SyntaxWarning)
            spec.loader.exec_module(module)
    except SyntaxError as exc:
        raise SetupError(_syntax_message(exc)) from None
    except Exception as exc:
        raise SetupError(_run_message(exc)) from None
    sys.modules[SETTINGS_MODULE] = module
    return module


# a settings.py that isn't valid Python
def _syntax_message(exc):
    where = f"settings.py line {exc.lineno}" if exc.lineno else "settings.py"
    line = (exc.text or "").strip()
    shown = f"\n    {line}" if line else ""
    if "unicodeescape" in str(exc.msg):
        return f"{where}: a Windows path needs {RAW_PATH_HINT.removeprefix('put ')}{shown}"
    if "unterminated string" in str(exc.msg):
        return f"{where}: a value in quotes is missing its closing quote{shown}"
    return f"{where}: {exc.msg}{shown}"


# settings.py ran into an error
def _run_message(exc):
    frames = traceback.extract_tb(exc.__traceback__)
    where = f"settings.py line {frames[-1].lineno}" if frames else "settings.py"
    if isinstance(exc, NameError):
        name = getattr(exc, "name", None) or ""
        if name.lower() in ("true", "false", "none"):
            return f"{where}: {name} needs a capital letter: {name.capitalize()}"
        return f"{where}: {name or 'a value'} isn't a setting value - put text values in quotes (\"{name}\")"
    return f"{where}: {type(exc).__name__}: {exc}"


# settings, read in any capitalization
CHOICES = (*ONE_OF, "DETAIL_LEVELS")


def _lower(value):
    if isinstance(value, str):
        return value.strip().lower()
    if isinstance(value, (list, tuple)):
        return [v.strip().lower() if isinstance(v, str) else v for v in value]
    return value


def load_settings(path=None):
    module = _module(path)
    values = {f.name: getattr(module, f.name) for f in dataclasses.fields(Settings) if hasattr(module, f.name)}
    values["YARG_BUILD"] = values.get("YARG_BUILD") or "auto"
    values["LIBRARY_GAMES"] = values.get("LIBRARY_GAMES") or "both"
    values["RB3_VARIANT"] = values.get("RB3_VARIANT") or "rb3dx"
    for name in CHOICES:
        if name in values:
            values[name] = _lower(values[name])
    settings = Settings(**values)
    _check(settings)
    return settings