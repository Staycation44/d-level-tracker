"""
GRAPHS: the header strip (title, caption, KPIs) + graphs

the tables behind them are in graphs_data.py, the shared graph building in graph_helpers.py
"""

import math

import pandas as pd
from openpyxl.chart import LineChart, Reference
from openpyxl.chart.label import DataLabel, DataLabelList
from openpyxl.chart.legend import LegendEntry
from openpyxl.chart.marker import DataPoint
from openpyxl.chart.shapes import GraphicalProperties
from openpyxl.styles import Alignment, Border, PatternFill, Side

from d_level.columns import CALCTIER, D_LEVEL, DD
from d_level.progress.official import tier_position
from d_level.report.detail_tab import ACCURACY_ORDER
from d_level.report.graph_helpers import (PLOT_LEFT, bar_graph, color_series, dark_graph,
                                          place_graph, rich_text, style_axis, tier_bar,)
from d_level.report.theme import (ACCURACY_COLORS, ALT_FILL, GRAY, HEADLINE_GROUPS, KPI_FONT,
                                  LEVEL_COLORS, NOTE_FONT, PINK, PLAYED_COLOR, STAR_COLORS,
                                  TEXT, UNPLAYED_COLOR, WARN_FONT, YOUR_D_COLOR, YOUR_D_DECIMALS,
                                  paint_canvas, put_label, put_title, style_header_cell,)

# the header strip: title, caption, warning and the KPIs
def write_headline(worksheet, page_title, kpis, caption, warning, title_tag=None):
    paint_canvas(worksheet, {'A': 17, 'D': 16}, 12)
    put_title(worksheet, page_title, title_tag)
    put_label(worksheet, 2, 1, caption, NOTE_FONT)
    if warning:
        put_label(worksheet, 3, 1, warning, WARN_FONT)

    previous = None
    for offset, (label, value, fmt, group) in enumerate(kpis):
        tint, accent = HEADLINE_GROUPS.get(group, group)
        head = worksheet.cell(row=4, column=1 + offset, value=label)
        style_header_cell(head, wrap=True)
        head.fill = PatternFill('solid', fgColor=tint)
        cell = worksheet.cell(row=5, column=1 + offset, value=value)
        cell.font = KPI_FONT
        cell.fill = ALT_FILL
        cell.number_format = fmt
        cell.alignment = Alignment(horizontal='center', vertical='center')
        edge = Side(style='medium', color=accent) if previous is not None and group != previous else None
        head.border = Border(bottom=Side(style='medium', color=accent), left=edge)
        cell.border = Border(left=edge)
        previous = group
    worksheet.row_dimensions[4].height = 30
    worksheet.row_dimensions[5].height = 28
    worksheet.freeze_panes = 'A6'


SHEET = 'Graphs'

# hidden sheet
GRAPH_DATA = 'Graph Data'

# formatting bs
COMPLETION_COL = 10
MIX_COL = 20

# cm grid under the frozen headline strip (rows 1-5), because excel is a nightmare
HALF_W, HALF_H, GAP = 17.0, 9.0, 0.6
FULL_W, FULL_H = 2 * HALF_W + GAP, 9.5
LEFT, RIGHT = 0.4, 0.4 + HALF_W + GAP
TOP = 4.3
STRIP_HEIGHTS = {1: 22, 2: 15, 3: 15}


def write_data_table(sheet, df, row, col):
    for c, name in enumerate(df.columns, start=col):
        sheet.cell(row=row, column=c, value=str(name))
    for r, record in enumerate(df.itertuples(index=False), start=row + 1):
        for c, value in enumerate(record, start=col):
            sheet.cell(row=r, column=c, value=value.item() if hasattr(value, 'item') else value)
    return {'header_row': row, 'first_row': row + 1, 'last_row': row + len(df), 'col': col,
            'last_col': col + len(df.columns) - 1, 'bottom': row + len(df)}

# d level history labels
def tick_label(when):
    if when is None or pd.isna(when):
        return "this score file"
    return f"{when:%b} {when.day}\n{when:%H:%M}"


# EMHX Completion stacked bars
def completion_bar(data, completion):
    shown = pd.DataFrame({
        'Level': [f"{lvl}\n{share:.1%}" for lvl, share in zip(completion['Level'], completion['Completion'])],
        'Completed': completion['Completed'], 'Remaining': completion['Songs'] - completion['Completed']})
    g = write_data_table(data, shown, 1, COMPLETION_COL)
    chart = bar_graph(data, g, 1, 2, 'stacked')
    color_series(chart, [PLAYED_COLOR, UNPLAYED_COLOR])
    for idx, lvl in enumerate(completion['Level']):
        point = DataPoint(idx=idx)
        point.graphicalProperties.solidFill = LEVEL_COLORS[lvl.lower()]
        point.graphicalProperties.line.solidFill = LEVEL_COLORS[lvl.lower()]
        chart.series[0].dPt.append(point)
    chart.legend = None
    style_axis(chart.x_axis)
    style_axis(chart.y_axis, 'Songs', gridlines=True)
    return dark_graph(chart, 'EMHX Completion', HALF_W, HALF_H)


DD_FORMAT = '#,##0'


def _dd_by_point(dd_trend):
    return {(None if w is None or pd.isna(w) else w): float(v) for w, v in zip(dd_trend['Snapshot'], dd_trend[DD])}


# History Lines
def _add_line(chart, data, col, n, color, size=6, line=True):
    chart.add_data(Reference(data, min_col=col, min_row=1, max_row=n + 1), titles_from_data=True)
    series = chart.series[-1]
    series.smooth = False
    if line:
        series.graphicalProperties.line.solidFill = color
        series.graphicalProperties.line.width = 28575
    else:
        series.graphicalProperties.line.noFill = True
    series.marker.symbol = 'circle' if size else 'none'
    if size:
        series.marker.size = size
        series.marker.graphicalProperties = GraphicalProperties(solidFill=color)
        series.marker.graphicalProperties.line.solidFill = color
    return series


# the newest value
def _label_last(series, last, color, position='t'):
    if last is None:
        return
    hidden = dict(showSerName=False, showCatName=False, showLegendKey=False, showPercent=False)
    label = DataLabel(idx=last, showVal=True, dLblPos=position, **hidden)
    label.txPr = rich_text(color, 1000, bold=True)
    series.dLbls = DataLabelList(dLbl=[label], showVal=False, **hidden)


# history axis range
def axis_bounds(values, pad=0.15, ticks=5):
    seen = [v for v in values if v is not None]
    if not seen:
        return None
    low, high = min(seen), max(seen)
    span = (high - low) or abs(high) * 0.1 or 1.0
    raw = span * (1 + 2 * pad) / ticks
    power = 10 ** math.floor(math.log10(raw))
    step = next(m * power for m in (1, 2, 2.5, 5, 10) if m * power >= raw)
    bottom = math.floor((low - pad * span) / step) * step
    return (max(bottom, 0.0) if low >= 0 else bottom), math.ceil((high + pad * span) / step) * step


def _set_bounds(axis, bounds):
    if bounds is not None:
        axis.scaling.min, axis.scaling.max = bounds


# value on axis
def _height(value, bounds):
    low, high = bounds
    return (value - low) / (high - low) if high > low else 0.5


# the dd/D Level labels position
def _label_positions(values, last, bounds, dd_values, dd_last, dd_bounds):
    if last is None or dd_last is None:
        return 't', 't'
    d_on_top = _height(values[last], bounds) >= _height(dd_values[dd_last], dd_bounds)
    return ('t', 'b') if d_on_top else ('b', 't')


# dd history alone
def dd_history_graph(data, dd_trend):
    n = len(dd_trend)
    data.cell(row=1, column=1, value='Scores at')
    data.cell(row=1, column=2, value=DD)
    for i, (taken, v) in enumerate(zip(dd_trend['Snapshot'], dd_trend[DD]), start=2):
        data.cell(row=i, column=1, value=tick_label(taken))
        data.cell(row=i, column=2, value=float(v)).number_format = DD_FORMAT
    line = LineChart()
    _label_last(_add_line(line, data, 2, n, PINK), n - 1, PINK)
    line.set_categories(Reference(data, min_col=1, min_row=2, max_row=n + 1))
    line.legend = None
    style_axis(line.x_axis)
    style_axis(line.y_axis, DD, gridlines=True, number_format=DD_FORMAT)
    _set_bounds(line.y_axis, axis_bounds([float(v) for v in dd_trend[DD]]))
    return dark_graph(line, f"{DD} History ({dd_trend[DD].iloc[-1]:,.0f} {DD})", FULL_W, FULL_H)


# D level over its whole history: each snapshot for CH, each day for YARG
# dd_trend: dd at the same points, on a second axis (for RATING = "both")
# level: the report's level, which colors the line
def history_graph(data, trend, dd_trend=None, level=None):
    n = len(trend)
    values = [None if v is None or v != v else float(v) for v in trend[D_LEVEL]]
    levels = [str(v).lower() if isinstance(v, str) and v else '' for v in
              (trend['Level'] if 'Level' in trend else [None] * n)]
    shown = [lvl for lvl in LEVEL_COLORS if lvl in levels]
    dd_at = _dd_by_point(dd_trend) if dd_trend is not None and len(dd_trend) else None
    dd_col = 3 + len(shown)
    for col, head in enumerate(['Scores at', D_LEVEL] + [lvl.title() for lvl in shown], start=1):
        data.cell(row=1, column=col, value=head)
    if dd_at is not None:
        data.cell(row=1, column=dd_col, value=DD)
    dd_values = []
    for i, (taken, v, at) in enumerate(zip(trend['Snapshot'], values, levels), start=2):
        data.cell(row=i, column=1, value=tick_label(taken))
        data.cell(row=i, column=2, value=v).number_format = YOUR_D_DECIMALS
        for col, lvl in enumerate(shown, start=3):
            data.cell(row=i, column=col, value=v if at == lvl else None)
        if dd_at is not None:
            key = None if taken is None or pd.isna(taken) else taken
            dd_values.append(dd_at.get(key))
            data.cell(row=i, column=dd_col, value=dd_values[-1]).number_format = DD_FORMAT

    line = LineChart()
    line_color = LEVEL_COLORS.get(level, YOUR_D_COLOR)
    series = _add_line(line, data, 2, n, line_color, size=0 if shown else 6)
    line.set_categories(Reference(data, min_col=1, min_row=2, max_row=n + 1))
    if shown:
        for col, lvl in enumerate(shown, start=3):
            _add_line(line, data, col, n, LEVEL_COLORS[lvl], size=8, line=False)
        line.display_blanks = 'gap'
        line.legend.legendEntry = [LegendEntry(idx=0, delete=True)]
    elif dd_at is None:
        line.legend = None
    last = max((i for i, v in enumerate(values) if v is not None), default=None)
    dd_last = max((i for i, v in enumerate(dd_values) if v is not None), default=None)
    bounds, dd_bounds = axis_bounds(values), axis_bounds(dd_values)
    d_position, dd_position = _label_positions(values, last, bounds, dd_values, dd_last, dd_bounds)
    _label_last(series, last, TEXT, d_position)
    style_axis(line.x_axis)
    style_axis(line.y_axis, D_LEVEL, gridlines=True, number_format='0.00')
    _set_bounds(line.y_axis, bounds)
    title, facts = 'D Level History', []
    tier = None if last is None else tier_position(values[last])
    if tier is not None:
        facts += [f'D {values[last]:.3f}', f'{CALCTIER} {tier:.2f}']
    if dd_at is not None:
        dd_line = LineChart()
        _label_last(_add_line(dd_line, data, dd_col, n, PINK), dd_last, PINK, dd_position)
        dd_line.y_axis.axId = 200
        dd_line.y_axis.crosses = 'max'
        style_axis(dd_line.y_axis, DD, number_format=DD_FORMAT)
        _set_bounds(dd_line.y_axis, dd_bounds)
        line += dd_line
        title = f'D Level & {DD} History'
        if dd_last is not None:
            facts.append(f'{dd_values[dd_last]:,.0f} {DD}')
    subtitle = '  |  '.join(facts) or None
    right = PLOT_LEFT if dd_at is not None else None
    return dark_graph(line, title, FULL_W, FULL_H, subtitle, right)


# trend: D level/dd over time
def add_graphs(spreadsheet, trend, game, page_title, tables, kpis, caption, warning, dd_trend=None, title_tag=None,
               level=None):
    star_colors = [STAR_COLORS[game.key].get(v, GRAY) for v in game.star_values]
    graphs = spreadsheet.create_sheet(SHEET)
    data = spreadsheet.create_sheet(GRAPH_DATA)
    data.sheet_state = 'hidden'
    write_headline(graphs, page_title, kpis, caption, warning, title_tag)
    for r, height in STRIP_HEIGHTS.items():
        graphs.row_dimensions[r].height = height

    # Graph Data: D level history, EMHX Completion, the mixes and coverage
    blocks, col = {}, MIX_COL
    for key in ('star_mix', 'accuracy_mix', 'coverage'):
        blocks[key] = write_data_table(data, tables[key], 1, col)
        col = blocks[key]['last_col'] + 2

    # D Level/dd history
    row = TOP
    if trend is not None and len(trend):
        place_graph(graphs, history_graph(data, trend, dd_trend, level), LEFT, row, FULL_W, FULL_H)
        row += FULL_H + GAP
    elif dd_trend is not None and len(dd_trend):
        place_graph(graphs, dd_history_graph(data, dd_trend), LEFT, row, FULL_W, FULL_H)
        row += FULL_H + GAP

    # coverage by CalcTier, EMHX Completion
    half = (HALF_W, HALF_H)
    coverage = tier_bar(data, blocks['coverage'], 2, 3, 'stacked', [PLAYED_COLOR, UNPLAYED_COLOR],
                        'Coverage by CalcTier', 'Charts', size=half)
    place_graph(graphs, coverage, LEFT, row, HALF_W, HALF_H)
    place_graph(graphs, completion_bar(data, tables['completion']), RIGHT, row, HALF_W, HALF_H)
    row += HALF_H + GAP

    # the star and accuracy mixes by CalcTier
    g = blocks['star_mix']
    star_mix = tier_bar(data, g, 2, 1 + len(game.star_values), 'percentStacked', star_colors,
                        'Star Mix by CalcTier', 'Share of played', '0%', rows_end=g['last_row'] - 1, size=half)
    place_graph(graphs, star_mix, LEFT, row, HALF_W, HALF_H)
    g = blocks['accuracy_mix']
    accuracy = tier_bar(data, g, 2, 1 + len(ACCURACY_ORDER), 'percentStacked',
                        [ACCURACY_COLORS[name] for name in ACCURACY_ORDER], 'Accuracy Mix by CalcTier',
                        'Share of played', '0%', rows_end=g['last_row'] - 1, size=half)
    place_graph(graphs, accuracy, RIGHT, row, HALF_W, HALF_H)