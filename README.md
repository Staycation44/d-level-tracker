# D Level Tracker

![Report Example](https://github.com/Staycation44/d-level-tracker/blob/main/_graphs/reportexample.png)

A report builder that tracks 5-Fret Lead Guitar progress in **Clone Hero** and **YARG** using [fretwork](https://github.com/Staycation44/fretwork)'s D difficulty ratings to calculate a player's **D Level**, estimating typical performance against score history for a given song library.

The Tracker reads your song library using a modified version of fretwork, your game's score files using custom parsers, fits scores against difficulty using a simple model, and writes an Excel spreadsheet per game to summarize the results.

This tool isn't affiliated with Clone Hero, YARG or their developers. Chart, Midi, SNG files are supported, yargsong & rb3con are excluded from the cache to avoid breaking encryption.

## 1. Setup

1. Install **Python** and requirements using `pip install -r requirements.txt` or `install_libraries.bat`: numpy, pandas, openpyxl, mido, tqdm (same requirements as fretwork)
2. Open `settings.py` and set `LIBRARY_PATH` to your song folder: ex. `LIBRARY_PATH = r"C:\Users\<user>\Documents\Clone Hero\Songs"` (make sure to keep the r and the quotes on Windows!)

Score files should be located automatically on Windows, Mac, and Linux. Set `SCOREDATA_PATH` (Clone Hero) or `YARG_SCORES_PATH` (YARG) if they are stored somewhere other than the defaults.

This uses fretwork's D scores & CalcTier for song tiering. Fretwork contains the code to overwrite your library diff tags to display CalcTier in-game, which definitely makes using this tracker easier, but isn't required. Don't worry, it doesn't break leaderboards in CH (they use an MD5 hash of the notes file to confirm charts for validity, not song.ini).

## 2. Running The Tracker

Clone Hero and YARG are separate, each with their own spreadsheets & score data snapshots:

| Game | Command |
| --- | --- |
| Clone Hero | `python -m d_level clonehero` *or* `update_ch.bat` |
| YARG | `python -m d_level yarg` *or* `update_yarg.bat` |

Run it after each session and check the report for your progress. The .bats are the easiest method, but you can also run the commands in your preferred terminal.

 The first run builds the fretwork song cache of your library, which takes ~1 min per 3,000 songs. After that an updated report takes few seconds. The cache is rebuilt automatically whenever songs are added, deleted, or changed.

 After the run there will be a few new files in the install folder:

| Folder | What's in it |
| --- | --- |
| `snapshots/` | A compressed copy of your score files from each session: `clonehero/`, and  `yarg_nightly/` and/or `yarg_release/`. **Back this folder up**: YARG can maintain history due to the structure of its scores, but if you delete the CH data you will lose your history. |
| `working/` | The data used to build the spreadsheet: `library.csv`, `unanalyzed.csv`, `flags.csv`, and `state.json` |
| `caches/` | The song cache and any parsing errors |
| `reports/` | The spreadsheets, open them up and review your progress |

**Windows Task Scheduler:** you can create a task that runs `python` with the arguments `-m d_level clonehero` or `-m d_level yarg` with *Start in* set to the script folder to run it on a regular cadence.

## 3. The Report

The spreadsheet produced per game that tracks your progress and D Level history

| Tab | What it shows |
| --- | --- |
| Summary | Headline numbers reflecting your library/play history: Songs, FCs, plays/playtime, and D Level, as well as some tables tracking how much of the library is played and how well (stars/note%) |
| Charts | Same header as summary, but with graphs describing D level change over time, as well as library performance/completion |
| Session | What changed in the most recent snapshot song by song & through D level, if below Expert will also let you know when you're ready to move up a level |
| Targets (at Expert) | **CH: 5★, 6★, 7★, FC or YARG: 5★, Gold★, FC**: progress by CalcTier and the 50 closest charts remaining, using estimated scoring to sort. |
| Target (below Expert) | **Step up to [next level]**, 15 charts just beyond your D level to push your skill and prepare you to move from Easy to Medium to Hard and finally up to Expert |
| Playlists |  **Next up**: 25 unplayed charts around your D level. **Below expected**: 25 played charts furthest below Expected %, replay targets to improve D level |
| EMHX Detail | One tab per active level containing the complete library in song rows sorted by D |

**Terms:**

- **D**: fretwork's difficulty score for a chart, detailed explaination of how it works in fretwork's [Methodology.md](https://github.com/Staycation44/fretwork/blob/main/Methodology.md)
- **CalcTier**: the uncapped, log scale tier of D, 0-6 is roughly comparable to official charts with the absolute hardest officials hitting tier 9
- **D level**: The D score of charts you score 98% or better on about half the time. Detailed explainer in [D_LEVEL.md](D_LEVEL.md)
- **Expected**: the accuracy result your D level says you might/should get on a chart based on your score history (applied to both played and unplayed songs)

## 4. Settings

Only `LIBRARY_PATH` is required:

| Setting | What it does |
| --- | --- |
| `LIBRARY_PATH` | Your song folder |
| `SCOREDATA_PATH` | Clone Hero's `scoredata.bin`, if it isn't in the default place |
| `YARG_BUILD` | Which YARG build's scores to read: `"auto"` (whichever you played most recently), `"nightly"`, or `"release"`. |
| `YARG_SCORES_PATH` | YARG's `scores.db`, if it isn't in the default place |
| `YARG_PROFILE` | The YARG profile(s) to report: `None` for main profile, a single `"Profile"`, a list `["Player1", "Lefty"]`, or `"all"` (every profile enough guitar plays) |
| `YARG_MIN_PLAYS` | The guitar play acount to include a profile in `"all"` (default 20) |
| `YARG_LIBRARY_PATH` | The song folder YARG reads, if it isn't the shared `LIBRARY_PATH` |
| `WORKING_LEVEL` | `"auto"` (the level you've been playing), or a specific level |
| `DETAIL_LEVELS` | Which EMHX levels get a Detail tab: `"auto"`, a specific level, or a list |


## 5. Folders

These are created during the first run and maintain files used to update future reports. Keep your snapshots safe, YARG can maintain history due to the structure of its scores, but if you delete the CH snaps you will lose your history.

| Folder | Kind | What's in it |
| --- | --- | --- |
| `snapshots/` | input, critical | A compressed copy of your score files from each run in `clonehero/`,  `yarg_nightly/`, and/or `yarg_release/`  |
| `working/` | working | The data used to build the spreadsheet: `library.csv`, `unanalyzed.csv`, `flags.csv`, & `state.json` |
| `caches/` | working | The library caches & any parsing errors |
| `reports/` | output | The reports, open them up and review your progress |

## 6. Third-party credits

| Work | License | Notes |
| --- | --- | --- |
| The [Clone Hero wiki](https://wiki.clonehero.net): the manual's [How to Play](https://wiki.clonehero.net/books/clone-hero-manual/page/how-to-play) and the [Dictionary](https://wiki.clonehero.net/books/general-info/page/dictionary) | Not stated | The star rating multipliers and solo bonus rules behind `d_level/clonehero/scoring_ch.py` |
| coolcarp's [clonehero-score-exporter](https://github.com/coolcarp/clonehero-score-exporter) | GPL-3.0 | Describes an older shape of Clone Hero's `scoredata.bin`. No direct code is include, this project's score parser was written for the current file format and use case. |
| [TheNathannator/GuitarGame_ChartFormats](https://github.com/TheNathannator/GuitarGame_ChartFormats) | CC0 1.0 | The `.chart`, `.mid` and `song.ini` format reference behind fretwork's parsers |
| [mdsitton/SngFileFormat](https://github.com/mdsitton/SngFileFormat) | MIT | The `.sng` container spec behind `sng_parser.py` |
| [YARC-Official/YARG](https://github.com/YARC-Official/YARG) & [YARG.Core](https://github.com/YARC-Official/YARG.Core) | LGPL-3.0 | The layout of YARG's `scores.db`, how it identifies songs, its scoring & star rules, and how it handles BREs. No code from either is included: everything here adapted from reading the source / documentation |

## 7. License

GPL 3.0 or later, see LICENSE file/github details
