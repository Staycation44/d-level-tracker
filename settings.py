"""
SETTINGS:
UPDATING THE REPORT

==========
CH & YARG
==========
Clone Hero and YARG are separate updates, each with its own report:
    update_ch.bat     OR   python -m d_level ch       =>    reports/ch_report.xlsx
    update_yarg.bat   OR   python -m d_level yarg     =>    reports/yarg_<profile>_report.xlsx
    update_rb3.bat    OR   python -m d_level rb3      =>    reports/rb3_report.xlsx

Nothing is required for CH & YARG (unless you have a portable or non-standard install):
the library pulls song folders you've added in Clone Hero and YARG read from game settings,
each game's scores are found where a standard install keeps them

Both updates share one song cache - each report covers the songs in that game's song folders

=======
RB3DX
=======
RB3/RB3DX/RB3E save files can be parsed if you transfer them to your PC and set RB3_SAVE_PATH below
360 band3 con saves or extracted SAVE.DAT, RPCS3/decrypted ps3 SAVE.DAT
The files are rated against the CH/YARG library & a reference library

if you play mostly official/RB3DX songs, the reference library included will allow rating without con parsing required
customs will be skipped unless they are also in your main cache


================
REPORT OPTIONS
================
There are 3 options for the report (set using RATING below):
    D Level only:  Report shows your D Level and CalcTier
    dd only:       Report shows a version of osu's pp but based on fretwork's D and some of the D Level model assumptions
    Both:          Report shows both D Level & dd ratings and tabs)
"""

# ---------
# LIBRARY
# ---------

# which games to scan: "both" (Clone Hero + YARG), "ch", or "yarg"
LIBRARY_GAMES = "both"

# True = lock the song cache / False = allow updates
CACHE_LOCK = False

# Optional: fretwork analyze spreadsheets added to the library (one path or a list of paths, r"...")
FRETWORK_SHEETS = None

# -----------
# Clone Hero
# -----------
# set only when Clone Hero is portable or you have a weird docs location
# None = a standard install, otherwise requires r"..." file path:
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


# -------------
# Rock Band 3
# -------------
# Your Rock Band 3 save, in quotes (r"..." keeps the backslashes):
# Each run reads the save only when it has changed, and keeps its results in snapshots/rb3/ as your history
RB3_SAVE_PATH = None

# The chart versions the reference table rates songs by: "rb3dx" (Rock Band 3 Deluxe) or "vanilla" (Rock Band 3 as shipped)
RB3_VARIANT = "rb3dx"

# Optional: Rock Band songs kept on your PC outside your Clone Hero / YARG folders
# a folder or a list of folders in quotes to build a separate cache
RB3_SONG_PATHS = None

# True = reuse the RB3 song cache without checking RB3_SONG_PATHS
RB3_CACHE_LOCK = False


# -------
# REPORT
# -------

# What the report rates you by (see D_LEVEL.md):
#   "both"     D Level and dd (similar to osu's pp)
#   "d_level"  D Level only
#   "dd"       dd only
RATING = "both"


# ========================================================================
# ADVANCED - probably leave these alone unless you know what you're doing
# ========================================================================

# The guitar plays needed for "all" to pick up a profile ("New Profile" is ignored)
YARG_MIN_PLAYS = 20

# YARG backups kept in snapshots/yarg_<build>/
# None or 0 keeps every backup
YARG_KEEP = 5

# Working Level = the EMHX level with the most new or improved results in the latest session
# "auto" or name one: "easy", "medium", "hard", or "expert"
WORKING_LEVEL = "auto"

# Which levels get a Detail tab
# auto is your working level + next higher
DETAIL_LEVELS = "auto"