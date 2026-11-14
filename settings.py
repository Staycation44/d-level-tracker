"""
SETTINGS: Set your main CH library / a YARG specific library + some other options

UPDATING THE REPORT
Clone Hero and YARG are separate updates, each with its own report:
    update_clonehero.bat   OR   python -m d_level clonehero    =>    reports/clonehero_report.xlsx
    update_yarg.bat        OR   python -m d_level yarg         =>    reports/yarg_<profile>_report.xlsx

Only LIBRARY_PATH is required

The Clone Hero and YARG sections only matter for that game's specific updates 
Defaults find each game's scores on a typical install

Everything below REQUIRED has defaults that should work for most players
"""

# ---------
# REQUIRED
# ---------

# Your primary songs folder - set this before updating
# standard CH library r"C:\Users\<user>\Documents\Clone Hero\Songs"
LIBRARY_PATH = r"M:\Rhythm Game Songs"


# -----------
# Clone Hero
# -----------

# Clone Hero's score file. None searches the default install locations:
#   Windows  %USERPROFILE%\AppData\LocalLow\srylain Inc_\Clone Hero\scoredata.bin
#   macOS    ~/Library/Application Support/com.srylain.CloneHero/scoredata.bin
#   Linux    ~/.config/unity3d/srylain Inc_/Clone Hero/scoredata.bin
SCOREDATA_PATH = None


# -----
# YARG
# -----

# Which YARG build's scores to read - "auto" ( build with recent plays), "nightly", or "release"
# Standard locations:
#   Windows  %USERPROFILE%\AppData\LocalLow\YARC\YARG\<build>\scores\scores.db
#   macOS    ~/Library/Application Support/YARC/YARG/<build>/scores/scores.db
#   Linux    ~/.config/unity3d/YARC/YARG/<build>/scores/scores.db
YARG_BUILD = "auto"

# YARG's score database location, if non-standard
YARG_SCORES_PATH = None

# The song folder YARG reads, if it isn't LIBRARY_PATH 
# None = one shared folder, setting this creates a separate yarg cache and working/yarg_library.csv
YARG_LIBRARY_PATH = None

# The YARG profile(s) to report:
#   None = the profile with the most guitar plays 
#   "Player1" = a specific profile in quotes 
#   ["Player1", "LeftyFlip"] = a list of profiles
#   "all" = every profile with at least YARG_MIN_PLAYS guitar plays. 
# 
# Each profile gets a separate report (reports/yarg_<profile>_report.xlsx)
YARG_PROFILE = "all"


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
