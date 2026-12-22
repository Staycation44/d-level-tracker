"""
CHART LIST: what Climb, Below expected and dd gains hand the report: a name, the lines under it, and one table
"""

import dataclasses

import pandas as pd

from d_level.columns import CALCTIER
from d_level.progress import level_fit


@dataclasses.dataclass
class ChartList:
    name: str
    lines: list
    title: str = None               # the table's title
    table: pd.DataFrame = None      # None without a D Level to build it from


# the columns every list starts with
CHART_COLUMNS = ["Title", "Artist", "Charter", "Level", CALCTIER, "D"]


def chart_row(c):
    return {"Title": c["title"], "Artist": c["artist"], "Charter": c["charter"], "Level": c["level"].title(),
            CALCTIER: c["group"], "D": c["D"]}


# no D Level yet
def without_level(name, yd):
    return ChartList(name, [level_fit.no_level_line(yd)])