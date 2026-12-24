"""
DETAIL: the Detail tabs, one per level: a level's Detail frame (every library row for that level in the spreadsheet's
column names), and the accuracy buckets the report's tables share

shows the full data for every chart analyzed from the library
"""

import copy
import dataclasses
import math

from openpyxl.formatting.rule import FormulaRule
from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter

from d_level.columns import CALCTIER
from d_level.library import sheets
from d_level.progress import d_model, official, targets
from d_level.report.theme import COUNT, D_FORMAT, MUTED, paint_canvas, paint_range, style_header_cell
from d_level.values import is_missing
from d_level.yarg import scores_yarg

# Accuracy buckets for the table, 100% separate from FC
ACCURACY_BUCKETS = [
    ('<90', 0, 90),
    ('90-95', 90, 96),
    ('96-98', 96, 99),
    ('99', 99, 100),
    ('100', 100, 101),
]

ACCURACY_ORDER = [name for name, _, _ in ACCURACY_BUCKETS] + ['FC']

# don't play these %, too hard
EXPECTED_FLOOR = 50

CONTRIBUTION = 'D impact'


def accuracy_bucket(pct_floor, fc):
    if is_missing(pct_floor):
        return None
    if fc:
        return 'FC'
    for name, low, high in ACCURACY_BUCKETS:
        if low <= pct_floor < high:
            return name
    return ACCURACY_BUCKETS[-1][0]


# every library row for this scope in the spreadsheet's column names, then deduped
def report_frames(j, game, yd):
    detail = j.detail.copy()
    detail['Accuracy'] = [accuracy_bucket(p, fc) if played else None
                          for p, fc, played in zip(detail['Pct'], detail['FC'], detail['Played'])]
    detail = detail.rename(columns={
        'title': 'Title', 'artist': 'Artist', 'charter': 'Charter', 'release': 'Release',
        'song_tier': CALCTIER, 'key': 'Key', 'song_path': 'SongPath',
    })
    detail['Notes'] = detail.get('note_count')
    detail[CALCTIER] = [official.song_or_chart_tier(t, d) for t, d in zip(detail[CALCTIER], detail['D'])]
    records = detail.to_dict('records')
    top = game.star_values[0]
    detail['To next ★'] = ['max' if not is_missing(row.get('Stars')) and int(row['Stars']) >= top
                           else targets.next_star_gap(row, game) for row in records]
    detail['Preset'] = detail['Preset'].map(lambda v: scores_yarg.preset_name(v) if isinstance(v, str) and v else None)
    path, key = detail['SongPath'], detail['Key']
    parts = yd.by_level[j.level]
    level = yd.value
    contrib = path.map(parts['per_chart']['contribution']).fillna(key.map(parts['per_key']['contribution']))
    if not math.isnan(level):
        # OOS play
        played = detail['Played'].fillna(False).astype(bool)
        contrib = contrib.mask(played & contrib.isna(), 0.0)
    detail[CONTRIBUTION] = contrib
    detail['Expected'] = [d_model.expected_text(d_model.expected(d, level, None if is_missing(n) else n),
                                                  EXPECTED_FLOOR)
                          for d, n in zip(detail['D'], detail['Notes'])]
    return detail, detail[~detail['Dupe']]


# -------------
# Detail tabs
# -------------

CH_ONLY, YARG_ONLY, RB3_ONLY = frozenset({'clonehero'}), frozenset({'yarg'}), frozenset({'rb3'})
ALL_GAMES = CH_ONLY | YARG_ONLY | RB3_ONLY
WITH_SPEED = CH_ONLY | YARG_ONLY
WITH_GOLD = YARG_ONLY | RB3_ONLY

# YARG's and RB3's 6 stars show as Gold★
GOLD_STARS = '[=6]"Gold★";General'


@dataclasses.dataclass(frozen=True)
class Column:
    name: str
    shown: str = None
    width: float = 10
    number_format: str = None
    hidden: bool = False
    text: bool = False               # left-aligned, the rest (numeric) are centered
    games: frozenset = ALL_GAMES

    @property
    def header(self):
        return self.shown or self.name


SCORE = {'number_format': COUNT}

# Every Detail column, in order: all shown but SongPath
COLUMNS = [
    # Title and Artist frozen for readability
    Column('Title', width=34, text=True), Column('Artist', width=22, text=True),
    Column('Charter', width=16, text=True), Column('Release', width=20, text=True),
    Column('D', number_format=D_FORMAT), Column(CALCTIER, number_format='0'),
    Column('Score', width=12, **SCORE), Column('Speed', number_format='0"%"', games=WITH_SPEED),
    Column('Preset', width=12, games=YARG_ONLY),
    Column('Stars', width=8, games=CH_ONLY), Column('Stars', width=8, number_format=GOLD_STARS, games=WITH_GOLD),
    Column('To next ★', shown='To next', **SCORE),
    Column('Pct', shown='%', width=7, number_format='0"%"'),
    Column('Pct exact', shown='% exact', width=9, number_format='0.00"%"', games=YARG_ONLY),
    Column('FC'), Column('Plays', **SCORE),
    Column('Expected'), Column(CONTRIBUTION, width=11, number_format='+0.000;-0.000;0.000'),
    Column('SongPath', width=70, text=True, hidden=True),
]

FROZEN = 'C2'


def columns_for(game, extra=(), drop=()):
    shown = [c for c in COLUMNS if game.key in c.games and c.name not in drop]
    return shown[:-1] + [c for c in extra if game.key in c.games] + shown[-1:]


def fc_text(value):
    return '' if is_missing(value) or not bool(value) else 'FC'


def frame_for(frame, game, extra=(), drop=()):
    columns = columns_for(game, extra, drop)
    out = frame.sort_values(['D', 'Title'], ascending=[False, True])[[c.name for c in columns]]
    out = out.set_axis([c.header for c in columns], axis=1)
    out['FC'] = out['FC'].map(fc_text)
    out['SongPath'] = out['SongPath'].map(sheets.display_path)
    return out

# detail styling
def write_detail(worksheet, game, n_rows, extra=(), drop=()):
    columns = columns_for(game, extra, drop)
    paint_canvas(worksheet)
    if n_rows:
        paint_range(worksheet, 2, n_rows + 1, 1, len(columns), banded=True)

    for idx, column in enumerate(columns, start=1):
        style_header_cell(worksheet.cell(row=1, column=idx))
        letter = get_column_letter(idx)
        worksheet.column_dimensions[letter].width = column.width
        if column.hidden:
            worksheet.column_dimensions[letter].hidden = True
        fmt = column.number_format
        centered = not column.text
        if fmt or centered:
            templates = {}
            for (cell,) in worksheet.iter_rows(min_row=2, max_row=n_rows + 1, min_col=idx, max_col=idx):
                key = tuple(cell._style)
                if key in templates:
                    cell._style = copy.copy(templates[key])
                    continue
                if fmt:
                    cell.number_format = fmt
                if centered:
                    cell.alignment = Alignment(horizontal='center')
                templates[key] = cell._style

    worksheet.row_dimensions[1].height = 22
    worksheet.freeze_panes = FROZEN
    worksheet.auto_filter.ref = f"A1:{get_column_letter(len(columns))}{max(n_rows + 1, 1)}"
    if n_rows:
        detail_conditional(worksheet, [c.header for c in columns], n_rows + 1)

# unplayed charts (no %) grayed, and To next's "max" tag
def detail_conditional(worksheet, columns, last_row):
    span = f"A2:{get_column_letter(len(columns))}{last_row}"
    pct_col = get_column_letter(columns.index('%') + 1)
    worksheet.conditional_formatting.add(span, FormulaRule(
        formula=[f'${pct_col}2=""'], font=Font(color=MUTED), stopIfTrue=False))
    if 'To next' in columns:
        col = get_column_letter(columns.index('To next') + 1)
        worksheet.conditional_formatting.add(f"{col}2:{col}{last_row}", FormulaRule(
            formula=[f'{col}2="max"'], font=Font(color=MUTED), stopIfTrue=False))