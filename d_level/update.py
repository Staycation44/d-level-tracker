"""
UPDATE: the pipeline, inputs -> analysis -> outputs, for one game: run it after a play session, or on a schedule

    python -m d_level ch                                # the Clone Hero update (mirrors update_ch.bat)
    python -m d_level yarg                              # the YARG update (mirrors update_yarg.bat)
    python -m d_level rb3                               # the Rock Band 3 update (mirrors update_rb3.bat)
    python -m d_level yarg --profile Player1 Player2    # these YARG profiles, one report each (or --profile all)
    python -m d_level ch --rebuild                      # rebuild the song cache even if library state is unchanged
    python -m d_level ch --scores FILE                  # report a specific score file (no snapshot)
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
from d_level.config import PATHS, load_settings, rb3_song_paths
from d_level.errors import LevelError, MissingInputError, SetupError
from d_level.levels import LEVELS
from d_level.library import cache, folders, sheets, table
from d_level.library.fretwork.functions import song_folders
from d_level.library.fretwork.parsers import pool
from d_level.progress import session
from d_level.score_model import us_stamp

# the one library both games share or RB3_SONG_PATHS RB3 cache when set
LIBRARY = "main"
RB3_LIBRARY = "rb3"


def _elapsed(began):
    s = time.time() - began
    return f"{s:.0f}s" if s < 90 else f"{s / 60:.0f} min"

# songs in the cache: the count recorded at build, else the fingerprint's song files
def _song_count(entry, current):
    return (entry or {}).get("songs", current["songs"])

# a game's song folders (RB3: none of its own - its songs are any in the library with a song id)
def _game_roots(game, settings):
    if game.cli == "rb3":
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
    rb3_roots = rb3_song_paths(settings) if game.cli == "rb3" else []
    try:
        found = folders.library_folders(settings)
    except SetupError:
        if game.cli != "rb3":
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
    elif not rb3_roots:
        say("No song folders: every rating comes from the RB3 reference table")      # RB3 needs no library

    # one set of workers for cache build/analysis
    with pool.shared():
        if found is not None:
            _prepare_library(LIBRARY, found.roots, settings.CACHE_LOCK, "CACHE_LOCK",
                             rebuild, paths, verbose, quiet, lambda: _unreadable_songs(game, LIBRARY, paths, game_roots))
        if rb3_roots:
            say(f"Rock Band 3 songs from: {', '.join(rb3_roots)}")
            _prepare_library(RB3_LIBRARY, rb3_roots, settings.RB3_CACHE_LOCK,
                             "RB3_CACHE_LOCK", rebuild, paths, verbose, quiet,
                             lambda: _unreadable_songs(None, RB3_LIBRARY, paths), label="RB3 song cache")


# one library's song cache and table: rebuild when the folders changed (unless locked) or the cache is missing
# then re-analyze when the table is out of date, unreadable() counts the songs that couldn't be read
def _prepare_library(library, roots, locked, setting, rebuild, paths, verbose, quiet, unreadable,
                     label="song cache"):
    say = (lambda *a: None) if quiet else print
    built = False
    if rebuild:
        reason, current = "rebuild requested", {"songs": 0}
    elif locked:
        reason, current = cache.locked_reason(library, paths, setting), {"songs": 0}
    else:
        reason, current = cache.needs_build(library, roots, paths)
    if reason:
        if not any(pathlib.Path(root).is_dir() for root in roots):
            where = " (RB3_SONG_PATHS in settings.py)" if library == RB3_LIBRARY else ""
            hint = (f" - or set {setting} = True to use the last cache"
                    if cache.recorded(library, paths) and paths.cache(library).is_file() else "")
            raise SetupError(f"None of these song folders exist: {', '.join(str(r) for r in roots)}{where}{hint}")
        say(f"Building the {label} ({reason}) ...")
        began = time.time()
        try:
            entry = cache.build(library, roots, paths, verbose=verbose, quiet=quiet)
        except cache.BuildError as exc:
            raise cache.BuildError(f"\n{exc}\n") from exc
        say(f"  {_song_count(entry, current):,} songs cached in {_elapsed(began)}")
        built = True
    elif locked:
        entry = cache.recorded(library, paths)
        say(f"{label[0].upper()}{label[1:]} locked: {_song_count(entry, current):,} songs, built {_built_on(entry)} "
            f"(--rebuild to refresh)")
    else:
        say(f"{'Library' if library == LIBRARY else 'Rock Band 3 songs'} unchanged "
            f"({_song_count(cache.recorded(library, paths), current):,} songs)")

    # Analyze/Table: library csv
    latest = cache.recorded(library, paths)
    if built or not _analyzed(latest) or table.table_stale(library, paths):
        say("Analyzing charts ..." if library == LIBRARY else "Analyzing Rock Band 3 charts ...")
        began = time.time()
        summary = table.run(library, paths=paths, quiet=not verbose)
        unread = unreadable()
        say(f"  {summary['rows']:,} charts in {_elapsed(began)}"
            + (f" ({unread:,} songs couldn't be read: see working/{paths.table('unanalyzed', library).name})"
               if unread else ""))

# Charts tab caption
def caption_for(game, scores, level, now=None, lock_note=None, sheet_counts=None):
    now = now or datetime.datetime.now()
    from_sheets = f"{sheet_counts[0]:,} from sheet, {sheet_counts[1]:,} from cache" if sheet_counts else None
    parts = [game.hooks.caption(scores.info, level), from_sheets, f"Report {us_stamp(now)} (v{__version__})",
             lock_note, scores.note]
    return "   |   ".join(p for p in parts if p)


# charts from fretwork sheets, charts from the cache
def _sheet_counts(library, level):
    at = library[library["level"] == level]
    from_sheet = table.is_sheet_row(at)
    return at.loc[from_sheet, "song_path"].nunique(), at.loc[~from_sheet, "song_path"].nunique()


# FRETWORK_SHEETS: charts merged into the library and unanalyzed tables
def _with_sheets(game, own, own_missing, settings, paths, rb3_tables, quiet):
    found, skipped = sheets.load(settings, paths)
    rb3_library = rb3_tables[0] if rb3_tables else None
    own, own_missing, merged = sheets.merge(game.cli, own, own_missing, found, _game_roots(game, settings),
                                            rb3_library)
    merged.skipped = skipped
    if not quiet:
        for line in [*skipped, merged.line(), *merged.warnings()]:
            print(line)
    return own, own_missing, merged

# the report for one game (and YARG profile): library table + scores -> reports/<game>_report.xlsx
def report_run(game, score_path=None, paths=PATHS, settings=None, level=None, profile=games.UNSET, quiet=False):
    settings = settings or load_settings()
    game = games.get(game).for_settings(settings, profile)
    library_path = paths.table("library", LIBRARY)
    if not library_path.exists() and game.cli != "rb3":       # RB3 can rate from its reference table alone
        raise MissingInputError(f"Library table not found at {library_path} - run: {game.command}")
    report_path = paths.reports / game.report_name()

    # scores first for YARG cutoffs
    scores = game.read_scores(score_path, settings, paths)
    own, own_missing = _read_library(library_path), table.read_unanalyzed(paths.table("unanalyzed", LIBRARY))
    rb3_tables = _rb3_tables(paths) if game.cli == "rb3" and rb3_song_paths(settings) else None
    merged = None
    if sheets.sheet_paths(settings):
        own, own_missing, merged = _with_sheets(game, own, own_missing, settings, paths, rb3_tables, quiet)
        if isinstance(scores.info, dict):
            scores.info["fretwork_sheets"] = True       # RB3's caption splits its own songs into sheet and cache
    if game.cli == "rb3" and rb3_song_paths(settings):
        own, own_missing = game.hooks.with_rb3_songs(own, own_missing, *(rb3_tables or (None, None)))
    library, unanalyzed = game.hooks.library_view(own, own_missing, _game_roots(game, settings), scores.info)
    name_matches = None
    match_by_name = getattr(game.hooks, "match_by_name", None)
    if merged is not None and match_by_name is not None:          # sheet runs only
        library, name_matches = match_by_name(library, unanalyzed, scores.info)
        if name_matches and not quiet:
            print(f"  {len(name_matches):,} scores matched by title, artist and charter")
    if library.empty:
        raise MissingInputError(f"No {game.name} charts in the song library yet (add songs to your song folders, "
                                f"then run {game.command} again)")
    history = game.hooks.history(scores)
    level, detail_levels = session.report_levels(settings, history.files(scores.score_file), level)
    locks = ["Song cache locked (--rebuild to add new songs)" if settings.CACHE_LOCK else None,
             "RB3 song cache locked (--rebuild to add new songs)"
             if game.cli == "rb3" and settings.RB3_CACHE_LOCK and rb3_song_paths(settings) else None]
    lock_note = "   |   ".join(n for n in locks if n) or None
    sheet_counts = _sheet_counts(library, level) if merged is not None and game.cli != "rb3" else None
    caption = caption_for(game, scores, level, lock_note=lock_note, sheet_counts=sheet_counts)
    result = report.build_report(library, unanalyzed, scores.score_file, level, report_path, caption,
                                 warning=scores.warning, history=history, game=game, info=scores.info,
                                 detail_levels=detail_levels, quiet=quiet, rating=settings.RATING)
    if merged is not None:
        result = dataclasses.replace(result, sheet_lines=tuple(merged.detail_lines()))
    if name_matches:
        result = dataclasses.replace(result, name_match_lines=tuple(_name_match_lines(name_matches)))
    return result


# -v: one line per score joined by name
def _name_match_lines(matches):
    return [f"  name match  {title} - {artist} ({charter or 'no charter'}): score {sha1[:8]} -> "
            f"{sheets.display_path(path)}" for sha1, (title, artist, charter), path in matches]

# the RB3 cache's library and unanalyzed tables, or None before its first build
def _rb3_tables(paths):
    path = paths.table("library", RB3_LIBRARY)
    if not path.exists():
        return None
    return table.read_library(path), table.read_unanalyzed(paths.table("unanalyzed", RB3_LIBRARY))

# the library table, or an empty one before the first song cache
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
                            "profile with YARG_MIN_PLAYS guitar plays (default: YARG_PROFILE in settings.py, else "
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