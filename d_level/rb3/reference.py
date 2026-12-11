"""
REFERENCE: Rock Band ratings by song id, every instrument fretwork rates, shipped with the tracker

built from the reference table (a collection of the typical RB3DX library songs >9000, so covers more than most consoles can handle)
"""

import json
import pathlib

import pandas as pd

REFERENCE = pathlib.Path(__file__).with_name("reference.csv.gz")

RB3DX, VANILLA = "rb3dx", "vanilla"
VARIANTS = (RB3DX, VANILLA)
GUITAR = "guitar"
INSTRUMENTS = ("guitar", "coop", "rhythm", "bass", "keys", "drums", "vocals", "harmonies")
COLUMNS = ["song_id", "title", "artist", "origin", "variant", "instrument", "level", "note_count", "note_count_2x",
           "D", "D_2x", "calc_tier", "duration_s"]

# the table's columns -> the library table's
LIBRARY_NAMES = {"song_id": "rb_song_id", "calc_tier": "song_tier"}
SOURCE = "reference"
RB_SOURCES = pathlib.Path(__file__).resolve().parent.parent / "library" / "fretwork" / "sources" / "rb.txt"

# official origins the source list doesn't name
EXTRA_RELEASES = {"fnfestival": "Fortnite Festival"}


# an origin -> the library's Release
def release_names(path=RB_SOURCES):
    names = dict(EXTRA_RELEASES)
    if pathlib.Path(path).exists():
        for line in pathlib.Path(path).read_text(encoding="utf-8").splitlines():
            key, sep, name = line.partition("=")
            if sep and key.strip():
                names[key.strip().lower()] = name.strip()
    return names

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
    names = release_names()
    df["release"] = df["origin"].map(lambda o: names.get(str(o).lower(), "Custom"))
    df = df.rename(columns=LIBRARY_NAMES).reset_index(drop=True)
    df.insert(0, "song_path", SOURCE + ":" + df["rb_song_id"].astype(str))
    return df


# the build information beside a table
def info_path(path=REFERENCE):
    path = pathlib.Path(path)
    name = path.name
    for suffix in (".gz", ".csv"):
        if name.lower().endswith(suffix):
            name = name[:-len(suffix)]
    return path.with_name(name + ".json")


def load_info(path=REFERENCE):
    path = info_path(path)
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}