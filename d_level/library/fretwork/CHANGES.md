# Changes from fretwork v1.2.3

What changed in the bundled copy of fretwork (`d_level/library/fretwork/`).

Based on [fretwork](https://github.com/Staycation44/fretwork/) v1.2.3 (SysEx open fix), D values & formula are stable, but caching has been modified to focus on Lead 5 Fret Guitar & to add scoring details.

## Dropped from the cache

| Dropped | Reason |
| --- | --- |
| Vocals: (`vocal_parser.py`, `vocal_density.py`, `vocal_formula.py`, `PART VOCALS`). Drums: parsing and the drum and band formulas (`drum_density.py`, `drum_formula.py`, `band_formula.py`).  | out of scope |
| Co-op, rhythm, bass and keys (their tracks, sections, `diff_*` tags) | D Level Tracker reads lead 5 fret guitar only|
| RB3 CON and `songs.dta` packs (`rb3con_parser.py`, `dta_parser.py`, `dta.py`) | out of scope / not picked up by CH |
| Every `song.ini` write and restore path (`ini_updater.py`, the backup CSV) | out of scope |
| The render pipeline & retrieval codes (`render.py`, `plot.py`, `curves.py`) and the metrics spreadsheet (`analyze.py`, `xlsx_format.py`, `anchors.py`) | out of scope |

## Added to the cache

| Added | Detail |
| --- | --- |
| `checksums` | MD5 for CH & SHA-1 for YARG (note hashes to key scores per game) |
| Score data | `ticks`, `sustain` & associated ini settings, `sustain_lanes`, `star_power`, `solos`, and .mid `BREs` (for YARG accuracy) |
