"""
GRAPH HELPERS: building and placing the report's graphs, shared by the Graphs tab and the target tabs
- dark graph frames
- titles & axes
- series colors
- bar graphs
- placing a graph in cm (place_graph), so graphs land the same in Excel and LibreOffice

other colors and font settings are in theme.py
"""


from openpyxl.chart import BarChart, Reference
from openpyxl.chart.layout import Layout, ManualLayout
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
from openpyxl.utils.units import cm_to_EMU

from d_level.columns import CALCTIER
from d_level.report.theme import (
    AXIS,
    BG,
    FONT_NAME,
    GRID,
    TEXT,
)

def chars(color, size=900, bold=False):
    return CharacterProperties(sz=size, b=bold, solidFill=color, latin=DrawingFont(typeface=FONT_NAME))


def rich_text(color, size=900, bold=False):
    props = chars(color, size, bold)
    return RichText(p=[Paragraph(pPr=ParagraphProperties(defRPr=props), endParaRPr=props)])


# History title with subtitle data
def graph_title(text, size=1200, subtitle=None):
    props = chars(TEXT, size, bold=True)
    paras = [Paragraph(pPr=ParagraphProperties(defRPr=props), r=[RegularTextRun(rPr=props, t=text)])]
    if subtitle:
        small = chars(TEXT, 1000)
        paras.append(Paragraph(pPr=ParagraphProperties(defRPr=small), r=[RegularTextRun(rPr=small, t=subtitle)]))
    return Title(tx=Text(rich=RichText(p=paras)), overlay=False)


def style_axis(axis, title=None, gridlines=False, number_format=None):
    axis.delete = False
    axis.txPr = rich_text(TEXT)
    axis.spPr = GraphicalProperties(ln=LineProperties(solidFill=AXIS))
    if title:
        axis.title = graph_title(title, size=900)
    if gridlines and axis.majorGridlines is not None:
        axis.majorGridlines.spPr = GraphicalProperties(ln=LineProperties(solidFill=GRID))
    elif not gridlines:
        axis.majorGridlines = None
    if number_format:
        axis.numFmt = number_format


# Plot area margins inside a chart's frame, in cm
PLOT_TOP = 1.1
SUBTITLE_TOP = 0.45
PLOT_LEFT = 1.7
PLOT_RIGHT = 0.4
PLOT_BOTTOM = 1.25
LEGEND_BOTTOM = 0.75

# fill chart minus margins
def fill_plot(chart, width, height, right=None, subtitle=False):
    left, right = PLOT_LEFT, PLOT_RIGHT if right is None else right
    top = PLOT_TOP + (SUBTITLE_TOP if subtitle else 0.0)
    bottom = PLOT_BOTTOM + (LEGEND_BOTTOM if chart.legend is not None else 0.0)
    chart.plot_area.layout = Layout(manualLayout=ManualLayout(
        layoutTarget='inner', xMode='edge', yMode='edge', x=left / width, y=top / height,
        w=max(width - left - right, 1.0) / width, h=max(height - top - bottom, 1.0) / height))


def dark_graph(chart, title, width, height, subtitle=None, right=None):
    chart.title = graph_title(title, subtitle=subtitle)
    chart.width, chart.height = width, height
    chart.graphical_properties = GraphicalProperties(solidFill=BG, ln=LineProperties(solidFill=GRID))
    chart.plot_area.graphicalProperties = GraphicalProperties(solidFill=BG)
    if chart.legend is not None:
        chart.legend.txPr = rich_text(TEXT)
        chart.legend.position = 'b'
    fill_plot(chart, width, height, right, bool(subtitle))
    return chart


def color_series(chart, colors):
    for series, color in zip(chart.series, colors):
        series.graphicalProperties.solidFill = color
        series.graphicalProperties.line.solidFill = color

# excel and libre office don't play nice unless we anchor things in metric
def place_graph(worksheet, chart, x_cm, y_cm, w_cm, h_cm):
    chart.width, chart.height = w_cm, h_cm
    chart.anchor = AbsoluteAnchor(
        pos=XDRPoint2D(cm_to_EMU(x_cm), cm_to_EMU(y_cm)),
        ext=XDRPositiveSize2D(cm_to_EMU(w_cm), cm_to_EMU(h_cm)))
    worksheet.add_chart(chart)


def bar_graph(sheet, g, first_col_offset, last_col_offset, grouping, rows_end=None):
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
    chart = bar_graph(sheet, g, first_col_offset, last_col_offset, grouping, rows_end)
    color_series(chart, colors)
    style_axis(chart.x_axis, CALCTIER)
    chart.x_axis.scaling.orientation = 'maxMin'
    chart.y_axis.crosses = 'max'
    style_axis(chart.y_axis, y_title, gridlines=True, number_format=y_format)
    return dark_graph(chart, title, *size)