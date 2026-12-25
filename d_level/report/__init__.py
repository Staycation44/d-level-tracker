"""
REPORT: library table + game scores combined into the progress spreadsheet (step 3 of each update, update.produce)

Reads working/library.csv / unanalyzed.csv and the game's score file, saves a snapshot of the score file when it has
changed and writes the report.xlsx, in two passes:

    compute.py          works out everything the spreadsheet shows (ReportData)
    spreadsheet.py      writes the report, one module per tab

Tabs in this order:
    Graphs          Summary header, D level & dd over time, coverage, EMHX Completion, star and accuracy mix     graphs_data.py, graphs_tab.py
    Session         what changed between the two newest snapshots, and what moved D level & dd                   session_tab.py
    Targets         every level: CH: 5★ 6★ 7★ FC  / YARG, RB3: 5★, Gold★, FC                                  target_tabs.py
    Playlists       Climb, Below Expected, dd Gains (every EMHX)                                                target_tabs.py
    Top Plays       the dd total and the top 100 plays                                                           dd_tab.py
    EMHX Detail     every chart at that level joined to its score, hardest D first                               detail_tab.py

RATING (settings.py) decides what the report rates you by:
    "both"      D level and dd side by side, one history chart with two axes
    "d_level"   no dd (original version)
    "dd"        no D level numbers, only dd data
"""

from d_level import bars, games
from d_level.columns import CHARTER
from d_level.report.compute import STEPS, compute_report
from d_level.report.spreadsheet import write_spreadsheet


# write the spreadsheet for the working/set level
def build_report(library, unanalyzed, score_file, level, out_path, caption, warning="", history=None,
                 game=games.CH, info=None, detail_levels="auto", quiet=False, rating="both", credit=CHARTER,
                 min_gain=1.0):
    steps = bars.Steps(STEPS, quiet)
    try:
        data = compute_report(library, unanalyzed, score_file, level, caption, warning, history, game, info,
                              detail_levels, steps, rating, credit, min_gain)
        write_spreadsheet(data, out_path)
        steps.next()
    finally:
        steps.close()
    return data.summary(out_path)