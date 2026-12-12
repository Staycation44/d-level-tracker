"""
CHARTS: the header strip (title, caption, KPIs) + charts showing library coverage, star mix, accuracy mix, and D Level/dd history
- dark chart frames
- titles & axes
- series colors
- bar charts
- placing a chart in cm (place_chart), so charts land the same in Excel and LibreOffice

other colors and font settings are in theme.py
"""

import math

import pandas as pd
from openpyxl.chart import BarChart, LineChart, PieChart, Reference
from openpyxl.chart.label import DataLabel, DataLabelList
from openpyxl.chart.layout import Layout, ManualLayout
from openpyxl.chart.legend import LegendEntry
from openpyxl.chart.marker import DataPoint
from openpyxl.chart.shapes import GraphicalProperties
from openpyxl.chart.text import RichText, Text
from openpyxl.chart.title import Title
from openpyxl.drawing.line import LineProperties
from openpyxl.drawing.spreadsheet_drawing import AbsoluteAnchor
from openpyxl.drawing.text import (
    CharacterProperties,
    Paragraph,
    ParagraphProperties,
    RegularTextRun,
)
from openpyxl.drawing.text import Font as DrawingFont
from openpyxl.drawing.xdr import XDRPoint2D, XDRPositiveSize2D
from openpyxl.styles import Alignment, Border, PatternFill, Side
from openpyxl.utils.units import cm_to_EMU

from d_level.columns import D_LEVEL
from d_level.progress.official import tier_position
from d_level.progress.pp import NAME as PP_NAME
from d_level.report.detail_tab import ACCURACY_ORDER
from d_level.report.theme import (
    ACCURACY_COLORS,
    ALT_FILL,
    AXIS,
    BG,
    CALCTIER,
    FONT_NAME,
    GRAY,
    GRID,
    HEADLINE_GROUPS,
    KPI_FONT,
    LEVEL_COLORS,
    MUTED,
    NOTE_FONT,
    PINK,
    PLAYED_COLOR,
    STAR_COLORS,
    TEXT,
    UNPLAYED_COLOR,
    WARN_FONT,
    YOUR_D_COLOR,
    YOUR_D_DECIMALS,
    paint_canvas,
    put_label,
    put_title,
    style_header_cell,
)

# ---------------
# chart helpers
# ---------------

def chars(color, size=900, bold=False):
    return CharacterProperties(sz=size, b=bold, solidFill=color, latin=DrawingFont(typeface=FONT_NAME))


def rich_text(color, size=900, bold=False):
    props = chars(color, size, bold)
    return RichText(p=[Paragraph(pPr=ParagraphProperties(defRPr=props), endParaRPr=props)])


def chart_title(text, size=1200, color=TEXT):
    props = chars(color, size, bold=True)
    para = Paragraph(pPr=ParagraphProperties(defRPr=props), r=[RegularTextRun(rPr=props, t=text)])
    return Title(tx=Text(rich=RichText(p=[para])), overlay=False)


def style_axis(axis, title=None, gridlines=False, number_format=None):
    axis.delete = False
    axis.txPr = rich_text(MUTED)
    axis.spPr = GraphicalProperties(ln=LineProperties(solidFill=AXIS))
    if title:
        axis.title = chart_title(title, size=900, color=MUTED)
    if gridlines and axis.majorGridlines is not None:
        axis.majorGridlines.spPr = GraphicalProperties(ln=LineProperties(solidFill=GRID))
    elif not gridlines:
        axis.majorGridlines = None
    if number_format:
        axis.numFmt = number_format


# Plot area margins inside a chart's frame, in cm
PLOT_TOP = 1.1
PLOT_LEFT = 1.7
PLOT_RIGHT = 0.4
PLOT_BOTTOM = 1.25
LEGEND_BOTTOM = 0.75

# fill chart minus margins
def fill_plot(chart, width, height, right=None):
    if isinstance(chart, PieChart):
        left, top, right, bottom = 0.4, PLOT_TOP, 4.0, 0.4
    else:
        left, top, right = PLOT_LEFT, PLOT_TOP, PLOT_RIGHT if right is None else right
        bottom = PLOT_BOTTOM + (LEGEND_BOTTOM if chart.legend is not None else 0.0)
    chart.plot_area.layout = Layout(manualLayout=ManualLayout(
        layoutTarget='inner', xMode='edge', yMode='edge', x=left / width, y=top / height,
        w=max(width - left - right, 1.0) / width, h=max(height - top - bottom, 1.0) / height))


def dark_chart(chart, title, width, height):
    chart.title = chart_title(title)
    chart.width, chart.height = width, height
    chart.graphical_properties = GraphicalProperties(solidFill=BG, ln=LineProperties(solidFill=GRID))
    chart.plot_area.graphicalProperties = GraphicalProperties(solidFill=BG)
    if chart.legend is not None:
        chart.legend.txPr = rich_text(TEXT)
        chart.legend.position = 'b'
    fill_plot(chart, width, height)
    return chart


def color_series(chart, colors):
    for series, color in zip(chart.series, colors):
        series.graphicalProperties.solidFill = color
        series.graphicalProperties.line.solidFill = color

# excel and libre office don't play nice unless we anchor things in metric
def place_chart(worksheet, chart, x_cm, y_cm, w_cm, h_cm):
    chart.width, chart.height = w_cm, h_cm
    chart.anchor = AbsoluteAnchor(
        pos=XDRPoint2D(cm_to_EMU(x_cm), cm_to_EMU(y_cm)),
        ext=XDRPositiveSize2D(cm_to_EMU(w_cm), cm_to_EMU(h_cm)))
    worksheet.add_chart(chart)


def bar_chart(sheet, g, first_col_offset, last_col_offset, grouping, rows_end=None):
    chart = BarChart()
    chart.type = 'col'
    chart.grouping = grouping
    chart.gapWidth = 60
    if grouping != 'clustered':
        chart.overlap = 100
    last_row = rows_end if rows_end is not None else g['last_row']
    chart.add_data(Reference(sheet, min_col=g['col'] + first_col_offset, max_col=g['col'] + last_col_offset,
                             min_row=g['header_row'], max_row=last_row), titles_from_data=True)
    chart.set_categories(Reference(sheet, min_col=g['col'], min_row=g['first_row'], max_row=last_row))
    return chart

# standard calctier chart used in a few places
def tier_bar(sheet, g, first_col_offset, last_col_offset, grouping, colors, title, y_title, y_format=None,
             rows_end=None, size=(17.0, 9.0)):
    chart = bar_chart(sheet, g, first_col_offset, last_col_offset, grouping, rows_end)
    color_series(chart, colors)
    style_axis(chart.x_axis, CALCTIER)
    chart.x_axis.scaling.orientation = 'maxMin'
    chart.y_axis.crosses = 'max'
    style_axis(chart.y_axis, y_title, gridlines=True, number_format=y_format)
    return dark_chart(chart, title, *size)


# -----------
# Charts tab
# -----------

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
        # each group gets its own color
        edge = Side(style='medium', color=accent) if previous is not None and group != previous else None
        head.border = Border(bottom=Side(style='medium', color=accent), left=edge)
        cell.border = Border(left=edge)
        previous = group
    worksheet.row_dimensions[4].height = 30
    worksheet.row_dimensions[5].height = 28
    worksheet.freeze_panes = 'A6'



# hidden sheet for chart values
CHART_DATA = 'Chart data'

# formatting bs
PIE_COL = 10
MIX_COL = 20

# cm grid under the frozen headline strip (rows 1-5)
# because excel is a nightmare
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


# Songs by Stars: only the ratings with a count above 0
def stars_pie(data, stars, game):
    colors = dict(zip(list(stars['Stars']), [STAR_COLORS[game.key].get(v, GRAY) for v in game.star_values]
                      + [UNPLAYED_COLOR]))
    shown = stars.loc[stars['Songs'] > 0, ['Stars', 'Songs']]
    g = write_data_table(data, shown, 1, PIE_COL)
    pie = PieChart()
    pie.add_data(Reference(data, min_col=PIE_COL + 1, min_row=g['header_row'], max_row=g['last_row']),
                 titles_from_data=True)
    pie.set_categories(Reference(data, min_col=PIE_COL, min_row=g['first_row'], max_row=g['last_row']))
    for idx, label in enumerate(shown['Stars']):
        point = DataPoint(idx=idx)
        point.graphicalProperties.solidFill = colors[label]
        point.graphicalProperties.line.solidFill = BG
        pie.series[0].dPt.append(point)
    pie.dataLabels = DataLabelList()
    pie.dataLabels.showPercent = True
    pie.dataLabels.showVal = False
    pie.dataLabels.showCatName = False
    pie.dataLabels.showSerName = False
    pie.dataLabels.showLeaderLines = False
    pie.dataLabels.showLegendKey = False
    pie.dataLabels.txPr = rich_text(TEXT, 900, bold=True)
    dark_chart(pie, 'Songs by Stars', HALF_W, HALF_H)
    pie.legend.position = 'r'
    return pie


PP_FORMAT = '#,##0'


def _pp_by_point(pp_trend):
    return {(None if w is None or pd.isna(w) else w): float(v) for w, v in zip(pp_trend['Snapshot'], pp_trend['pp'])}


# the dd line: secondary axis beside D level, or as the chart's only line (when RATING = "dd")
def _pp_series(chart, data, col, n, last, position='t'):
    chart.add_data(Reference(data, min_col=col, min_row=1, max_row=n + 1), titles_from_data=True)
    series = chart.series[-1]
    series.smooth = False
    series.graphicalProperties.line.solidFill = PINK
    series.graphicalProperties.line.width = 28575
    series.marker.symbol = 'circle'
    series.marker.size = 6
    series.marker.graphicalProperties = GraphicalProperties(solidFill=PINK)
    series.marker.graphicalProperties.line.solidFill = PINK
    if last is not None:
        label = DataLabel(idx=last, showVal=True, showSerName=False, showCatName=False, showLegendKey=False,
                          showPercent=False, dLblPos=position)
        label.txPr = rich_text(PINK, 1000, bold=True)
        series.dLbls = DataLabelList(dLbl=[label], showVal=False, showSerName=False, showCatName=False,
                                     showLegendKey=False, showPercent=False)
    return series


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
def _label_positions(values, last, bounds, pp_values, pp_last, pp_bounds):
    if last is None or pp_last is None:
        return 't', 't'
    d_on_top = _height(values[last], bounds) >= _height(pp_values[pp_last], pp_bounds)
    return ('t', 'b') if d_on_top else ('b', 't')


# dd alone over its history
def pp_history_chart(data, pp_trend):
    n = len(pp_trend)
    data.cell(row=1, column=1, value='Scores at')
    data.cell(row=1, column=2, value=PP_NAME)
    for i, (taken, v) in enumerate(zip(pp_trend['Snapshot'], pp_trend['pp']), start=2):
        data.cell(row=i, column=1, value=tick_label(taken))
        data.cell(row=i, column=2, value=float(v)).number_format = PP_FORMAT
    line = LineChart()
    _pp_series(line, data, 2, n, n - 1 if n else None)
    line.set_categories(Reference(data, min_col=1, min_row=2, max_row=n + 1))
    line.legend = None
    style_axis(line.x_axis)
    style_axis(line.y_axis, PP_NAME, gridlines=True, number_format=PP_FORMAT)
    _set_bounds(line.y_axis, axis_bounds([float(v) for v in pp_trend['pp']]))
    return dark_chart(line, f"{PP_NAME} History ({pp_trend['pp'].iloc[-1]:,.0f} {PP_NAME})", FULL_W, FULL_H)


# D level over its whole history: each snapshot for CH, each day for YARG
# pp_trend: dd at the same points, on a second axis (for RATING = "both")
def history_chart(data, trend, pp_trend=None):
    n = len(trend)
    values = [None if v is None or v != v else float(v) for v in trend[D_LEVEL]]
    levels = [str(v).lower() if isinstance(v, str) and v else '' for v in
              (trend['Level'] if 'Level' in trend else [None] * n)]
    shown = [lvl for lvl in LEVEL_COLORS if lvl in levels]
    working = next((lvl for lvl in reversed(levels) if lvl in LEVEL_COLORS), None)
    pp_at = _pp_by_point(pp_trend) if pp_trend is not None and len(pp_trend) else None
    pp_col = 3 + len(shown)
    for col, head in enumerate(['Scores at', D_LEVEL] + [lvl.title() for lvl in shown], start=1):
        data.cell(row=1, column=col, value=head)
    if pp_at is not None:
        data.cell(row=1, column=pp_col, value=PP_NAME)
    pp_values = []
    for i, (taken, v, at) in enumerate(zip(trend['Snapshot'], values, levels), start=2):
        data.cell(row=i, column=1, value=tick_label(taken))
        data.cell(row=i, column=2, value=v).number_format = YOUR_D_DECIMALS
        for col, lvl in enumerate(shown, start=3):
            data.cell(row=i, column=col, value=v if at == lvl else None)
        if pp_at is not None:
            key = None if taken is None or pd.isna(taken) else taken
            pp_values.append(pp_at.get(key))
            data.cell(row=i, column=pp_col, value=pp_values[-1]).number_format = PP_FORMAT

    line = LineChart()
    line.add_data(Reference(data, min_col=2, min_row=1, max_row=n + 1), titles_from_data=True)
    line.set_categories(Reference(data, min_col=1, min_row=2, max_row=n + 1))
    series = line.series[0]
    line_color = LEVEL_COLORS[working] if working else YOUR_D_COLOR
    series.graphicalProperties.line.solidFill = line_color
    series.graphicalProperties.line.width = 28575
    series.smooth = False
    if shown:
        series.marker.symbol = 'none'
        for col, lvl in enumerate(shown, start=3):
            line.add_data(Reference(data, min_col=col, min_row=1, max_row=n + 1), titles_from_data=True)
            s_lvl = line.series[-1]
            s_lvl.smooth = False
            s_lvl.graphicalProperties.line.noFill = True
            s_lvl.marker.symbol = 'circle'
            s_lvl.marker.size = 8
            s_lvl.marker.graphicalProperties = GraphicalProperties(solidFill=LEVEL_COLORS[lvl])
            s_lvl.marker.graphicalProperties.line.solidFill = LEVEL_COLORS[lvl]
        line.display_blanks = 'gap'
        line.legend.legendEntry = [LegendEntry(idx=0, delete=True)]
    else:
        series.marker.symbol = 'circle'
        series.marker.size = 6
        series.marker.graphicalProperties = GraphicalProperties(solidFill=line_color)
        series.marker.graphicalProperties.line.solidFill = line_color
        if pp_at is None:
            line.legend = None
    last = max((i for i, v in enumerate(values) if v is not None), default=None)
    pp_last = max((i for i, v in enumerate(pp_values) if v is not None), default=None)
    bounds, pp_bounds = axis_bounds(values), axis_bounds(pp_values)
    d_position, pp_position = _label_positions(values, last, bounds, pp_values, pp_last, pp_bounds)
    if last is not None:
        label = DataLabel(idx=last, showVal=True, showSerName=False, showCatName=False, showLegendKey=False,
                          showPercent=False, dLblPos=d_position)
        label.txPr = rich_text(TEXT, 1000, bold=True)
        series.dLbls = DataLabelList(dLbl=[label], showVal=False, showSerName=False, showCatName=False,
                                     showLegendKey=False, showPercent=False)
    style_axis(line.x_axis)
    style_axis(line.y_axis, D_LEVEL, gridlines=True, number_format='0.00')
    _set_bounds(line.y_axis, bounds)
    title = 'D Level History'
    tier = None if last is None else tier_position(values[last])
    if tier is not None:
        title += f' (D {values[last]:.3f}, {CALCTIER} {tier:.2f})'
    if pp_at is not None:
        pp_line = LineChart()
        _pp_series(pp_line, data, pp_col, n, pp_last, pp_position)
        pp_line.y_axis.axId = 200
        pp_line.y_axis.crosses = 'max'
        style_axis(pp_line.y_axis, PP_NAME, number_format=PP_FORMAT)
        _set_bounds(pp_line.y_axis, pp_bounds)
        line += pp_line
        title = title.replace('D Level History', f'D Level & {PP_NAME} History')
        if pp_last is not None:
            shown = f'{pp_values[pp_last]:,.0f} {PP_NAME}'
            title = title[:-1] + f' | {shown})' if title.endswith(')') else title + f' ({shown})'
    chart = dark_chart(line, title, FULL_W, FULL_H)
    if pp_at is not None:                       # room on the right for the pp axis
        fill_plot(chart, FULL_W, FULL_H, right=PLOT_LEFT)
    return chart


# trend: D level/dd over time
def add_charts(spreadsheet, trend, game, page_title, tables, kpis, caption, warning, pp_trend=None, title_tag=None):
    star_colors = [STAR_COLORS[game.key].get(v, GRAY) for v in game.star_values]
    charts = spreadsheet.create_sheet('Charts')
    data = spreadsheet.create_sheet(CHART_DATA)
    data.sheet_state = 'hidden'
    write_headline(charts, page_title.replace('progress', 'charts'), kpis, caption, warning, title_tag)
    for r, height in STRIP_HEIGHTS.items():
        charts.row_dimensions[r].height = height

    # Chart data: D level history (column A on), stars (PIE_COL), then the mixes and coverage side by side (MIX_COL on)
    blocks, col = {}, MIX_COL
    for key in ('star_mix', 'accuracy_mix', 'coverage'):
        blocks[key] = write_data_table(data, tables[key], 1, col)
        col = blocks[key]['last_col'] + 2

    # D Level/dd history
    row = TOP
    if trend is not None and len(trend):
        place_chart(charts, history_chart(data, trend, pp_trend), LEFT, row, FULL_W, FULL_H)
        row += FULL_H + GAP
    elif pp_trend is not None and len(pp_trend):
        place_chart(charts, pp_history_chart(data, pp_trend), LEFT, row, FULL_W, FULL_H)
        row += FULL_H + GAP

    # coverage by CalcTier, songs by stars
    half = (HALF_W, HALF_H)
    coverage = tier_bar(data, blocks['coverage'], 2, 3, 'stacked', [PLAYED_COLOR, UNPLAYED_COLOR],
                        'Coverage by CalcTier', 'Charts', size=half)
    place_chart(charts, coverage, LEFT, row, HALF_W, HALF_H)
    place_chart(charts, stars_pie(data, tables['stars'], game), RIGHT, row, HALF_W, HALF_H)
    row += HALF_H + GAP

    # the star and accuracy mixes by CalcTier
    g = blocks['star_mix']
    star_mix = tier_bar(data, g, 2, 1 + len(game.star_values), 'percentStacked', star_colors,
                        'Star mix by CalcTier', 'Share of played', '0%', rows_end=g['last_row'] - 1, size=half)
    place_chart(charts, star_mix, LEFT, row, HALF_W, HALF_H)
    g = blocks['accuracy_mix']
    accuracy = tier_bar(data, g, 2, 1 + len(ACCURACY_ORDER), 'percentStacked',
                        [ACCURACY_COLORS[name] for name in ACCURACY_ORDER], 'Accuracy mix by CalcTier',
                        'Share of played', '0%', rows_end=g['last_row'] - 1, size=half)
    place_chart(charts, accuracy, RIGHT, row, HALF_W, HALF_H)