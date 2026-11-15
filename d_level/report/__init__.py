"""
REPORT: library table + game scores combined into the progress spreadsheet (step 3 of each update, update.produce)

Reads working/library.csv / unanalyzed.csv and the game's score file, saves a snapshot of the score file when it has
changed and writes the report.xlsx, in two passes:

    compute_report      works out everything the spreadsheet shows (ReportData); the analysis lives in progress/
                        (targets.py, session.py, level_fit.py ...) and the game definitions, this joins them for one level
    write_spreadsheet   writes it, one module per tab

Tabs in this order:
    Summary         headline strip, then Progress, Accuracy, Targets and D level            summary_tab.py
    Charts          star and accuracy mix, coverage, notes hit, D level over time           charts_tab.py
    Session         what changed between the two newest snapshots, and what moved D level   session_tab.py
    Targets         Expert: CH: 5★ 6★ 7★ FC  / YARG: 5★, Gold, FC, Step-up (below X)      target_tabs.py
    Playlists       Next up (X only), Below expected, D level gains                         target_tabs.py
    EMHX Detail     every chart at that level joined to its score, hardest D first          detail_tab.py
"""

import dataclasses
import pathlib

import pandas as pd

from d_level import games, score_model
from d_level.errors import LevelError
from d_level.levels import LEVELS
from d_level.progress import join, level_fit, playlists, session, targets
from d_level.report import charts_tab, detail_tab, session_tab, summary_tab, target_tabs
from d_level.report.detail_tab import report_frames
from d_level.report.summary_tab import count_passed, fc_count, summary_tables
from d_level.report.theme import ACCENT, CALCTIER, CHARTS_BLUE, GOLD, LEVEL_COLORS, TEAL, VIOLET


# ----------------------------------
# Part 1: compute_report (the data)
# ----------------------------------

TIER_NAMES = {'Song tier': CALCTIER}

def calctier_result(r):
    r.remaining = r.remaining.rename(columns=TIER_NAMES)
    if r.by_group is not None:
        r.by_group = r.by_group.rename(columns=TIER_NAMES)
    r.axis = CALCTIER
    return r


# EMHX level label
def scope_title(level):
    return f"{level.capitalize()} Guitar"


@dataclasses.dataclass(frozen=True)
class Progress:
    results: list               # targets in tab order
    targets: list               # the star target definitions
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


@dataclasses.dataclass
class ReportData:
    game: games.Game
    level: str
    caption: str
    warning: str
    joined: join.Joined
    detail: pd.DataFrame            # every row in the spreadsheet's column names
    live: pd.DataFrame              # detail without duplicate charts
    tables: dict                    # Summary's tables
    your_d: level_fit.DLevel
    passed: int = None              # completed charts
    progress: Progress = None       # targets and the session
    playtime: dict = None           # {plays, hours}: lifetime, every instrument and level (playtime)
    details: dict = None            # {level: detail frame}, one per Detail tab, in level order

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
            progress=self.progress, your_d=self.your_d, warning=self.warning)

# the whole shebang
def compute_report(library, unanalyzed, score_file, level, caption="", warning="", snapshot_dir=None, game=games.CH,
                   info=None, detail_levels=None):
    joins = {lvl: join.join_scope(library, unanalyzed, score_file, lvl) for lvl in LEVELS}
    j = joins[level]
    lives = {lvl: joins[lvl].live for lvl in LEVELS}

    snaps = score_model.list_snapshots(snapshot_dir, game.snapshot_reader) if snapshot_dir else []
    snaps, history, skipped = score_model.load_readable(snaps)     # D level over time reads every snapshot
    warning = "   |   ".join(w for w in (warning, score_model.skipped_warning(skipped)) if w)
    snaps, history = score_model.drop_empty_start(snaps, history)
    preset = game.hooks.fit_preset(info)
    days = game.hooks.history_days(info, score_file)
    yd = level_fit.report_parts(lives, score_file, level, snaps, history, preset, days)

    found = playlists.all_targets(score_file, j, snaps, game, joins, yd)
    progress = Progress([calctier_result(r) for r in found.results], found.targets,
                        session.latest([joins[lvl] for lvl in LEVELS], snaps, game),
                        session.goal_keys(j.live, found.newly))

    details = {}
    for other in sorted(set(detail_levels or [level]) | {level}, key=LEVELS.index):
        details[other] = report_frames(joins[other], game, yd)
    detail, live = details[level]
    details = {lvl: frames[0] for lvl, frames in details.items() if lvl in (detail_levels or [level])}
    return ReportData(game, level, caption, warning, j, detail, live,
                      summary_tables(j, live, game), yd,
                      passed=count_passed(j.completed),
                      progress=progress, details=details, playtime=playtime(library, score_file, game, info))

# lifetime playtime estimated, songs removed from library don't count towards time, but do add plays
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
    details = {}
    for level, frame in (data.details or {data.level: data.detail}).items():
        details[detail_sheet_name(level)] = (level, detail_tab.frame_for(frame, game))

    out_path = pathlib.Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        _write_tabs(data, out_path, details)
    except PermissionError:
        # Windows refuses to overwrite a spreadsheet that's open in Excel
        raise LevelError(f"Couldn't write {out_path} - close the spreadsheet if it's open, then run again")
    return out_path


def _write_tabs(data, out_path, details):
    game, progress = data.game, data.progress
    with pd.ExcelWriter(out_path, engine='openpyxl') as writer:
        spreadsheet = writer.book
        summary_sheet = spreadsheet.create_sheet('Summary')
        for name, (_level, out) in details.items():
            out.to_excel(writer, sheet_name=name, index=False)

        # every tab's title line names the game
        suffix = game.title_suffix
        target_sheets = []
        for r in progress.results:
            name = target_tabs.sheet_name(r.name, spreadsheet.sheetnames)
            target_tabs.write_target_tab(spreadsheet.create_sheet(name), r, suffix)
            target_sheets.append(name)
        session_tab.write_session(spreadsheet.create_sheet('Session'), progress.session, data.your_d,
                                  progress.results, progress.goal_moves, suffix)
        kpis = (summary_tab.headline(data.joined.completed, data.joined.counts, data.passed)
                + summary_tab.playtime_headline(data.playtime)
                + summary_tab.your_d_headline(data.your_d))
        # header caption
        caption = "   |   ".join(p for p in (summary_tab.library_line(data.joined.counts, data.level), data.caption)
                                 if p)
        geometry = summary_tab.write_summary(summary_sheet, data.page_title, kpis, caption, data.warning, data.tables)
        band = summary_tab.band_width(kpis, data.tables)     # Progress, Targets and D level bands all this wide
        geometry['targets'] = summary_tab.write_summary_targets(summary_sheet, geometry, progress.results, band)
        geometry['your_d'] = summary_tab.write_your_d_trend(summary_sheet, geometry, data.your_d.trend, band)
        charts_tab.add_charts(spreadsheet, geometry, game, data.page_title, data.tables, kpis, caption, data.warning)

        for name, (_level, out) in details.items():
            detail_tab.write_detail(writer.sheets[name], game, len(out))

        # tab order and color
        star_tabs = [n for n, r in zip(target_sheets, progress.results) if r.kind == targets.STAR]
        colors = {'Summary': ACCENT, 'Charts': CHARTS_BLUE, 'Session': VIOLET,
                  **{n: (GOLD if n in star_tabs else TEAL) for n in target_sheets},
                  **{name: LEVEL_COLORS[level] for name, (level, _out) in details.items()}}
        order = [n for n in colors if n in spreadsheet.sheetnames]
        spreadsheet._sheets = [spreadsheet[name] for name in order] + [ws for ws in spreadsheet.worksheets
                                                                 if ws.title not in colors]   # hidden ones last
        for name in order:
            spreadsheet[name].sheet_properties.tabColor = colors[name]
        spreadsheet.active = 0


# write the spreadsheet for the working level -> ReportSummary
def build_report(library, unanalyzed, score_file, level, out_path, caption, warning="", snapshot_dir=None,
                 game=games.CH, info=None, detail_levels=None):
    data = compute_report(library, unanalyzed, score_file, level, caption, warning, snapshot_dir, game, info,
                          detail_levels)
    write_spreadsheet(data, out_path)
    return data.summary(out_path)