"""
Lead guitar progress tracking by D Level for Clone Hero, YARG, and Rock Band 3, on a vendored/trimmed copy of fretwork

d_level/         shared code across games
    clonehero/   CH: score files, snapshots, and scoring rules
    yarg/        YARG: score files, snapshots, and scoring rules
    rb3/         RB3: save files, snapshots, scoring rules, and the reference table of D scores by song id
    library/     Song data -> fretwork cache -> Library data csv
    progress/    the library table + a game's scores -> what the report shows
        data        join.py, plays.py, results.py, official.py
        D Level     d_model.py, level_fit.py, working_level.py, below_expected.py
        dd          dd.py, dd_gains.py
        lists       playlists.py, chart_list.py, climb.py
        targets     targets.py, session.py
    report/      compute.py works out the report, spreadsheet.py writes it
"""

import pathlib

__version__ = "1.1.2"

PROJECT_DIR = pathlib.Path(__file__).resolve().parent.parent