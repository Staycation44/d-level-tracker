# D Level Tracker

A report builder that tracks 5-Fret Guitar skill progress over time in **Clone Hero**, **YARG** & **Rock Band 3** using [fretwork](https://github.com/Staycation44/fretwork)'s D difficulty ratings to calculate a player's **D Level** (typical chart difficulty level) & **dd** (a pp clone based on D scores), estimating performance against score history for your song library.

[Explainer Video](https://www.youtube.com/watch?v=jjli-x-4Pcw)

![Report Example](_graphs/reportexample.png)

The tracker reads your song library using a modified version of [fretwork](https://github.com/Staycation44/fretwork), your game's score files using custom parsers, fits scores against difficulty using a simple model, and writes a spreadsheet with the results.

**D Level** = The D rating of charts you score 98% or better on about half the time. Detailed explainer in [D_LEVEL.md](D_LEVEL.md)

**dd** = An osu!-style running total of your best plays on hard charts. Explainer in [DD.md](DD.md)

Chart, Midi, .sng, rb3con, extracted CON & PKG files are supported, yargsongs are excluded from the cache.

## 1. Setup

1. Install **Python** and required libraries using `pip install -r requirements.txt` or `install_libraries.bat`:

    numpy, pandas, openpyxl, mido, tqdm
2. The tracker reads the song folders & score files from CH & YARG's default paths, so for standard installs no changes are needed to `settings.py`

If you have a portable or non-standard install, `settings.py` requires a couple things:
- `CH_PORTABLE_PATH`: the portable install location or the Clone Hero folder holding `settings.ini` if your Documents folder has moved
- `YARG_DATA_PATH`: YARG's data folder (holding `settings.json` and `scores`) - YARG's "Open Persistent Data Path" button opens it

Rock Band 3 always needs `RB3_SAVE_PATH` set to your save file's path on your PC, `RB3_SONG_PATHS` is optional (only necessary if you store your RB3DX songs on your PC), otherwise your library is rated against a reference library.

This tool uses fretwork's D & CalcTier for song tiering. Fretwork contains the code to overwrite your library diff tags to display CalcTier in CH & YARG, which definitely makes using the tracker easier, but isn't required. Don't worry, it doesn't break leaderboards in CH (they use an MD5 hash of the notes file to confirm charts for validity, not song.ini data).

## 2. Running The Tracker

| Game | Command |
| --- | --- |
| Clone Hero | `python -m d_level ch` *or* `update_ch.bat` |
| YARG | `python -m d_level yarg` *or* `update_yarg.bat` |
| Rock Band 3 | `python -m d_level rb3` *or* `update_rb3.bat` with `RB3_SAVE_PATH` set in `settings.py` |

Run an update after each session and check the report for your progress. The .bats are the easiest method, but you can also run the commands in your preferred terminal.

The first run builds the fretwork song cache of your library, which takes ~30 secs per 3,000 songs. After that an updated report should take a few seconds. The cache is rebuilt automatically whenever songs are added, deleted, or changed, unless locked in the settings.

A few new folders & files are created during the initial run. Keep your snapshots safe, YARG can maintain history due to the structure of its scores, but if you delete the CH/RB snaps you will lose your history.

| Folder | What's in it |
| --- | --- |
| `snapshots/` | A compressed copy of your score files from each run/game, RB3 saves only required data as a json |
| `working/` | The data used to build the spreadsheet |
| `caches/` | The library cache & any parsing errors |
| `reports/` | The reports, open them up and review your progress |

### Rock Band 3 (DX/E) Support

The tracker can read Rock Band 3 save data directly. Set `RB3_SAVE_PATH` in `settings.py` to it:

| Platform | Save |
| --- | --- |
| RPCS3 | `dev_hdd0\home\00000001\savedata\BLUS30463-AUTOSAVE\SAVE.DAT` in an RPCS3 folder |
| PS3 | `SAVE.DAT` copied off the console and decrypted first (with Apollo Save Tool or similar) |
| Xbox 360 | The save package copied off the console (`band3`), or the `save.dat` inside it |

RB3, RB3DX, and RB3E saves should all function the same way.

**Where the D Scores come from for console songs:** most charts are encrypted (or stored only on the console), so the tracker includes a reference table of D scores matched to song id for ~9,000 commonly available officials and customs pre-parsed through fretwork.

**Rock Band 3 song folders (optional):** if you keep RB songs on your PC, set `RB3_SONG_PATHS`. They get their own song cache. Customs with a text song id are matched the way RB3Enhanced saves them. `RB3_VARIANT` picks which charts the table rates: `"rb3dx"` (Rock Band 3 Deluxe updates, the default) or `"vanilla"` (Rock Band 3 charts with no updates).

## 3. The Report

The spreadsheet produced per game/profile that tracks your progress and D Level history

`RATING` in `settings.py` picks what the report rates you by: `"d_level"`, `"dd"`, or `"both"` (default)

| Tab | What it shows |
| --- | --- |
| Charts | Summary header, with a graph describing D Level and dd over time, plus library coverage by CalcTier/EMHX |
| Session | What changed in the most recent snapshot, plays that moved D Level and/or dd, and target progress|
| Targets | **CH: 5★, 6★, 7★, FC or YARG / RB3: 5★, Gold★, FC**: Progress by CalcTier and the 50 closest songs remaining, using estimated scoring to sort |
| Climb | The 50 songs nearest your D Level (0.8-1.1x), easiest first, with your best result if you've played it previously. Easy, Medium, and Hard fade out of the list as your D Level increases. |
| Playlists | **Below expected:** 50 played charts furthest below Expected %, replay targets to improve D Level, **dd gains:** Played charts where a good run (the top end of Expected) would add dd, **dd stretch:** Top 50 unplayed songs that would add the most dd. |
| Top plays | Your top 100 plays bt dd|
| EMHX Detail | One tab per active level containing the complete library, song rows sorted by D, with each play's current **D impact** and **dd** |

## 4. Settings

Nothing is required on standard CH/YARG installs, just run the updates. If you want to change anything, these are the options available:

| Setting | What it does |
| --- | --- |
| `LIBRARY_GAMES` | set game libraries: `"both"` (default), `"ch"` or `"yarg"` (pulls from both release & nightly) |
| `CH_PORTABLE_PATH` | Clone Hero portable install's folder, or the folder holding CH's `settings.ini` if Documents has moved |
| `YARG_DATA_PATH` | YARG's data folder, if it isn't in the default place (used for both song folders and scores) |
| `YARG_PROFILE` | The YARG profile(s) to report: `None` for main profile, a single `"Profile"`, a list `["Player1", "Lefty"]`, or `"all"` (every profile w/ enough guitar plays) |
| `RB3_SAVE_PATH` | Your Rock Band 3 save (required for the RB3 report) |
| `RB3_SONG_PATHS` | Optional: Rock Band 3 library file path(s) outside your Clone Hero / YARG folders, with their own song cache |
| `RATING` | What the report rates you by: `"both"` (default), `"d_level"`, or `"dd"` |
| `MIN_DD_GAIN` | The least dd a chart must add to be listed in dd gains and dd stretch: `1.0` (default), lower for longer lists, `0` for anything that adds dd |
| `CHART_DISPLAY` | What the lists, Top plays and Session show beside each chart: `"charter"` (default) or `"source"` (the game or setlist it's from, or Custom). Detail tabs always show both |
| `SPEEDUPS` | `True` (default) counts results above 100% speed, `False` leaves them out. YARG falls back to your best 100% speed play, a sped up Clone Hero result shows as unplayed. No effect on Rock Band 3, its saves don't store song speed |

Advanced:

| Setting | What it does |
| --- | --- |
| `CACHE_LOCK` | `True` reuses the song cache without checking the song folders (for folders that aren't always connected) |
| `RB3_CACHE_LOCK` | `True` reuses the RB3 song cache without checking `RB3_SONG_PATHS` |
| `YARG_BUILD` | Which YARG build's scores to read: `"auto"` (whichever you played most recently), `"nightly"`, or `"release"`. |
| `RB3_VARIANT` | The reference table subset to use: `"rb3dx"` (default) or `"vanilla"` |
| `FRETWORK_SHEETS` | Optional: fretwork analyze spreadsheet(s) added to the library |
| `WORKING_LEVEL` | The level the Charts header and Detail tabs cover: `"auto"` or `"easy"`, `"medium"`, `"hard"`, `"expert"`|
| `DETAIL_LEVELS` | Which levels get a Detail tab: `"auto"` (the working level and the next one up), a level, or a list of levels |


## 5. Third-party credits

| Work | License | Notes |
| --- | --- | --- |
| The [Clone Hero wiki](https://wiki.clonehero.net): the manual's [How to Play](https://wiki.clonehero.net/books/clone-hero-manual/page/how-to-play) and the [Dictionary](https://wiki.clonehero.net/books/general-info/page/dictionary) | Unk | The star rating multipliers and solo bonus rules behind `scoring_ch.py` |
| coolcarp's [clonehero-score-exporter](https://github.com/coolcarp/clonehero-score-exporter) | GPL-3.0 | Describes an older shape of Clone Hero's `scoredata.bin`. No code was directly reused, this project's score parser was written for the current file format and use case. |
| [TheNathannator/GuitarGame_ChartFormats](https://github.com/TheNathannator/GuitarGame_ChartFormats) | CC0 1.0 | The `.chart`, `.mid` and `song.ini` format reference behind fretwork's parsers |
| [mdsitton/SngFileFormat](https://github.com/mdsitton/SngFileFormat) | MIT | The `.sng` container spec behind `sng_parser.py` |
| [YARC-Official/YARG](https://github.com/YARC-Official/YARG) & [YARG.Core](https://github.com/YARC-Official/YARG.Core) | LGPL-3.0 | The layout of YARG's `scores.db`, how it identifies songs, its scoring & star rules, and how it handles BREs. Also compared for songs.dta guitar diff thresholds. No code from either is included: everything here adapted from reading the source / documentation |
| [arkem/py360](https://github.com/arkem/py360) | BSD 2-Clause | The STFS block-address math in `rb3con_parser.py` is adapted from py360's `stfs.py`; its copyright notice and license are reproduced in that file |
| The [Free60 project](https://free60.org/System-Software/Formats/STFS/)'s STFS documentation | Unk | The CON (STFS) package layout behind `rb3con_parser.py`, as credited by py360 |
| [mtolly/onyx](https://github.com/mtolly/onyx) & [StackOverflow0x/RB3-Difficulty-Slider](https://github.com/StackOverflow0x/RB3-Difficulty-Slider) | GPL-3.0 / Unk | Rock Band's difficulty rank-to-tier values in `rb3con_parser.py` |
| [DarkRTA/rb3](https://github.com/DarkRTA/rb3), the Rock Band 3 decompilation | Unk | The save file structure `scores_rb3.py`, and the scoring and star cutoff rules behind `scoring_rb3.py`. No code from it is included: adapted from reading the source |
| [RBEnhanced/RB3Enhanced](https://github.com/RBEnhanced/RB3Enhanced) | GPL-2.0+ | The song id info for customs with a text song id used. Adapted from reading the source |
| [Rock Band 3 Deluxe](https://github.com/hmxmilohax/rock-band-3-deluxe) by MiloHax | Unk | RB3DX's song updates give the reference table's `rb3dx` ratings and some songs' missing ids. Its source list adds names to the tracker's (`sources/rb3dx.txt`) |
| [YARC-Official/OpenSource](https://github.com/YARC-Official/OpenSource) | Public domain (Unlicense) | Source ids and names (`sources/opensource.txt`), no icons |
| The [osu! wiki](https://osu.ppy.sh/wiki/en/Performance_points) | CC BY-NC 4.0 | The 0.95ⁿ⁻¹ top-play weighting `pp.py` |
| [ppy/osu](https://github.com/ppy/osu) | MIT | guidance on the rating constants / pp math |

**The RB3 reference table**  holds only numbers worked out from charts: song ids, titles and artists, note counts, durations and fretwork's D and CalcTier - no charts or audio data

**Special thanks to:**

Supersonicboss1 (Leo) - helping with exPKG support

Wyrdough - reminding me I could just read the games' settings files for Library folders, enabling auto-detection

Okaii - for finding the limits of the model with nearly a full library of FCs

Synkoda - for pushing for the pp analog and testing the RB3DX support on console

GibusWearingBrony - For extensively testing the Step Up logic and sharing the idea for the Climb tab

## 6. License

GPL 3.0 or later, see LICENSE file/github details