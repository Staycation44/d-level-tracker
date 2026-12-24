"""
CHART LIST: what Climb, Below expected and dd gains hand the report: a name, the lines under it, and one table
"""

import dataclasses

import pandas as pd

from d_level.columns import CALCTIER
from d_level.progress import d_model, level_fit


@dataclasses.dataclass
class ChartList:
    name: str
    lines: list
    title: str = None               # the table's title
    table: pd.DataFrame = None      # None without a D Level to build it from
    charts: list = None             # the table's charts, row for row (Climb, for its +dd)
    styles: dict = dataclasses.field(default_factory=dict)      # its own columns: {name: (width, number format)}
    dd: bool = False                # a dd tab (colored like Top plays)


# the columns every list starts with
CHART_COLUMNS = ["Title", "Artist", "Charter", "Level", CALCTIER, "D"]

# Now, for a chart with no full-speed play
UNPLAYED = "Unplayed"


def chart_row(c):
    return {"Title": c["title"], "Artist": c["artist"], "Charter": c["charter"], "Level": c["level"].title(),
            CALCTIER: c["group"], "D": c["D"]}


# a played chart's D (scaled for speed)
def play_d(c):
    return d_model.effective_d(c["D"], c["current"].get("speed"))


# no D Level yet
def without_level(name, yd, dd=False):
    return ChartList(name, [level_fit.no_level_line(yd)], dd=dd)