"""
RB_MODS: Rock Band update and upgrade MIDIs, laid over a song's own MIDI the way YARG does

finds the overlays, and reads one song's overlay bytes
"""

import dataclasses
import os
import pathlib

from d_level.library.fretwork.functions import library_walk
from d_level.library.fretwork.parsers import dta

UPDATES_FOLDER = 'songs_updates'
UPDATES_DTA = 'songs_updates.dta'
UPDATE_SUFFIX = '_update.mid'
UPGRADES_FOLDER = 'songs_upgrades'
UPGRADES_DTA = 'upgrades.dta'
UPGRADE_SUFFIX = '_plus.mid'
PACKED_UPGRADES_DTA = f'{UPGRADES_FOLDER}/{UPGRADES_DTA}'


@dataclasses.dataclass(frozen=True)
class Mods:
    update: str = None          # the _update.mid path, or None
    upgrade: tuple = None       # ('file', _plus.mid path) | ('con', CON path, path inside it), or None
    song_id: int = None         # an update's (song_id N), which replaces the song's own

    def labels(self):
        return [kind for kind, value in (('update', self.update), ('upgrade', self.upgrade)) if value]

# folder names YARG matches
def is_updates_dir(dirpath, filenames):
    return pathlib.Path(dirpath).name == UPDATES_FOLDER and any(n.lower() == UPDATES_DTA for n in filenames)


def is_upgrades_dir(dirpath, filenames):
    return pathlib.Path(dirpath).name == UPGRADES_FOLDER and any(n.lower() == UPGRADES_DTA for n in filenames)


def _mtime(path):
    try:
        return os.stat(path).st_mtime_ns
    except OSError:
        return 0


def _nodes(text):
    return dta.song_entries(dta.parse(text))

# one songs_updates folder
def updates_in(folder):
    folder = pathlib.Path(folder)
    dta_path = library_walk.find_ci(folder, UPDATES_DTA)
    found = {}
    for node in _nodes(dta_path.read_bytes().decode('latin1')):
        name = node[0]
        midi, sid = found.get(name, (None, None))
        if name not in found:
            path = library_walk.find_ci(folder, f"{name}/{name}{UPDATE_SUFFIX}")
            midi = str(path) if path is not None else None
        found[name] = (midi, dta.song_id(node) or sid)
    return _mtime(dta_path), found

# one songs_upgrades folder (different I promise)
def upgrades_in(folder):
    folder = pathlib.Path(folder)
    dta_path = library_walk.find_ci(folder, UPGRADES_DTA)
    found = {}
    for node in _nodes(dta_path.read_bytes().decode('latin1')):
        path = library_walk.find_ci(folder, node[0].lower() + UPGRADE_SUFFIX)
        if path is not None:
            found[node[0]] = (_mtime(path), ('file', str(path)))
    return found

# a CON's file listing
def packed_upgrades(paths, dta_text):
    by_lower = {p.lower(): p for p in paths}
    found = {}
    for node in _nodes(dta_text):
        inner = by_lower.get(f"{UPGRADES_FOLDER}/{node[0]}{UPGRADE_SUFFIX}".lower())
        if inner is not None:
            found[node[0]] = inner
    return found


def packed_upgrades_dta(paths):
    return next((p for p in paths if p.lower() == PACKED_UPGRADES_DTA), None)

# the folders and CONs' upgrades -> ({name: Mods}, errors)
#   update_dirs   songs_updates folders
#   upgrade_dirs  songs_upgrades folders
#   con_upgrades  {CON path: {name: inner path}}
def collect(update_dirs=(), upgrade_dirs=(), con_upgrades=None, errors=None):
    errors = errors if errors is not None else []
    updates, upgrades = {}, {}
    for folder in sorted(str(f) for f in update_dirs):
        try:
            when, found = updates_in(folder)
        except Exception as exc:
            errors.append((str(folder), type(exc).__name__, f"songs_updates.dta not read: {exc}"))
            continue
        for name, (midi, sid) in found.items():
            if name not in updates or when > updates[name][0]:
                updates[name] = (when, midi, sid)
    candidates = []
    for con, found in sorted((con_upgrades or {}).items()):
        when = _mtime(con)
        candidates.extend((name, (when, ('con', con, inner))) for name, inner in found.items())
    for folder in sorted(str(f) for f in upgrade_dirs):
        try:
            candidates.extend(upgrades_in(folder).items())
        except Exception as exc:
            errors.append((str(folder), type(exc).__name__, f"upgrades.dta not read: {exc}"))
    for name, (when, ref) in candidates:
        if name not in upgrades or when > upgrades[name][0]:
            upgrades[name] = (when, ref)
    mods = {}
    for name in set(updates) | set(upgrades):
        _w, midi, sid = updates.get(name, (None, None, None))
        mods[name] = Mods(update=midi, upgrade=upgrades[name][1] if name in upgrades else None, song_id=sid)
    return mods, errors

# a song's overlays -> [(label, bytes)], update first
def load(mods):
    if mods is None:
        return []
    out = []
    if mods.update:
        out.append((pathlib.Path(mods.update).name, pathlib.Path(mods.update).read_bytes()))
    if mods.upgrade:
        if mods.upgrade[0] == 'file':
            out.append((pathlib.Path(mods.upgrade[1]).name, pathlib.Path(mods.upgrade[1]).read_bytes()))
        else:
            from d_level.library.fretwork.parsers import rb3con_parser
            _kind, con, inner = mods.upgrade
            out.append((f"{pathlib.Path(con).name}!{inner}", rb3con_parser.read_inner(con, inner)))
    return out


# the song's MIDI + its overlays -> the bytes YARG hashes, one after another
def keyed_bytes(data, overlays):
    return data + b''.join(raw for _label, raw in overlays)