"""
Lead guitar progress tracking by D Level for Clone Hero, YARG, and Rock Band 3, on a vendored/trimmed copy of fretwork

d_level/         shared code across games
    clonehero/   CH: score files, snapshots, and scoring rules
    yarg/        YARG: score files, snapshots, and scoring rules
    rb3/         RB3: save files, snapshots, scoring rules, and the reference table of D scores by song id
    library/     Song data -> fretwork cache -> Library data csv
    progress/    the library table + a game's scores -> D Level, dd, targets, playlists, Step up, Session
    report/      the spreadsheet builder/formatting, one module per tab
"""

import pathlib

__version__ = "v1.0.1"

PROJECT_DIR = pathlib.Path(__file__).resolve().parent.parent