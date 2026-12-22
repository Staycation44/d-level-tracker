"""
REPORT: library table + game scores combined into the progress spreadsheet (step 3 of each update, update.produce)

Reads working/library.csv / unanalyzed.csv and the game's score file, saves a snapshot of the score file when it has
changed and writes the report.xlsx, in two passes:

    compute_report      works out everything the spreadsheet shows (ReportData)
    write_spreadsheet   writes the report, one module per tab

Tabs in this order:
    Charts          Summary header, D level & dd over time, coverage, EMHX Completion, star and accuracy mix     summary_tab.py, charts_tab.py
    Session         what changed between the two newest snapshots, and what moved D level & pp                   session_tab.py
    Targets         every level: CH: 5★ 6★ 7★ FC  / YARG, RB3: 5★, Gold★, FC                                  target_tabs.py
    Playlists       Climb, Below expected, dd gains (every level)                                                target_tabs.py
    Top plays       the pp total and the top 100 plays                                                           pp_tab.py
    EMHX Detail     every chart at that level joined to its score, hardest D first                               detail_tab.py

RATING (settings.py) decides what the report rates you by:
    "both"      D level and dd side by side, one history chart with two axes
    "d_level"   no dd (original version)
    "dd"        no D level numbers, only dd data
"""

import dataclasses
import pathlib

import pandas as pd

from d_level import bars, games, score_model
from d_level.columns import CHARTER
from d_level.errors import LevelError
from d_level.levels import LEVELS
from d_level.progress import climb, join, level_fit, playlists, plays, pp, session, targets
from d_level.report import charts_tab, detail_tab, pp_tab, session_tab, summary_tab, target_tabs
from d_level.report.detail_tab import report_frames
from d_level.report.summary_tab import count_passed, fc_count, summary_tables
from d_level.report.theme import (
    CHARTS_BLUE,
    GOLD,
    LEVEL_COLORS,
    TEAL,
    VIOLET,
)

# ----------------------------------
# Part 1: compute_report (the data)
# ----------------------------------

# EMHX level label
def scope_title(level):
    return f"{level.capitalize()} Guitar"


@dataclasses.dataclass(frozen=True)
class Progress:
    results: list               # targets in tab order
    session: object             # session data
    goal_moves: dict            # Session's "Targets met" column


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
    pp: 'pp.PPReport' = None        # None when dd is off
    rating: str = "both"            # RATING: "both", "d_level" or "dd"
    notes: tuple = ()


@dataclasses.dataclass
class ReportData:
    game: games.Game
    level: str
    caption: str
    warning: str
    joined: join.Joined
    detail: pd.DataFrame            # every row in the spreadsheet's column names
    tables: dict                    # the Charts tab's tables
    your_d: level_fit.DLevel
    passed: int = None              # completed charts
    progress: Progress = None       # targets and the session
    playtime: dict = None           # {plays, hours}: CH every instrument & level (no way to split), YARG five-fret guitar only
    details: dict = None            # {level: detail frame}, one per Detail tab, in level order
    pp: 'pp.PPReport' = None        # performance points, None when dd is off
    rating: str = "both"            # RATING: "both", "d_level" or "dd"
    title_tag: tuple = None         # YARG's engine preset text, color
    credit: str = CHARTER           # the lists' charter column header (columns.credit_header)

    @property
    def show_d(self):
        return self.rating != "dd"

    @property
    def page_title(self):
        return f"{scope_title(self.level)} progress{self.game.title_suffix}"

    def summary(self, path):
        j, completed = self.joined, self.joined.completed
        counts = j.counts
        return ReportSummary(
            path=pathlib.Path(path), analyzed=counts["analyzed"], unanalyzable=counts["unanalyzable"],
            songs=counts["songs"], not_in_library=counts["not_in_library"], completed=len(completed),
            fcs=fc_count(completed),
            progress=self.progress, your_d=self.your_d, warning=self.warning, pp=self.pp, rating=self.rating)

# the report's steps, in order (the progress bar's ticks)
STEPS = ("joining scores", "D Level history", "targets and session", "detail tabs",
         "writing spreadsheet")


# the whole shebang (all the data)
def compute_report(library, unanalyzed, score_file, level="auto", caption="", warning="", history=None, game=games.CH,
                   info=None, detail_levels="auto", steps=bars.SILENT, rating="both", credit=CHARTER):
    history = history or score_model.History()
    joins = {lvl: join.join_scope(library, unanalyzed, score_file, lvl) for lvl in LEVELS}
    steps.next()
    warning = "   |   ".join(w for w in (warning, score_model.skipped_warning(history.skipped)) if w)
    tables, left_out = plays.history_tables(joins, score_file, history), plays.left_out(joins, history)
    files = [p[1] for p in tables]
    counts = session.point_counts(files)
    level = session.working_level(files, counts, level)
    detail_levels = session.detail_levels(level, detail_levels)
    caption = caption(level) if callable(caption) else caption
    j = joins[level]
    yd = level_fit.report_parts(tables, session.colors(files, counts), left_out, steps.each)
    points = pp.report(tables, left_out) if rating != "d_level" else None
    steps.next()

    by_level = {lvl: targets.charts_for(joins[lvl], score_file) for lvl in LEVELS}
    pair = history.last_two()
    results, newly = targets.evaluate_all(game, by_level, pair[0] if pair else None)
    results += playlists.all_lists(by_level, yd, game, rating, points)
    progress = Progress(results, session.latest([joins[lvl] for lvl in LEVELS], history, game),
                        {key: ", ".join(names) for key, names in newly.items()})
    steps.next()

    details = {other: report_frames(joins[other], game, yd) for other in detail_levels}
    detail, live = details[level]
    frames = {lvl: pair[0] for lvl, pair in details.items()}
    if points is not None:
        frames = {lvl: pp_tab.with_detail(frame, lvl, points) for lvl, frame in frames.items()}
        detail = frames[level]
    steps.next()
    return ReportData(game, level, caption, warning, j, detail,
                      {**summary_tables(j, live, game), 'completion': climb.level_table(climb.by_song(by_level))},
                      yd,
                      passed=count_passed(j.completed),
                      progress=progress, details=frames,
                      playtime=playtime(library, score_file, game, info), pp=points, rating=rating,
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


# ---------------------------------------
# Part 2: write_spreadsheet (the tabs)
# ---------------------------------------

def detail_sheet_name(level):
    return f"{level.title()} Detail"


def write_spreadsheet(data, out_path):
    game = data.game
    extra = pp_tab.DETAIL_COLUMNS if data.pp is not None else ()
    drop = () if data.show_d else (detail_tab.CONTRIBUTION,)
    details = {}
    for level, frame in (data.details or {data.level: data.detail}).items():
        details[detail_sheet_name(level)] = (level, detail_tab.frame_for(frame, game, extra, drop))

    out_path = pathlib.Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        _write_tabs(data, out_path, details, extra, drop)
    except PermissionError:
        # Windows refuses to overwrite a spreadsheet that's open in Excel
        raise LevelError(f"Couldn't write {out_path} (close the spreadsheet, then run again)")
    return out_path


def _write_tabs(data, out_path, details, extra=(), drop=()):
    game, progress = data.game, data.progress
    with pd.ExcelWriter(out_path, engine='openpyxl') as writer:
        spreadsheet = writer.book
        for name, (_level, out) in details.items():
            out.to_excel(writer, sheet_name=name, index=False)

        # every tab's title line names the game (yarg adds the engine tag)
        suffix, tag = game.title_suffix, data.title_tag
        target_sheets = []
        for r in progress.results:
            name = target_tabs.sheet_name(r.name, spreadsheet.sheetnames)
            target_tabs.write_target_tab(spreadsheet.create_sheet(name), r, suffix, tag, data.credit)
            target_sheets.append(name)
        with_pp, show_d = data.pp is not None, data.show_d
        session_tab.write_session(spreadsheet.create_sheet('Session'), progress.session,
                                  data.your_d if show_d else None, progress.results, progress.goal_moves, suffix,
                                  sections=[pp_tab.session_section(data.pp)] if with_pp else (), title_tag=tag)
        if with_pp:
            pp_tab.write_pp(spreadsheet.create_sheet(pp_tab.SHEET), data.pp, suffix, tag, data.credit)
        kpis = (summary_tab.headline(data.joined.completed, data.joined.counts, data.passed)
                + summary_tab.playtime_headline(data.playtime)
                + (summary_tab.your_d_headline(data.your_d) if show_d else [])
                + (pp_tab.headline(data.pp) if with_pp else []))
        # header caption
        caption = "   |   ".join(p for p in (summary_tab.library_line(data.joined.counts), data.caption) if p)
        charts_tab.add_charts(spreadsheet, data.your_d.trend if show_d else None, game, data.page_title, data.tables,
                              kpis, caption, data.warning, pp_trend=data.pp.trend if with_pp else None,
                              title_tag=tag, level=data.level)

        for name, (_level, out) in details.items():
            detail_tab.write_detail(writer.sheets[name], game, len(out), extra, drop)

        # tab order and colors
        star_tabs = [n for n, r in zip(target_sheets, progress.results) if r.kind == targets.STAR]
        pp_lists = [n for n, r in zip(target_sheets, progress.results) if r.name == playlists.PP_GAINS]
        colors = {'Charts': CHARTS_BLUE, 'Session': VIOLET,
                  **{n: (GOLD if n in star_tabs else TEAL) for n in target_sheets if n not in pp_lists},
                  **{n: pp_tab.COLOR for n in pp_lists}, pp_tab.SHEET: pp_tab.COLOR,
                  **{name: LEVEL_COLORS[level] for name, (level, _out) in details.items()}}
        order = [n for n in colors if n in spreadsheet.sheetnames]
        for i, name in enumerate(order):
            spreadsheet.move_sheet(name, offset=i - spreadsheet.sheetnames.index(name))
        for name in order:
            spreadsheet[name].sheet_properties.tabColor = colors[name]
        spreadsheet.active = 0


# write the spreadsheet for the working/set level
def build_report(library, unanalyzed, score_file, level, out_path, caption, warning="", history=None,
                 game=games.CH, info=None, detail_levels="auto", quiet=False, rating="both", credit=CHARTER):
    steps = bars.Steps(STEPS, quiet)
    try:
        data = compute_report(library, unanalyzed, score_file, level, caption, warning, history, game, info,
                              detail_levels, steps, rating, credit)
        write_spreadsheet(data, out_path)
        steps.next()
    finally:
        steps.close()
    return data.summary(out_path)