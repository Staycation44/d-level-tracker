# D Level Tracker

Tracks 5-Fret Lead Guitar progress in **Clone Hero** and **YARG** at every level from Easy to Expert using [fretwork](https://github.com/Staycation44/fretwork)'s D to develop a player's **D Level** which estimates typical performance against score history for a given song library. 

The Tracker reads your song library using a modified version of fretwork, your game's score files using custom parsers, and writes an Excel spreadsheet per game to summarize the results.

This tool isn't affiliated with Clone Hero, YARG or their developers. Chart, Midi, SNG files are supported, yargsong & rb3con are excluded from the cache to avoid breaking encryption.

## 1. Setup

1. Install **Python** and the libraries in `requirements.txt` (`pip install -r requirements.txt`)
2. Open `settings.py` and set `LIBRARY_PATH` to your song folder: `LIBRARY_PATH = r"C:\Users\<user>\Documents\Clone Hero\Songs"`

Score files should be located automatically on Windows, Mac, and Linux. Set `SCOREDATA_PATH` (Clone Hero) or `YARG_SCORES_PATH` (YARG) if they are stored somewhere other than the defaults.

This entire pipeline uses fretwork's D scores & CalcTier for song tiering. Fretwork contains the code to overwrite your library diff tags to display CalcTier in-game, which definitely makes using this tracker easier, but it isn't required. Don't worry, it doesn't break leaderboards in CH (they use an MD5 hash of the notes file to confirm charts for validity, not song.ini).

## 2. Running The Tracker

Clone Hero and YARG are separate, each with their own spreadsheets & score data snapshots:

| Game | Command | On Windows run | Report output |
| --- | --- | --- | --- |
| Clone Hero | `python -m d_level clonehero` | `update_ch.bat` | `reports/clonehero_report.xlsx` |
| YARG | `python -m d_level yarg` | `update_yarg.bat` | `reports/yarg_<profile>_report.xlsx` (one file per profile) |

Run it after each session and check the report for your progress. The .bats are the easiest method, but otherwise run the commands in your preferred terminal.

 The first run builds the fretwork song cache of your library, which takes ~1 min per 3,000 songs. After that a run takes few seconds. The cache is rebuilt automatically whenever songs are added, deleted, or changed.

| Args | Use to |
| --- | --- |
| `--rebuild` | Rebuild the song cache manually |
| `--scores FILE` | Report a specific score file: Clone Hero's `scoredata.bin`, or YARG's `scores.db` (no snapshot) |
| `--level LEVEL` | Report a specific EMHX level instead of the automatic level (`easy`, `medium`, `hard` or `expert`) |
| `-v` | Show the full detail of the pipeline |

**Windows Task Scheduler:** you can create a task that runs `python` with the arguments `-m d_level clonehero` or `-m d_level yarg` with *Start in* set to the script folder to run it on a regular cadence.

## 3. The Report

The spreadsheet produced per game that tracks your progress and D Level history

| Tab | What it shows |
| --- | --- |
| Summary | Headline numbers reflecting your library/play history: Songs, FCs, plays/playtime, and D Level, as well as some tables tracking how much of the library is played and how well (stars/note%) |
| Charts | Same header as summary, but with graphs describing D level change over time, as well as library performance/completion |
| Session | What changed in the most recent snapshot song by song & through D level, if below Expert will also let you know when you're ready to move up a level |
| Targets (at Expert) | **CH: 5★, 6★, 7★, FC or YARG: 5★, Gold★, FC**: progress by CalcTier and the 50 closest charts remaining, using modeled scoring to sort. |
| Target (below Expert) | **Step up to [next level]**, 15 charts just beyond your D level to push your skill and prepare you to move from Easy to Medium to Hard and on to Expert |
| Playlists |  **Next up**: 25 unplayed charts around your D level. **Below expected**: 25 played charts furthest below Expected %, replay targets to improve D level |
| EMHX Detail | One tab per active level containing the complete library in song rows sorted by D |

**A few terms:**

- **D**: fretwork's difficulty score for a chart, detailed explaination of how it works in [Methodology.md](https://github.com/Staycation44/fretwork/blob/main/Methodology.md)
- **CalcTier**: the uncapped, log scale tier of D, (~one tier per 20% more D). 0-6 is roughly comparable to official charts. Below Expert, charts use the song's Expert CalcTier.
- **D level**: your typical level: the D score of charts you score 98% or better on about half the time. Detailed explainer in [D_LEVEL.md](D_LEVEL.md)
- **Expected**: the accuracy result your D level says you might/should get on a chart (applied to both played and unplayed songs).

## 4. Settings

Only `LIBRARY_PATH` is required. Everything else has a default.

| Setting | What it does |
| --- | --- |
| `LIBRARY_PATH` | Your song folder |
| `SCOREDATA_PATH` | Clone Hero's `scoredata.bin`, if it isn't in the default place |
| `YARG_BUILD` | Which YARG build's scores to read: `"auto"` (whichever you played most recently), `"nightly"` or `"release"`. Nightly and release scores are never mixed |
| `YARG_SCORES_PATH` | YARG's `scores.db`, if it isn't in the default place |
| `YARG_PROFILE` | The YARG profile(s) to report: `None` (the profile with the most guitar plays), a name, a list of names such as `["Dylan", "Lefty"]`, or `"all"` (every profile with `YARG_MIN_PLAYS` guitar plays). Each profile gets its own spreadsheet, so one update writes one file per profile |
| `YARG_MIN_PLAYS` | The guitar plays a profile needs to be included by `"all"` (default 20), which keeps out YARG's blank "New Profile" and one-off test profiles |
| `YARG_LIBRARY_PATH` | The song folder YARG reads, if it isn't `LIBRARY_PATH` (it then gets its own cache and tables) |
| `WORKING_LEVEL` | `"auto"` (the level you've been playing; see below), or a level to pin |
| `DETAIL_LEVELS` | Which levels get a Detail tab: `"auto"`, or a list such as `["expert"]` |

Settings that older versions had (`HEADER`, `GAME`, `TRACKED`, `WORKERS`, `YOUR_D_*` and the old target and Practice settings) are ignored if your `settings.py` still has them.

## 5. Folders

These are created during the first run and maintain files used to make future runs. Everything except snapshots can be recreated during a run.

| Folder | Kind | What's in it |
| --- | --- | --- |
| `snapshots/` | input, critical | A compressed copy of your score files from each session: `clonehero/`, and  `yarg_nightly/` and/or `yarg_release/`. **Back this folder up**: YARG can maintain history due to the structure of its scores, but if you delete the CH data you will lose your history. |
| `working/` | working | The data behind the spreadsheet: `library.csv`, `unanalyzed.csv`, `flags.csv`, and `state.json` |
| `caches/` | working | The song cache and any parsing errors |
| `reports/` | output | The spreadsheets, open them up and review your progress |

## 6. Third-party credits

| Work | License | Notes |
| --- | --- | --- |
| The [Clone Hero wiki](https://wiki.clonehero.net): the manual's [How to Play](https://wiki.clonehero.net/books/clone-hero-manual/page/how-to-play) and the [Dictionary](https://wiki.clonehero.net/books/general-info/page/dictionary) | Not stated | The star rating multipliers and solo bonus rules behind `d_level/clonehero/scoring_ch.py` |
| coolcarp's [clonehero-score-exporter](https://github.com/coolcarp/clonehero-score-exporter) | GPL-3.0 | Describes an older shape of Clone Hero's `scoredata.bin`. No direct code is include, this project's score parser was written for the current file format and use case. |
| [TheNathannator/GuitarGame_ChartFormats](https://github.com/TheNathannator/GuitarGame_ChartFormats) | CC0 1.0 | The `.chart`, `.mid` and `song.ini` format reference behind fretwork's parsers |
| [mdsitton/SngFileFormat](https://github.com/mdsitton/SngFileFormat) | MIT | The `.sng` container spec behind `sng_parser.py` |
| [YARC-Official/YARG](https://github.com/YARC-Official/YARG) & [YARG.Core](https://github.com/YARC-Official/YARG.Core) | LGPL-3.0 | The layout of YARG's `scores.db`, how it identifies songs, its scoring & star rules, and how it handles BREs. No code from either is included: everything here adapted from reading the source / documentation |

## 7. Python libraries

Installed with pip from `requirements.txt`

| Library | Used for |
| --- | --- |
| numpy | Note arrays and density calculations |
| pandas | Analysis and report data |
| openpyxl| Writing the spreadsheets |
| mido | Reading `.mid` files |
| tqdm |  Progress bars |

## 8. License

GPL 3.0 or later, see LICENSE file/github details