"""
UPDATE: the pipeline, inputs -> analysis -> outputs, for one game: run it after a play session, or on a schedule

    python -m d_level ch                                # the Clone Hero update (mirrors update_ch.bat)
    python -m d_level yarg                              # the YARG update (mirrors update_yarg.bat)
    python -m d_level yarg --profile Player1 Player2    # these YARG profiles, one report each (or --profile all)
    python -m d_level ch --rebuild                      # rebuild the song cache even if library state is unchanged
    python -m d_level ch --scores FILE                  # report a specific score file (no snapshot)
    python -m d_level ch --level easy                   # report this level (default: the working level)
    python -m d_level ch -v                             # the full detailed report
    python -m d_level help                              # the command list

This is also the command line: python -m d_level runs main().

STEPS
1.  song cache: rebuilt on first run, when missing, cache version changes, or the library changed (via fingerprint)
    the library is the song folders Clone Hero and YARG list (library/folders.py), shared by both updates
2.  Analysis: analyzes the cache when library table missing, from different cache/table version, missing columns/levels
3.  Output: writes the spreadsheet to reports/ & saves a snapshot of the score file when it has changed
    each game's report covers the songs in its own song folders

For >1 YARG profiles (a list or "all") steps 1-2 run once and step 3 runs per profile, printing separate profile-tagged files
"""

import argparse
import dataclasses
import datetime
import math
import sys
import time

from d_level import __version__, games, report
from d_level.config import PATHS, load_settings
from d_level.errors import LevelError, MissingInputError, SetupError
from d_level.levels import LEVELS
from d_level.library import cache, folders, table
from d_level.library.fretwork.functions import song_folders
from d_level.progress import session
from d_level.score_model import us_stamp

# the one library both games share
LIBRARY = "main"


def _elapsed(began):
    s = time.time() - began
    return f"{s:.0f}s" if s < 90 else f"{s / 60:.0f} min"

# terminal output
def summary_lines(result):
    songs_, done = result.songs, result.completed
    parts = [f"{done:,} of {songs_:,} completed ({done / songs_:.1%})" if songs_ else "no songs with this part",
             f"{result.fcs:,} FCs"]
    yd = result.your_d
    if not math.isnan(yd.value):
        change = f" ({yd.change:+.3f})" if yd.change else ""
        parts.append(f"D level {'≥ ' if yd.floor else ''}{yd.value:.3f}{change}")
    lines = ["  " + " | ".join(parts)]
    up = yd.step_up
    if up and up.ready:
        if up.all_fc:
            why = "every result is an FC!" + (f" (covers at least {up.covers:,} {up.level.title()} charts at 95%+)"
                                              if up.covers else "")
        else:
            why = f"your D level covers {up.covers:,} {up.level.title()} charts at 95%+"
        lines.append(f"  Step up! ready for {up.level.title()} - {why}")
    sess = result.progress.session
    if not sess.note:
        moved = {k: n for k, n in sess.counts.items() if n and k != "No new best"}
        if moved:
            lines.append("  This session: " + ", ".join(f"{n} {k[0].lower() + k[1:]}" for k, n in moved.items()))
    return lines

# songs in the cache: the count recorded at build, else the fingerprint's song files
def _song_count(entry, current):
    return (entry or {}).get("songs", current["songs"])

# a game's song folders
def _game_roots(game, settings):
    return folders.library_folders(settings).game_roots.get(game.cli)

# songs this game loads that couldn't be read, each counted once (unanalyzed.csv has a row per level)
def _unreadable_songs(game, library, paths, game_roots=None):
    df = table.rows_for_game(table.read_unanalyzed(paths.table("unanalyzed", library)), game.hooks.GAME, game_roots)
    return df.loc[df["reason"].isin((table.UNREADABLE, table.PARSE_FAILED)), "song_path"].nunique()

# the library table is current: analyzed from this cache, by this table version
def _analyzed(latest):
    record = (latest or {}).get("table") or {}
    return record.get("cache_sha256") == latest["sha256"] and record.get("version") == table.TABLE_VERSION

# song cache + library table, up to date
def prepare(game, rebuild=False, settings=None, paths=PATHS, verbose=False, quiet=False):
    say = (lambda *a: None) if quiet else print
    say(f"D Level Tracker {__version__} - {game.name} update")
    found = folders.library_folders(settings)
    say(f"Songs from: {found.source}")
    for note in found.notes:
        say(f"  {note}")
    game_roots = _game_roots(game, settings)
    if game_roots == ():
        raise SetupError(f"No {game.name} song folders found - add song folders in {game.name}, or if it's "
                         f"installed somewhere else set {song_folders.SETTING[game.cli]} in settings.py")

    library = LIBRARY
    built = False

    # Build: song cache
    reason, current = cache.needs_build(library, found.roots, paths)
    if rebuild:
        reason = "rebuild requested"
    if reason:
        say(f"Building the song cache ({reason}) ...")
        began = time.time()
        try:
            entry = cache.build(library, found.roots, paths, verbose=verbose, quiet=quiet)
        except cache.BuildError as exc:
            raise cache.BuildError(f"\n{exc}\n") from exc
        say(f"  {_song_count(entry, current):,} songs cached in {_elapsed(began)}")
        if entry.get("duplicates"):
            say(f"  Duplicates skipped: {entry['duplicates']:,} (same chart in more than one place)")
        built = True
    else:
        say(f"Library unchanged ({_song_count(cache.recorded(library, paths), current):,} songs)")

    # Analyze/Table: library csv
    latest = cache.recorded(library, paths)
    if built or not _analyzed(latest) or table.table_stale(library, paths):
        say("Analyzing charts ...")
        began = time.time()
        summary = table.run(library, paths=paths, quiet=not verbose)
        unread = _unreadable_songs(game, library, paths, game_roots)
        say(f"  {summary['rows']:,} charts in {_elapsed(began)}"
            + (f" ({unread:,} songs couldn't be read - see working/{paths.table('unanalyzed', library).name})"
               if unread else ""))

# verbose report contents
def print_details(result):
    print(f"  {result.analyzed:,} analyzed, {result.unanalyzable:,} couldn't be parsed, "
          f"{result.not_in_library:,} scores for songs no longer in the library")
    for r in result.progress.results:
        if not r.in_summary:
            continue
        if r.unit == "D level":                       # Step up: D level less margin against the threshold
            fmt, signed = (lambda v: "-" if v is None else f"{v:.3f}"), "+.3f"
        else:
            fmt, signed = (lambda v: "-" if v is None else f"{v:,}"), "+d"
        since = f"  ({r.since_last:{signed}} this session)" if r.since_last else ""
        print(f"  target  {r.name[:30]:<30} {fmt(r.met):>5} / {fmt(r.total):<5}{since}")

# Charts tab caption
def caption_for(game, scores, level, now=None):
    now = now or datetime.datetime.now()
    parts = [game.hooks.caption(scores.info, level), f"Report {us_stamp(now)}", scores.note]
    return "   |   ".join(p for p in parts if p)

# the report for one game (and YARG profile): library table + scores -> reports/<game>_report.xlsx
def report_run(game, score_path=None, paths=PATHS, settings=None, level=None, profile=games.UNSET, quiet=False):
    settings = settings or load_settings()
    game = games.get(game).for_settings(settings, profile)
    library_path = paths.table("library", LIBRARY)
    if not library_path.exists():
        raise MissingInputError(f"Library table not found at {library_path} - run: {game.command}")
    library, unanalyzed = game.hooks.library_view(table.read_library(library_path),
                                                  table.read_unanalyzed(paths.table("unanalyzed", LIBRARY)),
                                                  _game_roots(game, settings))
    report_path = paths.reports / game.report_name()

    scores = game.read_scores(score_path, settings, paths)
    if scores.reader is not None:                   # the history is read as the scores were (YARG: by player Id)
        game = dataclasses.replace(game, snapshot_reader=scores.reader)
    level, detail_levels = session.report_levels(settings, scores, game.snapshot_reader, level)
    caption = caption_for(game, scores, level)
    return report.build_report(library, unanalyzed, scores.score_file, level, report_path, caption,
                               scores.warning, scores.snapshot_dir, game, scores.info, detail_levels, quiet)

# spreadsheet output
def produce(game, score_path, settings, paths, verbose, quiet, level, profile=games.UNSET):
    say = (lambda *a: None) if quiet else print
    result = report_run(game, score_path, paths=paths, settings=settings, level=level, profile=profile, quiet=quiet)
    if result.warning:
        say(f"Warning: {result.warning}")
    say(f"Report: {result.path.resolve()}")
    for line in summary_lines(result):
        say(line)
    if verbose:
        print_details(result)
    return result

# game (CH/YARG) -> pipeline -> report output
def run(game, rebuild=False, score_path=None, settings=None, paths=PATHS, verbose=False, quiet=False, level=None,
        profile=games.UNSET):
    settings = settings or load_settings()
    game = games.get(game)
    prepare(game, rebuild, settings, paths, verbose, quiet)
    return produce(game, score_path, settings, paths, verbose, quiet, level, profile)

# YARG profile management -> ([(profile, result)] reported, [(profile, error)] skipped)
def run_profiles(game, rebuild=False, score_path=None, settings=None, paths=PATHS, verbose=False, quiet=False,
                 level=None):
    settings = settings or load_settings()
    game = games.get(game)
    names = game.profiles(settings, score_path, paths)
    if len(names) == 1:
        result = run(game, rebuild, score_path, settings, paths, verbose, quiet, level, names[0])
        return [(names[0], result)], []
    say = (lambda *a: None) if quiet else print
    prepare(game, rebuild, settings, paths, verbose, quiet)
    done, failed = [], []
    for name in names:
        say(f"\nProfile {name}")
        try:
            done.append((name, produce(game, score_path, settings, paths, verbose, quiet, level, name)))
        except LevelError as exc:
            failed.append((name, exc))
            say(f"  skipped: {exc}")
    if not done:
        raise failed[0][1]
    return done, failed


USAGE = """usage: python -m d_level ch | yarg [options]

  ch          Rebuild the song cache if library changed, analyze, write the spreadsheet for Clone Hero
  yarg        Rebuild the song cache if library changed, analyze, write the spreadsheet for YARG
  help        this message

options (python -m d_level ch -h for details): --rebuild, --scores FILE, --level LEVEL, -v
yarg also takes --profile NAME [NAME ...] or --profile all"""


def parser(game):
    p = argparse.ArgumentParser(prog=f"python -m d_level {game}",
                                description=f"The {games.get(game).name} update: rebuild the song cache if the library "
                                            "changed, then analyze and write that game's progress spreadsheet to reports/")
    p.add_argument("--rebuild", action="store_true", help="rebuild the cache even if the library looks unchanged")
    p.add_argument("--scores", default=None, help="report this score file instead of the live one (no snapshot): "
                                                  "Clone Hero's scoredata.bin, or YARG's scores.db")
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
            raise SystemExit("\nChoose a run: python -m d_level ch, or python -m d_level yarg")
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
    if failed:                                      # the others were written; the exit code still says one wasn't
        names = ", ".join(str(name) for name, _exc in failed)
        raise SystemExit(f"\n{len(failed)} of {len(done) + len(failed)} profiles couldn't be reported: {names}")