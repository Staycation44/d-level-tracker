# Changes from fretwork v1.3

What changed in the bundled copy of fretwork (`d_level/library/fretwork/`).

Based on [fretwork](https://github.com/Staycation44/fretwork/) v1.3, D values & formula are stable, but caching has been modified to focus on Lead 5 Fret Guitar & to add scoring details.

## Dropped from the cache

| Dropped | Reason |
| --- | --- |
| Vocals: (`vocal_parser.py`, `vocal_density.py`, `vocal_formula.py`, `PART VOCALS`). Drums: parsing and the drum and band formulas (`drum_density.py`, `drum_formula.py`, `band_formula.py`).  | out of scope |
| Co-op, rhythm, bass and keys (their tracks, sections, `diff_*` tags) | D Level Tracker reads lead 5 fret guitar only|
| Every `song.ini` write and restore path (`ini_updater.py`, the backup CSV) | out of scope |
| The render pipeline & retrieval codes (`render.py`, `plot.py`, `curves.py`) and the metrics spreadsheet (`analyze.py`, `xlsx_format.py`, `anchors.py`) | out of scope |

## Added to the cache

| Added | Detail |
| --- | --- |
| Score data | `ticks`, `sustain` & associated ini settings, `sustain_lanes`, `star_power`, `solos`, and .mid `BREs` (for YARG accuracy) |
| `settings` (per song and per copy) | the `song.ini` scoring settings (`sustain_cutoff_threshold`, `multiplier_note`, `hopo_frequency`), compared across copies of a chart |
| Rock Band `songs_updates` / `songs_upgrades` (`rb_mods.py`) | update and upgrade MIDIs laid over the songs they name before they're read |
| `SongId` (Rock Band songs) | the numeric `song_id` Rock Band 3 keys its scores on |