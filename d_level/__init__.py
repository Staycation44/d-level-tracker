"""
Lead guitar progress tracking by D Level for Clone Hero and YARG, built on a vendored/trimmed copy of fretwork

d_level/         Shared code for both games
    clonehero/   CH: score files, snapshots, and scoring rules
    yarg/        YARG: score files, snapshots, and scoring rules
    library/     Song data -> fretwork cache -> Library data csv
    progress/    the library table + a game's scores -> D level, targets, Session
    report/      the spreadsheet builder/formatting
"""

import pathlib

__version__ = "0.9.3"

PROJECT_DIR = pathlib.Path(__file__).resolve().parent.parent
