"""
CACHE: the song cache - every song in a song folder, parsed once by fretwork (library/fretwork/build.py)

One cache per song folder, overwritten on each rebuild:

    caches/main.pkl             LIBRARY_PATH: the songs Clone Hero / YARG plays, unless YARG_LIBRARY_PATH set
                                With one folder both games share the cache and library table
    caches/yarg.pkl             only when YARG_LIBRARY_PATH is set
    caches/main_errors.csv      beside each cache, when anything failed to parse or needed a workaround

working/state.json records each cache, and is what decides whether to rebuild:

    {"libraries": {"main": {"sha256", "built_at", "search_path", "cache_version", "fingerprint"}, ...}}

    sha256          pkl only opened when its SHA-256 matches state.json
    cache_version   version when built, any other version triggers a rebuild
    fingerprint     the relative path, size and modified time of every song.ini, notes.chart, notes.mid, 
                    .sng, songs.dta, other .mid (extracted Rock Band packs) and possible RB3 CON package

    Step 1 of each update (update.py), when the library changes
    running python -m d_level clonehero --rebuild forces a rebuild of the cache
"""

import contextlib
import datetime
import hashlib
import io
import json
import os
import pathlib
import pickle

from d_level.config import PATHS
from d_level.errors import LevelError
from d_level.library.fretwork.functions.library_walk import walk_library
from d_level.library.fretwork.parsers import rb3con_parser

# Cache version history:
#   1  MD5 + SHA-1 checksums of every notes file - align to games +scoring/note state data
#   2  drop strum / HOPO / tap state - testing did not help, just added complexity / larger cache
#   3  dropped retrieval codes, and other fretwork specifics
#   4  drop caching artifacts, BREs added for YARG scoring accuracy
#   5  tempos and time signatures dropped (missed artifacts)
#   6  song.ini sustain_cutoff_threshold fix
#   7  Rock Band song formats (rb3con, unpacked dtas), note times stored as float32 (cache size reduction)
CACHE_VERSION = 7

NAMES = {"song.ini", "notes.chart", "notes.mid", "songs.dta"}  # the files the build reads, for fingerprint
EXTS = {".sng", ".mid"}


class BuildError(LevelError):
    pass


class UnknownCacheError(LevelError):
    """A cache file whose hash this tool did not record."""


# -----------------
# fingerprint
# -----------------

# files the build reads
def song_files(search_path):
    for dirpath, dirnames, filenames in walk_library(search_path):
        dirnames.sort()
        for name in sorted(filenames):
            low = name.lower()
            if low in NAMES or os.path.splitext(low)[1] in EXTS or rb3con_parser.is_candidate(low):
                yield pathlib.Path(dirpath, name)


# {"files": n, "songs": n, "digest": sha256 hex}
def fingerprint(search_path):
    root = pathlib.Path(search_path)
    digest = hashlib.sha256()
    files = songs = 0
    for path in song_files(root):
        try:
            st = path.stat()
        except OSError:
            continue
        rel = path.relative_to(root).as_posix()
        digest.update(f"{rel}\0{st.st_size}\0{st.st_mtime_ns}\n".encode("utf-8", "surrogateescape"))
        files += 1
        low = path.name.lower()
        songs += low == "song.ini" or low.endswith(".sng") or rb3con_parser.is_rb3con_filename(low)
    return {"files": files, "songs": songs, "digest": digest.hexdigest()}


# ------------
# state.json
# ------------

def sha256_file(path, chunk=1 << 20):
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        while block := f.read(chunk):
            digest.update(block)
    return digest.hexdigest()


def _read(paths):
    try:
        data = json.loads(paths.state_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"libraries": {}}
    return data if isinstance(data.get("libraries"), dict) else {"libraries": {}}   # an older layout: rebuild


def _write(data, paths):
    paths.state_file.parent.mkdir(parents=True, exist_ok=True)
    tmp = paths.state_file.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    tmp.replace(paths.state_file)

# the state.json entry for a library's cache
def recorded(library, paths=PATHS):
    return _read(paths)["libraries"].get(library)

# reason for rebuild
def needs_build(library, search_path, paths=PATHS):
    current = fingerprint(search_path)
    entry = recorded(library, paths)
    if entry is None:
        return "no song cache for this library yet", current
    if not paths.cache(library).is_file():
        return "the song cache file is missing", current
    if entry.get("cache_version") != CACHE_VERSION:
        return f"the song cache's format changed: v{entry.get('cache_version')} -> v{CACHE_VERSION}", current
    if pathlib.Path(entry["search_path"]).resolve() != pathlib.Path(search_path).resolve():
        return "the song folder changed", current
    if entry["fingerprint"]["digest"] != current["digest"]:
        delta = current["songs"] - entry["fingerprint"]["songs"]
        return "library changed" + (f", {delta:+,d} songs" if delta else ""), current
    return "", current


# ---------------
# build & load
# ---------------

# parse every song under search_path into caches/<library>.pkl and record the state.json entry
# full fretwork report w/ verbose, or just the errors w/ quiet
def build(library, search_path, paths=PATHS, verbose=False, quiet=False):
    from d_level.library.fretwork import build as fretwork_build
    search_path = pathlib.Path(search_path)
    if not search_path.is_dir():
        raise BuildError(f"Song folder not found: {search_path} - set LIBRARY_PATH in settings.py")
    taken = fingerprint(search_path)
    errors_path = paths.cache_errors(library)
    errors_path.unlink(missing_ok=True)
    report = io.StringIO()
    out = contextlib.nullcontext() if verbose else contextlib.redirect_stdout(report)
    err = contextlib.redirect_stderr(io.StringIO()) if quiet else contextlib.nullcontext()
    try:
        with out, err:
            built = fretwork_build.build_cache(search_path, errors_path)
    except Exception as exc:
        raise BuildError(f"The song cache couldn't be built: {exc}\n{report.getvalue()}".rstrip()) from exc
    cache_path = paths.cache(library)
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = cache_path.with_suffix(".tmp")
    with open(tmp, "wb") as f:
        pickle.dump(built, f, protocol=pickle.HIGHEST_PROTOCOL)
    tmp.replace(cache_path)
    entry = {"sha256": sha256_file(cache_path), "built_at": datetime.datetime.now().isoformat(timespec="seconds"),
             "search_path": str(search_path), "cache_version": CACHE_VERSION, "fingerprint": taken,
             "songs": len(built["songs"])}     # songs actually cached (the fingerprint can't count songs inside packages)
    data = _read(paths)
    data["libraries"][library] = entry
    _write(data, paths)
    return entry


def load(library, paths=PATHS):
    entry = recorded(library, paths)
    path = paths.cache(library)
    if entry is None or not path.is_file():
        return None
    actual = sha256_file(path)
    if actual != entry["sha256"]:
        raise UnknownCacheError(f"{path} isn't the song cache this tool wrote (SHA-256 {actual[:12]}...) - refusing "
                                f"to open it. Rebuild it: python -m d_level clonehero --rebuild (or yarg)")
    with open(path, "rb") as f:
        return pickle.load(f), entry