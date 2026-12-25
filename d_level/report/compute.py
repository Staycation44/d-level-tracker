"""
COMPUTE: works out everything the spreadsheet shows (ReportData), spreadsheet.py writes it
"""

import dataclasses
import pathlib

import pandas as pd

from d_level import bars, games, score_model
from d_level.columns import CHARTER
from d_level.levels import LEVELS
from d_level.progress import join, level_fit, playlists, plays, dd, session, targets, working_level
from d_level.report import dd_tab
from d_level.report.detail_tab import report_frames
from d_level.report.graphs_data import count_passed, fc_count, level_table, graph_tables

# EMHX level label
def scope_title(level):
    return f"{level.capitalize()} Guitar"


@dataclasses.dataclass(frozen=True)
class Progress:
    targets: list               # star targets in tab order (targets.TargetResult)
    lists: list                 # then the lists (chart_list.ChartList)
    session: object             # session data
    goal_moves: dict            # Session's "Targets Met" column


@dataclasses.dataclass(frozen=True)
class ReportSummary:
    path: pathlib.Path
    analyzed: int
    unanalyzable: int
    songs: int
    not_in_library: int
    completed: int
    fcs: int

    progress: Progress
    your_d: level_fit.DLevel
    warning: str
    dd: 'dd.DDReport' = None        # None when dd is off
    rating: str = "both"            # RATING: "both", "d_level" or "dd"
    notes: tuple = ()


@dataclasses.dataclass
class ReportData:
    game: games.Game
    level: str
    caption: str
    warning: str
    joined: join.Joined
    tables: dict                    # the Graphs tab's tables
    your_d: level_fit.DLevel
    details: dict                   # {level: every library row in the spreadsheet's column names}, one per Detail tab
    passed: int = None              # completed charts
    progress: Progress = None       # targets and the session
    playtime: dict = None           # {plays, hours}: CH every instrument & level (no way to split), YARG five-fret guitar only
    dd: 'dd.DDReport' = None        # None when dd is off
    rating: str = "both"            # RATING: "both", "d_level" or "dd"
    title_tag: tuple = None         # YARG's engine preset text, color
    credit: str = CHARTER           # the lists' charter column header (columns.credit_header)

    @property
    def show_d(self):
        return self.rating != "dd"

    @property
    def page_title(self):
        return f"{scope_title(self.level)} Graphs{self.game.title_suffix}"

    def summary(self, path):
        j, completed = self.joined, self.joined.completed
        counts = j.counts
        return ReportSummary(
            path=pathlib.Path(path), analyzed=counts["analyzed"], unanalyzable=counts["unanalyzable"],
            songs=counts["songs"], not_in_library=counts["not_in_library"], completed=len(completed),
            fcs=fc_count(completed),
            progress=self.progress, your_d=self.your_d, warning=self.warning, dd=self.dd, rating=self.rating)

# the report's steps, in order (the progress bar's ticks)
STEPS = ("joining scores", "D Level history", "targets and session", "detail tabs",
         "writing spreadsheet")


# the whole shebang (all the data)
def compute_report(library, unanalyzed, score_file, level="auto", caption="", warning="", history=None, game=games.CH,
                   info=None, detail_levels="auto", steps=bars.SILENT, rating="both", credit=CHARTER, min_gain=1.0):
    history = history or score_model.History()
    joins = {lvl: join.join_scope(library, unanalyzed, score_file, lvl) for lvl in LEVELS}
    steps.next()
    warning = "   |   ".join(w for w in (warning, score_model.skipped_warning(history.skipped)) if w)
    points, left_out = plays.history_tables(joins, score_file, history), plays.left_out(joins, history)
    files = [p.scores for p in points]
    counts = working_level.point_counts(files)
    level = working_level.working_level(files, counts, level)
    detail_levels = working_level.detail_levels(level, detail_levels)
    caption = caption(level) if callable(caption) else caption
    j = joins[level]
    yd = level_fit.report_parts(points, working_level.colors(files, counts), left_out, steps.each)
    dd_report = dd.report(points, left_out) if rating != "d_level" else None
    steps.next()

    by_level = {lvl: targets.charts_for(joins[lvl], score_file) for lvl in LEVELS}
    pair = history.last_two()
    results, newly = targets.evaluate_all(game, by_level, pair[0] if pair else None)
    lists = playlists.all_lists(by_level, yd, game, rating, dd_report, min_gain)
    progress = Progress(results, lists, session.latest([joins[lvl] for lvl in LEVELS], history, game),
                        {key: ", ".join(names) for key, names in newly.items()})
    steps.next()

    details = {other: report_frames(joins[other], game, yd) for other in detail_levels}
    live = details[level][1]
    frames = {lvl: pair[0] for lvl, pair in details.items()}
    if dd_report is not None:
        frames = {lvl: dd_tab.with_detail(frame, lvl, dd_report) for lvl, frame in frames.items()}
    steps.next()
    return ReportData(game, level, caption, warning, j,
                      {**graph_tables(j, live, game), 'completion': level_table(join.by_song(by_level))},
                      yd, frames,
                      passed=count_passed(j.completed),
                      progress=progress,
                      playtime=playtime(library, score_file, game, info), dd=dd_report, rating=rating,
                      title_tag=_title_tag(game, info, level), credit=credit)

# tag for YARG engine preset
def _title_tag(game, info, level):
    tag = getattr(game.hooks, "title_tag", None)
    return tag(info, level) if tag is not None and info is not None else None

# lifetime playtime estimated
# songs removed from library don't count
def playtime(library, score_file, game, info=None):
    length = {}
    for col in ('key', 'key_alt'):
        if col in library:
            for key, sec in zip(library[col], library['duration_s']):
                if isinstance(key, str) and key and not pd.isna(sec):
                    length.setdefault(key, float(sec))
    plays, seconds = game.hooks.plays_and_seconds(score_file, info, length)
    return {'plays': plays, 'hours': seconds / 3600}