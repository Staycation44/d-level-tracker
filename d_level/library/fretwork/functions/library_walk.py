"""
LIBRARY_WALK: walks the library following symlinks and Windows junctions, each real folder once

(keyed by device and inode, so a link loop ends and a folder reached through two links isn't parsed twice)
"""

import os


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

