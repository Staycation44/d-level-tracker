"""
FOLDERS: the song folders the Tracker reads - the only place they're read

    LIBRARY_GAMES = "both"    Clone Hero's folders + YARG's folders (every YARG build), one library
                    "ch"      Clone Hero's only
                    "yarg"    YARG's only
    OVERRIDE_LIBRARY_PATH     these folder(s) instead (Advanced, for testing - scores only match songs the games load)

The games' own settings files are read by the bundled fretwork's song_folders.py:
    Clone Hero   settings.ini [directories] pathN (+ its Songs folder) - CH_PORTABLE_PATH for a non-standard install
    YARG         settings.json SongFolders - YARG_DATA_PATH for a non-standard data folder

library_folders(settings) -> Library:
    roots        every listed folder (resolved, duplicates and nested folders dropped), missing ones included
    present      the ones that exist: what's walked (a missing folder is treated as deleted)
    game_roots   {game: its own listed folders, resolved} - which songs count for which game (table.rows_for_game)
                 None for a game when every song counts for it (one game, or OVERRIDE_LIBRARY_PATH)
    notes        one-line notes: a game skipped, a song folder not found
    source       how the source is shown: "Clone Hero + YARG", or "OVERRIDE_LIBRARY_PATH (settings.py)"

Read once per run (memoized), so both steps of an update see the same folders
"""

import dataclasses
import pathlib

from d_level.errors import SetupError
from d_level.library.fretwork.functions import library_walk, song_folders

GAMES_FOR = {"both": ("ch", "yarg"), "ch": ("ch",), "yarg": ("yarg",)}
OVERRIDE_SOURCE = "OVERRIDE_LIBRARY_PATH (settings.py)"


@dataclasses.dataclass(frozen=True)
class Library:
    roots: tuple
    present: tuple
    game_roots: dict
    notes: tuple
    source: str


_MEMO = {}


def _key(settings):
    override = settings.OVERRIDE_LIBRARY_PATH
    return (settings.LIBRARY_GAMES, tuple(override) if isinstance(override, (list, tuple)) else override,
            settings.CH_PORTABLE_PATH, settings.YARG_DATA_PATH)


def clear():
    _MEMO.clear()


def library_folders(settings):
    key = _key(settings)
    if key not in _MEMO:
        _MEMO[key] = _read(settings)
    return _MEMO[key]


def _read(settings):
    override = settings.OVERRIDE_LIBRARY_PATH
    notes = []
    if override:
        listed = [override] if isinstance(override, (str, pathlib.PurePath)) else list(override)
        game_roots = {"ch": None, "yarg": None}
        source = OVERRIDE_SOURCE
    else:
        games = GAMES_FOR[settings.LIBRARY_GAMES]
        _found, located = song_folders.locate(games, "settings.py", settings.CH_PORTABLE_PATH,
                                              settings.YARG_DATA_PATH)
        if located.error:
            raise SetupError(located.error)
        notes.extend(located.notes)
        listed = [folder for game in games for folder in located.folders.get(game, ())]
        if len(games) == 1:
            game_roots = {"ch": None, "yarg": None}
        else:
            game_roots = {game: tuple(pathlib.Path(f).resolve() for f in located.folders.get(game, ()))
                          for game in games}
        source = song_folders.games_label(games)
    roots = tuple(library_walk.library_roots(listed))
    present = []
    for root in roots:
        if root.is_dir():
            present.append(root)
        else:
            notes.append(f"Song folder not found, skipped: {root}")
    if not present:
        raise SetupError("No song folders found\n" + "\n".join(f"  {n}" for n in notes if "not found" in n)
                         + "\nAdd song folders in Clone Hero or YARG - installed somewhere else: set CH_PORTABLE_PATH "
                           "or YARG_DATA_PATH in settings.py")
    return Library(roots, tuple(present), game_roots, tuple(notes), source)