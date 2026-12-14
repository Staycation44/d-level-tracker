"""
CONSOLE: what an update prints about its report - the summary line, Step up, the session, notes and the -v detail

update.py runs the steps and prints their progress lines, the report's result lines are written here
"""

import math

from d_level.columns import D_LEVEL
from d_level.config import rb3_song_paths
from d_level.levels import LEVELS
from d_level.library import sheets
from d_level.progress import official, pp

READY_AT = official.READY_AT


# the summary line, then Step up and the session when there is one
def summary_lines(result):
    songs_, done = result.songs, result.completed
    parts = [f"{done:,} of {songs_:,} completed ({done / songs_:.1%})" if songs_ else "no songs with this part",
             f"{result.fcs:,} FCs"]
    yd = result.your_d
    show_d = result.rating != "dd"
    if show_d and not math.isnan(yd.value):
        change = f" ({yd.change:+.3f})" if yd.change else ""
        parts.append(f"{D_LEVEL} {'≥ ' if yd.floor else ''}{yd.value:.3f}{change}")
    points = result.pp
    if points is not None and points.counted:
        change = f" ({points.change:+,.1f})" if points.change else ""
        parts.append(f"{points.value:,.0f} {pp.NAME}{change}")
    lines = ["  " + " | ".join(parts)]
    up = yd.step_up
    if up:
        lines.append("  " + step_up_line(up, yd, show_d))
    sess = result.progress.session
    if not sess.note:
        moved = [_counted(n, *SESSION_WORDS[k]) for k, n in sorted(sess.counts.items(), key=_session_order)
                 if n and k in SESSION_WORDS]
        if moved:
            lines.append("  This session: " + ", ".join(moved))
    return lines


# Step up before Expert: ready, or how far along (no % in dd mode or without a D Level)
def step_up_line(up, yd, show_d=True):
    nxt = up.level.title()
    if up.ready:
        if up.all_fc:
            return f"Ready for {nxt}! Every result is an FC" + (
                f" (covers at least {up.covers:,} {nxt} charts at {READY_AT}%+)" if up.covers else "")
        return f"Ready for {nxt}! {'Your D Level covers' if show_d else 'You cover'} {up.covers:,} {nxt} charts at " \
               f"{READY_AT}%+"
    measured = yd.value if math.isnan(up.basis) else up.basis
    if not show_d or math.isnan(measured):
        return f"Not ready for {nxt} yet"
    return f"Not ready for {nxt} yet: {min(math.floor(100 * measured / up.threshold), 99)}% of the way"


# the session's counts, in this order, as (singular, plural)
SESSION_WORDS = {
    "New completion": ("new completion", "new completions"),
    "New FC": ("new FC", "new FCs"),
    "Accuracy up": ("accuracy up", "accuracy up"),
    "Stars up": ("star up", "stars up"),
    "Score up": ("score up", "scores up"),
    "New pass": ("new pass", "new passes"),
}


def _session_order(item):
    return list(SESSION_WORDS).index(item[0]) if item[0] in SESSION_WORDS else len(SESSION_WORDS)


def _counted(n, one, many):
    return f"{n:,} {one if n == 1 else many}"


# every line after a report is written: a warning, where it is, the summary, then notes on scores left out
def result_lines(result, game, settings):
    lines = [f"Warning: {result.warning}"] if result.warning else []
    lines.append(f"Report: {result.path.resolve()}")
    lines += summary_lines(result)
    missing = result.not_in_library
    if game.cli == "rb3" and missing:
        locked = settings.RB3_CACHE_LOCK and rb3_song_paths(settings)
        why = "--rebuild to add new songs" if locked else "not in your song folders or the reference table"
        lines.append(f"  {missing:,} played charts have no rating ({why})")
    elif settings.CACHE_LOCK and missing:
        lines.append(f"  {missing:,} scores aren't in the locked cache (--rebuild to add new songs)")
    return lines


# -v: the report's library counts, then the fretwork sheet notes
def detail_lines(result, game):
    missing = "played charts with no rating" if game.cli == "rb3" else "scores for songs no longer in the library"
    return [f"  {result.analyzed:,} analyzed, {result.unanalyzable:,} couldn't be parsed, "
            f"{result.not_in_library:,} {missing}", *result.notes]


# -------------------------------------
# FRETWORK_SHEETS & YARG name matching
# -------------------------------------

# sheets skipped then the songs sheets added
def sheet_lines(merged, skipped):
    lines = [f"Sheet {why}, skipped: {path}" for why, path in skipped]
    lines.append(f"  {merged.added:,} songs from fretwork sheets ({merged.dropped:,} already in the song cache)")
    return lines


# -v: one line per sheet
def sheet_detail_lines(merged):
    lines = []
    for s in merged.sheets:
        dropped = [f"{n:,} {why}" for n, why in ((s.no_keys, "with no hash"), (s.no_games, "no game loads")) if n]
        extra = f", dropped {' and '.join(dropped)}" if dropped else ""
        levels = [lvl for lvl in LEVELS if lvl in set(s.rows["level"])]
        lines.append(f"  sheet {s.name}: {s.rows['song_path'].nunique():,} songs, {len(s.rows):,} charts "
                     f"({', '.join(levels) or 'no levels'}){extra}")
    return lines


def name_match_line(matches):
    return f"  {len(matches):,} scores matched by title/artist/charter"


# -v: one line per score joined by name
def name_match_detail_lines(matches):
    return [f"  name match  {title} - {artist} ({charter or 'no charter'}): score {sha1[:8]} -> "
            f"{sheets.display_path(path)}" for sha1, (title, artist, charter), path in matches]