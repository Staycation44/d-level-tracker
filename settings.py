"""
SETTINGS:
UPDATING THE REPORT
Clone Hero and YARG are separate updates, each with its own report:
    update_ch.bat     OR   python -m d_level ch       =>    reports/ch_report.xlsx
    update_yarg.bat   OR   python -m d_level yarg     =>    reports/yarg_<profile>_report.xlsx

Nothing is required (unless you have a portable or non-standard install):
the library pulls song folders you've added in Clone Hero and YARG, read from each game's settings, 
each game's scores are found where a standard install keeps them

Both updates share one song cache - each report covers the songs in that game's song folders
"""

# ---------
# LIBRARY
# ---------

# which games to scan: "both" (Clone Hero + YARG), "ch", or "yarg"
LIBRARY_GAMES = "both"


# -----------
# Clone Hero
# -----------
# set only when Clone Hero is portable or you have a weird docs location
# None = a standard install:
#   settings.ini   Documents\Clone Hero (Windows), ~/Clone Hero (macOS), ~/.clonehero (Linux)
#   scores         %USERPROFILE%\AppData\LocalLow\srylain Inc_\Clone Hero\scoredata.bin (Windows)
#                  ~/Library/Application Support/com.srylain.CloneHero/scoredata.bin (macOS)
#                  ~/.config/unity3d/srylain Inc_/Clone Hero/scoredata.bin (Linux)
CH_PORTABLE_PATH = None


# -----
# YARG
# -----
# The YARG profile(s) to report:
#   None = the profile with the most guitar plays
#   "Player1" = a specific profile in quotes
#   ["Player1", "LeftyFlip"] = a list of profiles
#   "all" = every profile with at least YARG_MIN_PLAYS guitar plays.
#
# Each profile gets a separate report (reports/yarg_<profile>_report.xlsx)
YARG_PROFILE = None

# Which YARG build's scores to report - "auto" (build with recent plays), "nightly", or "release"
# Standard locations:
#   Windows  %USERPROFILE%\AppData\LocalLow\YARC\YARG\<build>\scores\scores.db
#   macOS    ~/Library/Application Support/YARC/YARG/<build>/scores/scores.db
#   Linux    ~/.config/unity3d/YARC/YARG/<build>/scores/scores.db
YARG_BUILD = "auto"

# YARG's data folder, if YARG keeps it somewhere non-standard
# (the folder holding settings.json and scores\ - YARG's "Open Persistent Data Path" button opens it)
# None = the standard places (launcher nightly / release, or a portable download)
YARG_DATA_PATH = None


# ========================================================================
# ADVANCED - probably leave these alone unless you know what you're doing
# ========================================================================

# The guitar plays needed for "all" to pick up a profile ("New Profile" is ignored)
YARG_MIN_PLAYS = 20

# Working Level = the EMHX level with the most new or improved results in the latest session
# "auto" or name one: "easy", "medium", "hard", or "expert"
WORKING_LEVEL = "auto"

# Which levels get a Detail tab
# auto is your working level + next higher
DETAIL_LEVELS = "auto"

# Read these song folder(s) instead of the ones Clone Hero and YARG list
# Scores only match songs the games themselves load - this was for some tests
OVERRIDE_LIBRARY_PATH = None