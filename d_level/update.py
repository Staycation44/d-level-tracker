"""
UPDATE: the pipeline, inputs -> analysis -> outputs, for one game: run it after a play session, or on a schedule

    python -m d_level ch                                # the Clone Hero update (mirrors update_ch.bat)
    python -m d_level yarg                              # the YARG update (mirrors update_yarg.bat)
    python -m d_level rb3                               # the Rock Band 3 update (mirrors update_rb3.bat)
    python -m d_level yarg --profile Player1 Player2    # these YARG profiles, one report each (or --profile all)
    python -m d_level ch --rebuild                      # rebuild the song cache even if library state is unchanged
    python -m d_level ch --scores FILE                  # a specific score file (no snapshot, its own report file)
    python -m d_level ch --level easy                   # report this level (default: the working level)
    python -m d_level ch -v                             # the full detailed report
    python -m d_level help                              # the command list

This is also the command line: python -m d_level runs main().

STEPS
1.  Song Cache: rebuilt on first run, when missing, cache version changes, or the library changed (via fingerprint) unless locked in settings
2.  Analysis: analyzes the cache when library table missing, from different cache/table version, missing columns/levels
3.  Output: writes the spreadsheet to reports/ & saves a snapshot of the score file when it has changed
    each game's report covers the songs in its own song folders

For >1 YARG profiles (a list or "all") steps 1-2 run once and step 3 runs per profile, printing separate profile-tagged files
"""

import argparse
import dataclasses
import datetime
import pathlib
import sys
import time

from d_level import __version__, console, games, report
from d_level.columns import credit_header
from d_level.config import PATHS, fretwork_sheets, load_settings
from d_level.errors import LevelError, MissingInputError, SetupError
from d_level.levels import LEVELS
from d_level.library import cache, folders, sheets, table
from d_level.library.fretwork.functions import song_folders
from d_level.library.fretwork.parsers import pool
from d_level.progress import join
from d_level.score_model import us_stamp

# the one library the games share (RB3_SONG_PATHS gets its own)
LIBRARY = "main"


# -----------------------------
# song cache and library table
# -----------------------------

def _elapsed(began):
    s = time.time() - began
    return f"{s:.0f}s" if s < 90 else f"{s / 60:.0f} min"

# songs in the cache: the count recorded at build, else the fingerprint's song files
def _song_count(entry, current):
    return (entry or {}).get("songs", current["songs"])

# a game's song folders (RB3: none of its own - its songs are any in the library with a song id)
def _game_roots(game, settings):
    if not game.song_folders:
        return None
    return folders.library_folders(settings).game_roots.get(game.cli)

# songs this game loads that couldn't be read, each counted once (unanalyzed.csv has a row per level)
def _unreadable_songs(game, library, paths, game_roots=None):
    df = table.read_unanalyzed(paths.table("unanalyzed", library))
    if game is not None:
        df = table.rows_for_game(df, game.hooks.GAME, game_roots)
    return df.loc[df["reason"].isin((table.UNREADABLE, table.PARSE_FAILED)), "song_path"].nunique()

# the cache's build date, for the lock notes
def _built_on(entry):
    return str((entry or {}).get("built_at") or "")[:10] or "unknown date"

# the library table is current: analyzed from this cache, by this table version
def _analyzed(latest):
    record = (latest or {}).get("table") or {}
    return record.get("cache_sha256") == latest["sha256"] and record.get("version") == table.TABLE_VERSION

# song cache + library table, up to date
def prepare(game, rebuild=False, settings=None, paths=PATHS, verbose=False, quiet=False):
    settings = settings or load_settings()
    say = (lambda *a: None) if quiet else print
    say(f"D Level Tracker {__version__} - {game.name} update")
    game_library = game.game_library(settings)
    try:
        found = folders.library_folders(settings)
    except SetupError:
        if game.song_folders:
            raise
        found = None
    game_roots = None
    if found is not None:
        say(f"Songs from: {found.source}")
        for note in found.notes:
            say(f"  {note}")
        game_roots = _game_roots(game, settings)
        if game_roots == ():
            raise SetupError(f"No {game.name} song folders found ({song_folders.SETTING[game.cli]} in settings.py)")
    elif game_library is None:
        say("No song folders: every rating comes from the RB3 reference table")      # RB3 needs no library

    # one set of workers for cache build/analysis
    with pool.shared():
        if found is not None:
            _prepare_library(cache.SongLibrary(LIBRARY, found.roots, settings.CACHE_LOCK, "CACHE_LOCK"),
                             rebuild, paths, verbose, quiet, lambda: _unreadable_songs(game, LIBRARY, paths, game_roots))
        if game_library is not None:
            say(f"{game_library.songs} from: {', '.join(game_library.roots)}")
            _prepare_library(game_library, rebuild, paths, verbose, quiet,
                             lambda: _unreadable_songs(None, game_library.name, paths))


# one library's song cache and table: rebuild when the folders changed (unless locked) or the cache is missing
# then re-analyze when the table is out of date, unreadable() counts the songs that couldn't be read
def _prepare_library(lib, rebuild, paths, verbose, quiet, unreadable):
    library, roots = lib.name, lib.roots
    say = (lambda *a: None) if quiet else print
    built = False
    if rebuild:
        reason, current = "rebuild requested", {"songs": 0}
    elif lib.locked:
        reason, current = cache.locked_reason(library, paths, lib.lock_setting), {"songs": 0}
    else:
        reason, current = cache.needs_build(library, roots, paths)
    if reason:
        if not any(pathlib.Path(root).is_dir() for root in roots):
            hint = (f" - or set {lib.lock_setting} = True to use the last cache"
                    if cache.recorded(library, paths) and paths.cache(library).is_file() else "")
            raise SetupError(f"None of these song folders exist: {', '.join(str(r) for r in roots)}{lib.where}{hint}")
        say(f"Building the {lib.label} ({reason}) ...")
        began = time.time()
        try:
            entry = cache.build(library, roots, paths, verbose=verbose, quiet=quiet)
        except cache.BuildError as exc:
            raise cache.BuildError(f"\n{exc}\n") from exc
        say(f"  {_song_count(entry, current):,} songs cached in {_elapsed(began)}")
        built = True
    elif lib.locked:
        entry = cache.recorded(library, paths)
        say(f"{lib.title} locked: {_song_count(entry, current):,} songs, built {_built_on(entry)} "
            f"(--rebuild to refresh)")
    else:
        say(f"{lib.songs} unchanged "
            f"({_song_count(cache.recorded(library, paths), current):,} songs)")

    # Analyze/Table: library csv
    latest = cache.recorded(library, paths)
    if built or not _analyzed(latest) or table.table_stale(library, paths):
        say(f"Analyzing {lib.charts} ...")
        began = time.time()
        charts = table.run(library, paths=paths)
        unread = unreadable()
        say(f"  {charts:,} charts in {_elapsed(began)}"
            + (f" ({unread:,} songs couldn't be read: see working/{paths.table('unanalyzed', library).name})"
               if unread else ""))


# -----------
# the report
# -----------

# Graphs tab caption
def caption_for(game, scores, level, now=None, lock_note=None, sheet_counts=None):
    now = now or datetime.datetime.now()
    from_sheets = f"{sheet_counts[0]:,} from sheet, {sheet_counts[1]:,} from cache" if sheet_counts else None
    parts = [game.hooks.caption(scores.info, level), from_sheets, f"Report {us_stamp(now)} (v{__version__})",
             lock_note, scores.note]
    return "   |   ".join(p for p in parts if p)


# songs from fretwork sheets, songs from the cache
def _sheet_counts(library, level):
    at = library[library["level"] == level]
    from_sheet = table.is_sheet_row(at)
    return at.loc[from_sheet, "song_path"].nunique(), at.loc[~from_sheet, "song_path"].nunique()


# FRETWORK_SHEETS: charts merged into the library and unanalyzed tables
def _with_sheets(game, library_rows, unanalyzed_rows, settings, game_tables, quiet):
    found, skipped = sheets.load(settings)
    library_rows, unanalyzed_rows, merged = sheets.merge(game.cli, library_rows, unanalyzed_rows, found,
                                                         _game_roots(game, settings),
                                                         game_tables[0] if game_tables else None)
    if not quiet:
        print("\n".join(console.sheet_lines(merged, skipped)))
    return library_rows, unanalyzed_rows, merged

# the report for one game (and YARG profile): library table + scores -> reports/<game>_report.xlsx
def report_run(game, score_path=None, paths=PATHS, settings=None, level=None, profile=games.UNSET, quiet=False):
    settings = settings or load_settings()
    game = games.get(game).for_settings(settings, profile)
    library_path = paths.table("library", LIBRARY)
    if not library_path.exists() and game.song_folders:       # RB3 can rate from its reference table alone
        raise MissingInputError(f"Library table not found at {library_path} - run: {game.command}")
    report_path = paths.reports / game.report_name()
    if score_path:
        report_path = report_path.with_name(f"{report_path.stem}_{pathlib.Path(score_path).stem}.xlsx")

    # scores first for YARG cutoffs
    scores = game.read_scores(score_path, settings, paths)
    library_rows = _read_library(library_path)
    unanalyzed_rows = table.read_unanalyzed(paths.table("unanalyzed", LIBRARY))
    game_library = game.game_library(settings)
    game_tables = _game_tables(game_library, paths) if game_library is not None else None
    merged = None
    if fretwork_sheets(settings):
        library_rows, unanalyzed_rows, merged = _with_sheets(game, library_rows, unanalyzed_rows, settings,
                                                             game_tables, quiet)
    if game_tables is not None:
        library_rows, unanalyzed_rows = game.hooks.with_game_songs(library_rows, unanalyzed_rows, *game_tables)
    library, unanalyzed = game.hooks.library_view(library_rows, unanalyzed_rows, _game_roots(game, settings),
                                                   scores.info)
    name_matches = []
    match_by_name = getattr(game.hooks, "match_by_name", None)
    if merged is not None and match_by_name is not None:
        library, name_matches = match_by_name(library, unanalyzed, scores.info)
        if name_matches and not quiet:
            print(console.name_match_line(name_matches))
    if library.empty:
        raise MissingInputError(f"No {game.name} charts in the song library yet (add songs to your song folders, "
                                f"then run {game.command} again)")
    library = join.with_credit(library, settings.CHART_DISPLAY)
    history = game.hooks.history(scores)

    locks = ["Song cache locked (--rebuild to add new songs)" if settings.CACHE_LOCK else None,
             f"{game_library.title} locked (--rebuild to add new songs)"
             if game_library is not None and game_library.locked else None]
    lock_note = "   |   ".join(n for n in locks if n) or None


    def caption(level):
        sheet_counts = _sheet_counts(library, level) if merged is not None and not game.caption_counts else None
        sheet_counts = sheet_counts if sheet_counts and sheet_counts[0] else None
        return caption_for(game, scores, level, lock_note=lock_note, sheet_counts=sheet_counts)

    result = report.build_report(library, unanalyzed, scores.score_file, level or settings.WORKING_LEVEL, report_path,
                                 caption, warning=scores.warning, history=history, game=game, info=scores.info,
                                 detail_levels=settings.DETAIL_LEVELS, quiet=quiet, rating=settings.RATING,
                                 credit=credit_header(settings.CHART_DISPLAY, game.cli),
                                 min_gain=settings.MIN_DD_GAIN)
    if merged is not None:
        notes = console.sheet_detail_lines(merged) + console.name_match_detail_lines(name_matches)
        result = dataclasses.replace(result, notes=tuple(notes))
    return result

# a game library's library and unanalyzed tables, None before its first build
def _game_tables(lib, paths):
    path = paths.table("library", lib.name)
    if not path.exists():
        return None
    return table.read_library(path), table.read_unanalyzed(paths.table("unanalyzed", lib.name))

# the library table
def _read_library(path):
    if path.exists():
        return table.read_library(path)
    import pandas as pd
    return pd.DataFrame(columns=["song_path", "level", "rb_song_id"])


# spreadsheet output
def produce(game, score_path, settings, paths, verbose, quiet, level, profile=games.UNSET):
    say = (lambda *a: None) if quiet else print
    result = report_run(game, score_path, paths=paths, settings=settings, level=level, profile=profile, quiet=quiet)
    for line in console.result_lines(result, game, settings):
        say(line)
    if verbose:
        for line in console.detail_lines(result, game):
            print(line)
    return result


# ----------
# an update
# ----------

# game (CH/YARG) -> pipeline -> report output
def run_profiles(game, rebuild=False, score_path=None, settings=None, paths=PATHS, verbose=False, quiet=False,
                 level=None):
    settings = settings or load_settings()
    game = games.get(game)
    names = game.profiles(settings, score_path, paths)
    say = (lambda *a: None) if quiet else print
    prepare(game, rebuild, settings, paths, verbose, quiet)
    done, failed = [], []
    for name in names:
        if len(names) > 1:
            say(f"\nProfile {name}")
        try:
            done.append((name, produce(game, score_path, settings, paths, verbose, quiet, level, name)))
        except LevelError as exc:
            if len(names) == 1:
                raise
            failed.append((name, exc))
            say(f"  skipped: {exc}")
    if not done:
        raise failed[0][1]
    return done, failed


# -------------
# command line
# -------------

USAGE = """usage: python -m d_level ch | yarg | rb3 [options]

  ch          Rebuild the song cache if library changed, analyze, write the spreadsheet for Clone Hero
  yarg        Rebuild the song cache if library changed, analyze, write the spreadsheet for YARG
  rb3         The same for Rock Band 3, from its save (RB3_SAVE_PATH in settings.py)
  help        this message
  --version   the tracker's version

options (python -m d_level ch -h for details): --rebuild, --scores FILE, --level LEVEL, -v
yarg also takes --profile NAME [NAME ...] or --profile all"""


def parser(game):
    p = argparse.ArgumentParser(prog=f"python -m d_level {game}",
                                description=f"The {games.get(game).name} update: rebuild the song cache if the library "
                                            "changed, then analyze and write that game's progress spreadsheet to reports/")
    p.add_argument("--rebuild", action="store_true", help="rebuild the cache even if the library looks unchanged "
                                                          "(or CACHE_LOCK is on)")
    p.add_argument("--scores", default=None, help="report this score file instead of the live one (no snapshot): "
                                                  "Clone Hero's scoredata.bin, YARG's scores.db, or a Rock Band 3 "
                                                  "save")
    p.add_argument("--level", default=None, choices=LEVELS,
                   help="which level to report (default: the working level you've been playing. "
                        "WORKING_LEVEL in settings.py)")
    if game == "yarg":
        p.add_argument("--profile", nargs="+", metavar="NAME", default=None,
                       help="the YARG profile(s) to report, one spreadsheet each: names, or \"all\" for every "
                            "profile with 20+ guitar plays (default: YARG_PROFILE in settings.py, else "
                            "the profile with the most guitar plays)")
    p.add_argument("-v", "--verbose", action="store_true", help="show the full detail of every step")
    return p


# a problem the user can fix is printed
def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("help", "-h", "--help"):
        print(USAGE)
        if not argv:
            raise SystemExit("\nChoose a run: python -m d_level ch, python -m d_level yarg, or python -m d_level rb3")
        return
    if argv[0] in ("--version", "-V"):
        print(f"D Level Tracker {__version__}")
        return
    game = argv[0]
    if game not in games.GAMES:
        raise SystemExit(f"unknown command {game!r}\n\n{USAGE}")
    args = parser(game).parse_args(argv[1:])
    try:
        settings = load_settings()
        chosen = getattr(args, "profile", None)
        if chosen and any(name.strip().lower() == "all" for name in chosen):
            chosen = ["all"]                        # "all" covers any names given with it
        if chosen:
            settings = dataclasses.replace(settings, YARG_PROFILE=chosen[0] if len(chosen) == 1 else chosen)
        done, failed = run_profiles(game, args.rebuild, args.scores, settings, verbose=args.verbose,
                                    level=args.level)
    except LevelError as exc:
        raise SystemExit(str(exc))
    if failed:
        names = ", ".join(str(name) for name, _exc in failed)
        raise SystemExit(f"\n{len(failed)} of {len(done) + len(failed)} profiles couldn't be reported: {names}")