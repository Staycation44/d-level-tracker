"""
SETTINGS:

==================
Clone Hero & YARG
==================
CH or YARG report
    update_ch.bat     OR   python -m d_level ch       =>    reports/ch_report.xlsx
    update_yarg.bat   OR   python -m d_level yarg     =>    reports/yarg_<profile>_report.xlsx

Nothing is required for CH & YARG (unless you have a portable or non-standard install):
the library pulls song folders you've added in Clone Hero and YARG read from game settings,
each game's scores are found where a standard install keeps them

Both updates share one song cache - each report covers the songs in that game's song folders

=======
RB3DX
=======
RB3DX Report:
    update_rb3.bat    OR   python -m d_level rb3      =>    reports/rb3_report.xlsx

RB3/RB3DX/RB3E save files can be parsed if you transfer them to your PC and set RB3_SAVE_PATH below
360 band3 con saves (or extracted SAVE.DAT) and RPCS3/decrypted ps3 SAVE.DAT files are supported
The files are rated against your CH/YARG library & an included reference libray of D scores

if you play mostly official/RB3DX songs, the referenc will allow rating without parsing any cons
customs will be skipped unless they are also in your main cache (or added via sheets)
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
#   "all" = every profile with at least 20 guitar plays
# Each profile gets a separate report (reports/yarg_<profile>_report.xlsx)
YARG_PROFILE = None

# Which YARG build's scores to report
#   "auto" (build with recent plays), "nightly", or "release"
YARG_BUILD = "auto"

# YARG's data folder, if YARG keeps it somewhere non-standard
# YARG's "Open Persistent Data Path" button in settings can help you find it
# None = the standard places (standard launcher install)
YARG_DATA_PATH = None


# -------------
# ROCK BAND 3
# -------------
# Your Rock Band 3 save location (r"..." format):
# Each run reads the save only when it has changed, and keeps its results in snapshots/rb3/ as your history
RB3_SAVE_PATH = None

# The chart versions the reference table rates songs by: "rb3dx" (Rock Band 3 Deluxe) or "vanilla" (Rock Band 3 as shipped)
RB3_VARIANT = "rb3dx"

# Optional: Rock Band songs kept on your PC outside your Clone Hero / YARG folders
# set a folder or a list of folders to build a separate cache
RB3_SONG_PATHS = None

# True = reuse a previously built RB3 song cache without checking RB3_SONG_PATHS
RB3_CACHE_LOCK = False


# -------
# REPORT
# -------
# What the report rates you by (see D_LEVEL.md):
#   "both"     D Level and dd (similar to osu's pp)
#   "d_level"  D Level only
#   "dd"       dd only
RATING = "both"

# What the report uses to differentiate between versions of charts:
# "charter" OR "source"
CHART_DISPLAY = "charter"

# True  = results above 100% speed count as a harder chart (scaled D)
# False = results above 100% speed are excluded (may exclude some songs from CH entirely)
# RB3 saves don't include speed per play, so this settings does nothing for those reports
SPEEDUPS = True


# =========
# ADVANCED
# =========

# Working Level = the EMHX level with the most new or improved results in the latest session
# "auto" or name one: "easy", "medium", "hard", or "expert"
# A named level applies to every game and YARG profile (--level works the same way)
WORKING_LEVEL = "auto"

# Which levels get a Detail tab
# auto is your working level + next higher
DETAIL_LEVELS = "auto"