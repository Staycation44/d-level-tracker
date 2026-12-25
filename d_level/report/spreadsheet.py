"""
SPREADSHEET: writes ReportData to the report .xlsx: every tab, their order and colors
"""

import pathlib

import pandas as pd

from d_level.errors import LevelError
from d_level.report import dd_tab, detail_tab, graphs_data, graphs_tab, session_tab, target_tabs
from d_level.report.theme import (
    GRAPHS_BLUE,
    GOLD,
    LEVEL_COLORS,
    TEAL,
    VIOLET,
)


def detail_sheet_name(level):
    return f"{level.title()} Detail"


def write_spreadsheet(data, out_path):
    game = data.game
    extra = dd_tab.DETAIL_COLUMNS if data.dd is not None else ()
    drop = () if data.show_d else (detail_tab.CONTRIBUTION,)
    details = {}
    for level, frame in data.details.items():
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
        tab_colors = {}
        tabs = [(r, target_tabs.write_target_tab, GOLD) for r in progress.targets] \
            + [(r, target_tabs.write_list_tab, dd_tab.COLOR if r.dd else TEAL) for r in progress.lists]
        for r, write, color in tabs:
            name = target_tabs.sheet_name(r.name, spreadsheet.sheetnames)
            write(spreadsheet.create_sheet(name), r, suffix, tag, data.credit)
            tab_colors[name] = color
        with_dd, show_d = data.dd is not None, data.show_d
        sections = ([session_tab.d_level_section(data.your_d)] if show_d else []) \
            + ([dd_tab.session_section(data.dd)] if with_dd else [])
        session_tab.write_session(spreadsheet.create_sheet('Session'), progress.session, progress.targets,
                                  progress.goal_moves, suffix, sections, tag)
        if with_dd:
            dd_tab.write_dd(spreadsheet.create_sheet(dd_tab.SHEET), data.dd, suffix, tag, data.credit)
        kpis = (graphs_data.headline(data.joined.completed, data.joined.counts, data.passed)
                + graphs_data.playtime_headline(data.playtime)
                + (graphs_data.your_d_headline(data.your_d) if show_d else [])
                + (dd_tab.headline(data.dd) if with_dd else []))
        # header caption
        caption = "   |   ".join(p for p in (graphs_data.library_line(data.joined.counts), data.caption) if p)
        graphs_tab.add_graphs(spreadsheet, data.your_d.trend if show_d else None, game, data.page_title, data.tables,
                              kpis, caption, data.warning, dd_trend=data.dd.trend if with_dd else None,
                              title_tag=tag, level=data.level)

        for name, (_level, out) in details.items():
            detail_tab.write_detail(writer.sheets[name], game, len(out), extra, drop)

        # tab order and colors
        colors = {graphs_tab.SHEET: GRAPHS_BLUE, 'Session': VIOLET, **tab_colors, dd_tab.SHEET: dd_tab.COLOR,
                  **{name: LEVEL_COLORS[level] for name, (level, _out) in details.items()}}
        order = [n for n in colors if n in spreadsheet.sheetnames]
        for i, name in enumerate(order):
            spreadsheet.move_sheet(name, offset=i - spreadsheet.sheetnames.index(name))
        for name in order:
            spreadsheet[name].sheet_properties.tabColor = colors[name]
        spreadsheet.active = 0