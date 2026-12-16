"""
SOURCES:

The lists in library/fretwork/sources/:
    gh.txt              Guitar Hero officials
    rb.txt              Rock Band officials
    sources.txt         Clone Hero community icons
    opensource.txt      ids per YARG OpenSource
    rb3dx.txt           ids per RB3DX
"""

import functools
import pathlib

SOURCES_DIR = pathlib.Path(__file__).resolve().parent / "fretwork" / "sources"
SOURCE_FILES = ("gh.txt", "rb.txt", "sources.txt", "opensource.txt", "rb3dx.txt")

CUSTOM = "Custom"


def load(files=SOURCE_FILES):
    names = {}
    for filename in files:
        path = SOURCES_DIR / filename
        if not path.exists():
            print(f"  [warn] source list missing, some songs will show as {CUSTOM}: {path}")
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            key, sep, name = line.partition("=")
            if sep and key.strip():
                names.setdefault(key.strip().lower(), name.strip())
    return names


@functools.cache
def names():
    return load()


def is_known(source_id):
    return str(source_id or "").strip().lower() in names()


def release_name(source_id):
    return names().get(str(source_id or "").strip().lower(), CUSTOM)
