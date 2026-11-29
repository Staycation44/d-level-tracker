"""
LIBRARY_WALK: walks the library following symlinks and Windows junctions, each real folder once
find_ci() finds a relative path case-insensitively (songs.dta midi_file paths, on every platform)

(keyed by device and inode, so a link loop ends and a folder reached through two links isn't parsed twice)
"""

import os
import pathlib


def walk_library(search_path):
    seen = set()
    for dirpath, dirnames, filenames in os.walk(search_path, followlinks=True):
        try:
            st = os.stat(dirpath)
        except OSError:
            dirnames[:] = []
            continue
        if st.st_ino:
            key = (st.st_dev, st.st_ino)
            if key in seen:     # symlink cycle, or a second link to an already-walked folder
                dirnames[:] = []
                continue
            seen.add(key)
        yield dirpath, dirnames, filenames


# relative path -> the existing file / folder, each part matched case-insensitively, or None
def find_ci(root, rel, want_dir=False):
    cur = pathlib.Path(root)
    for part in pathlib.PurePosixPath(str(rel).replace('\\', '/')).parts:
        if part in ('', '.'):
            continue
        candidate = cur / part
        if not candidate.exists():
            candidate = _entry_ci(cur, part)
            if candidate is None:
                return None
        cur = candidate
    found = cur.is_dir() if want_dir else cur.is_file()
    return cur if found else None


def _entry_ci(folder, name):
    wanted = name.lower()
    try:
        for entry in os.scandir(folder):
            if entry.name.lower() == wanted:
                return pathlib.Path(folder, entry.name)
    except OSError:
        pass
    return None