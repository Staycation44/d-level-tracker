"""
REFERENCE: Rock Band ratings by song id, every instrument fretwork rates, shipped with the tracker

built from the reference table (a collection of the typical RB3DX library songs >9000, so covers more than most consoles can handle)
"""

import pathlib

import pandas as pd

from d_level.config import RB3_VARIANTS as VARIANTS
from d_level.library import sources

REFERENCE = pathlib.Path(__file__).with_name("reference.csv.gz")

RB3DX, VANILLA = VARIANTS
GUITAR = "guitar"
COLUMNS = ["song_id", "title", "artist", "origin", "variant", "instrument", "level", "note_count", "note_count_2x",
           "D", "D_2x", "calc_tier", "duration_s"]

# the table's columns -> the library table's
LIBRARY_NAMES = {"song_id": "rb_song_id", "calc_tier": "song_tier"}
SOURCE = "reference"

# instrument rows
def library_rows(variant=RB3DX, instrument=GUITAR, path=REFERENCE):
    if variant not in VARIANTS:
        raise ValueError(f"variant must be one of {', '.join(VARIANTS)}, not {variant!r}")
    path = pathlib.Path(path)
    if not path.exists():
        return pd.DataFrame(columns=["song_path", "release", *(LIBRARY_NAMES.get(c, c) for c in COLUMNS)])
    df = pd.read_csv(path, dtype={"song_id": "int64"})
    df = df[df["instrument"] == instrument]
    if variant == RB3DX:
        dx_ids = set(df.loc[df["variant"] == RB3DX, "song_id"])
        df = df[(df["variant"] == RB3DX) | ~df["song_id"].isin(dx_ids)]
    else:
        df = df[df["variant"] == VANILLA]
    df["release"] = df["origin"].map(sources.release_name)
    df = df.rename(columns=LIBRARY_NAMES).reset_index(drop=True)
    df.insert(0, "song_path", SOURCE + ":" + df["rb_song_id"].astype(str))
    return df