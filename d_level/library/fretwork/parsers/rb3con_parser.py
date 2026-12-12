"""
RB3CON_PARSER: RB3 CON (STFS) packages -> the same metadata row / note stream shapes as a song folder (from fretwork)

STFS block-address math (_fix_blocknum/_get_blockhash) is adapted from arkem/py360: https://github.com/arkem/py360
whose own credited source is the Free60 project's STFS documentation: https://free60.org/System-Software/Formats/STFS/

Only the .mid and songs.dta entries inside each song's folder are read, .mogg audio is never opened
DTA parsing lives in dta.py (shared with dta_parser)

One package can hold many songs: each folder under songs/ is matched to its songs.dta entry by the song id
song_path for each is f"{package path}::{song_id}"
A song that fails inside a pack is logged and listed on its own, the rest of the pack still loads

Lead guitar is read by mid_parser exactly as a notes.mid (RB3's track names are the same)

Additions for the tracker:
    checksums    MD5 / 'sha1:'-prefixed SHA-1 of the song's .mid, under 'notes.mid' like a song folder
                 YARG keys CON scores on the SHA-1 of the main midi plus any update / upgrade midi
    container    'rb3con', so the library table can mark the song as YARG only (Clone Hero doesn't load CONs)
    failed       songs.dta rows of songs that failed inside a package that opened, for unanalyzed.csv
    SongId       the numeric (song_id N), an update, a text song_id gets RB3Enhanced's number
    con_index    a package's song names and packed upgrades, read before the song
"""

import hashlib
import os
import pathlib
import struct

from d_level.library.fretwork.parsers import dta, ini_parser, mid_parser, pool, rb_mods

CONTAINER = 'rb3con'

STFS_MAGICS = (b'CON ', b'LIVE', b'PIRS')

# fast path by name -  extensionless files checked for STFS magic
FILENAME_SUFFIXES = ('_rb3con',)

# _Stfs reads this much header up front, so anything smaller can't be a package
STFS_HEADER_SIZE = 0x971A

class Rb3ConError(ValueError):
    """Raised for a malformed/unrecognized rb3con package."""


def is_rb3con_filename(name):
    lname = name.lower()
    return any(lname.endswith(suffix) for suffix in FILENAME_SUFFIXES)


# content check for a package without a _rb3con name: an extensionless file (CON / LIVE / PIRS is a package type, not
# an extension), only called for those (build.scan_library)
def sniff_rb3con(path):
    try:
        if os.path.getsize(path) < STFS_HEADER_SIZE:
            return False
        with open(path, 'rb') as f:
            return f.read(4) in STFS_MAGICS
    except OSError:
        return False


# ------------------------
# STFS container reading
# ------------------------

def _read_exact(f, n, what):
    data = f.read(n)
    if len(data) != n:
        raise Rb3ConError(f"truncated while reading {what} ({len(data)}/{n} bytes)")
    return data


class _BlockHash:
    __slots__ = ('info', 'nextblock')

    def __init__(self, data):
        self.info = data[0x14]
        self.nextblock = struct.unpack(">I", b'\x00' + data[0x15:0x18])[0]


class _FileEntry:
    __slots__ = ('name', 'isdirectory', 'firstblock', 'pathindex', 'size')

    def __init__(self, data):
        self.name = data[:0x28].rstrip(b'\x00').decode('utf-8', errors='replace')
        if not self.name:
            raise Rb3ConError("empty filename in file table")
        self.isdirectory = (data[0x28] & 0x80) == 0x80
        self.firstblock = struct.unpack("<I", data[0x2F:0x2F + 3] + b'\x00')[0]
        self.pathindex = struct.unpack(">h", data[0x32:0x34])[0]
        self.size = struct.unpack(">I", data[0x34:0x38])[0]


# The block-address math in this class (_fix_blocknum, _get_blockhash, _read_filetable_chain)
# adapted from arkem/py360 (https://github.com/arkem/py360)
# py360 is used under its license:
#
#   Copyright 2011 Arkem. All rights reserved.
#
#   Redistribution and use in source and binary forms, with or without modification, are
#   permitted provided that the following conditions are met:
#
#   Redistributions of source code must retain the above copyright notice, this list of
#   conditions and the following disclaimer. Redistributions in binary form must reproduce the
#   above copyright notice, this list of conditions and the following disclaimer in the
#   documentation and/or other materials provided with the distribution.
#
#   THIS SOFTWARE IS PROVIDED ``AS IS'' AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT
#   NOT LIMITED TO, THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR
#   PURPOSE ARE DISCLAIMED. IN NO EVENT SHALL THE AUTHOR OR CONTRIBUTORS BE LIABLE FOR ANY
#   DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES (INCLUDING, BUT
#   NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES; LOSS OF USE, DATA, OR PROFITS;
#   OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN
#   CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY
#   OUT OF THE USE OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.

class _Stfs:
    def __init__(self, path):
        self.path = path
        self.fd = open(path, 'rb')
        try:
            self._open()
        except BaseException:
            self.fd.close()
            raise

    def _open(self):
        magic = self.fd.read(4)
        if magic not in STFS_MAGICS:
            raise Rb3ConError(f"not an STFS package (bad magic {magic!r})")
        self.fd.seek(0)
        header = self.fd.read(0x971A)
        if len(header) < 0x971A:
            raise Rb3ConError("truncated STFS header")

        entry_id = struct.unpack(">I", header[0x340:0x344])[0]
        self.table_size_shift = 0 if ((entry_id + 0xFFF) & 0xF000) >> 0xC == 0xB else 1
        self.table_spacing = ((0xAB, 0x718F, 0xFE7DA), (0xAC, 0x723A, 0xFD00B))

        self.filetable_blockcount = struct.unpack("<H", header[0x37C:0x37E])[0]
        self.filetable_blocknumber = struct.unpack("<I", header[0x37E:0x381] + b'\x00')[0]
        self.allocated_count = struct.unpack(">I", header[0x395:0x399])[0]

        self._parse_filetable()

    def close(self):
        self.fd.close()

    def _read_block(self, blocknum, length=0x1000):
        self.fd.seek(0xC000 + blocknum * 0x1000)
        return self.fd.read(length)

    def _fix_blocknum(self, block_num):
        adjust = 0
        if block_num >= 0xAA:
            adjust += ((block_num // 0xAA) + 1) << self.table_size_shift
        if block_num >= 0x70E4:
            adjust += ((block_num // 0x70E4) + 1) << self.table_size_shift
        return adjust + block_num

    def _get_blockhash(self, blocknum, table_offset=0):
        record = blocknum % 0xAA
        tablenum = blocknum // 0xAA * self.table_spacing[self.table_size_shift][0]
        if blocknum >= 0xAA:
            tablenum += (blocknum // 0x70E4 + 1) << self.table_size_shift
            if blocknum >= 0x70E4:
                tablenum += 1 << self.table_size_shift
        tablenum += table_offset - (1 << self.table_size_shift)
        hashdata = self._read_block(tablenum)
        return _BlockHash(hashdata[record * 0x18: record * 0x18 + 0x18])

    # File table's first block is conventionally block 0
    def _read_filetable_chain(self, firstblock, numblocks):
        buf = bytearray()
        block = firstblock
        for _ in range(numblocks):
            buf += self._read_block(self._fix_blocknum(block), 0x1000)
            blockhash = self._get_blockhash(block)
            if self.table_size_shift > 0 and blockhash.info < 0x80:
                blockhash = self._get_blockhash(block, 1)
            block = blockhash.nextblock
        return bytes(buf)

    def _read_chain(self, firstblock, size):
        buf = bytearray()
        block = firstblock
        info = 0x80
        remaining = size
        while remaining > 0 and 0 < block < self.allocated_count and info >= 0x80:
            readlen = min(0x1000, remaining)
            buf += self._read_block(self._fix_blocknum(block), readlen)
            remaining -= readlen
            blockhash = self._get_blockhash(block)
            if self.table_size_shift > 0 and blockhash.info < 0x80:
                blockhash = self._get_blockhash(block, 1)
            block = blockhash.nextblock
            info = blockhash.info
        return bytes(buf)

    def _parse_filetable(self):
        raw = self._read_filetable_chain(self.filetable_blocknumber, self.filetable_blockcount)
        entries = []
        for i in range(0, len(raw), 0x40):
            chunk = raw[i:i + 0x40]
            if len(chunk) < 0x40 or chunk[0] == 0:
                continue
            try:
                entries.append(_FileEntry(chunk))
            except Rb3ConError:
                continue

        self.entries = entries
        self.paths = {}
        for entry in entries:
            parts = [entry.name]
            cur = entry
            while cur.pathindex != -1 and cur.pathindex < len(entries):
                cur = entries[cur.pathindex]
                parts.append(cur.name)
            parts.reverse()
            self.paths['/'.join(parts)] = entry

    def read_file(self, entry):
        return self._read_chain(entry.firstblock, entry.size)

    # a file by its path inside the package
    def find(self, inner):
        wanted = inner.lower()
        return next((e for p, e in self.paths.items() if p.lower() == wanted and not e.isdirectory), None)


# one file out of a package (a packed upgrade's _plus.mid)
def read_inner(path, inner):
    stfs = _Stfs(path)
    try:
        entry = stfs.find(inner)
        if entry is None:
            raise Rb3ConError(f"{path}: no {inner} in package")
        return stfs.read_file(entry)
    finally:
        stfs.close()


def _songs_dta(stfs):
    return next((e for p, e in stfs.paths.items() if p.lower().endswith('songs.dta') and not e.isdirectory), None)


def con_index(path):
    path = str(pathlib.Path(path).resolve())
    stfs = _Stfs(path)
    try:
        dta_entry = _songs_dta(stfs)
        names = None
        if dta_entry is not None:
            names = [entry[0] for entry in dta.song_entries(dta.parse(stfs.read_file(dta_entry).decode('latin1')))]
        upgrades = {}
        upgrades_dta = rb_mods.packed_upgrades_dta(stfs.paths)
        if upgrades_dta is not None:
            text = stfs.read_file(stfs.paths[upgrades_dta]).decode('latin1')
            upgrades = rb_mods.packed_upgrades(stfs.paths, text)
        return {'songs': names, 'upgrades': upgrades}
    finally:
        stfs.close()


def _con_index_worker(file):
    try:
        return con_index(file), None
    except Exception as exc:
        return None, pool.error_row(file, exc)

# packages -> {package path: con_index or None (couldn't be opened)}
def con_index_loop(files, max_workers=None):
    files = [str(pathlib.Path(f).resolve()) for f in files]
    return {file: result for file, (result, _error)
            in zip(files, pool.run_parallel(_con_index_worker, files, "Indexing rb3con", "file", max_workers,
                                            chunksize=1))}


# --------------------
# Song-level parsing
# --------------------

def midi_checksums(mid_bytes):
    return {'notes.mid': hashlib.md5(mid_bytes).hexdigest(), 'sha1:notes.mid': hashlib.sha1(mid_bytes).hexdigest()}

# the metadata row, with SongId
def _meta_row(song_entry, song_path, mods=None):
    pairs = dta.song_pairs(song_entry)
    pairs.setdefault('name', song_path.rsplit('::', 1)[-1])
    row = ini_parser.ini_metadata_from_pairs(pairs, song_path)
    row['SongId'] = (mods.song_id if mods is not None and mods.song_id else None) or dta.song_key(song_entry)
    return row


def _song_folder(song_entry):
    song = dta.find(song_entry, 'song')
    name = dta.find_text(song, 'name') if song else None
    parts = str(name or '').replace('\\', '/').strip('/').split('/')
    if len(parts) >= 3 and parts[0].lower() == 'songs':
        return parts[1], parts[-1] + '.mid'
    return None, None

# the .mid from songs.dta, otherwise the folder's first .mid
def _rb3con_song(stfs, song_id, song_entry, folder_path, mods=None, mid_name=None):
    song_path = f"{stfs.path}::{song_id}"
    meta_row = _meta_row(song_entry, song_path, mods)

    in_folder = [(path, e) for path, e in stfs.paths.items()
                 if path.startswith(folder_path + '/') and path.lower().endswith('.mid') and not e.isdirectory]
    mid_entry = next((e for path, e in in_folder if mid_name and path.lower() == f"{folder_path}/{mid_name}".lower()),
                     None) or next((e for _, e in in_folder), None)
    if mid_entry is None:
        raise Rb3ConError(f"{song_path}: no .mid file found under {folder_path}")

    mid_bytes = stfs.read_file(mid_entry)
    overlays = rb_mods.load(mods)
    note_stream = mid_parser.mid_notes_from_bytes(mid_bytes, song_path, warn_label=f"{song_path}!{mid_entry.name}",
                                                  overlays=overlays)
    note_stream['checksums'] = midi_checksums(rb_mods.keyed_bytes(mid_bytes, overlays))
    note_stream['container'] = CONTAINER
    note_stream['rb_mods'] = mods.labels() if mods is not None else []
    return meta_row, note_stream


# one package -> (songs, song_errors, failed)
#   songs        [(meta_row, note_stream)]
#   song_errors  (song_path, error, message) for songs that failed on their own
#   failed       {song_path: meta_row} for those songs, so they still get an unanalyzed row
#   mods:        {shortname: rb_mods.Mods} for this package's songs
def rb3con_songs(path, mods=None):
    path = str(pathlib.Path(path).resolve())
    mods = mods or {}
    stfs = _Stfs(path)
    try:
        dta_entry = _songs_dta(stfs)
        if dta_entry is None:
            raise Rb3ConError(f"{path}: no songs.dta found in package")
        dta_text = stfs.read_file(dta_entry).decode('latin1')
        dta_songs = {entry[0]: entry for entry in dta.song_entries(dta.parse(dta_text))}

        song_folders = {
            p[len('songs/'):].split('/', 1)[0].lower(): f"songs/{p[len('songs/'):].split('/', 1)[0]}"
            for p, e in stfs.paths.items()
            if e.isdirectory and p.lower().startswith('songs/') and p.count('/') == 1 and p != 'songs'
        }

        songs, song_errors, failed = [], [], {}
        matched = 0
        for song_id, song_entry in dta_songs.items():
            folder, mid_name = _song_folder(song_entry)
            folder_path = song_folders.get((folder or song_id).lower()) or song_folders.get(song_id.lower())
            if folder_path is None:
                if dta.find(song_entry, 'song') is not None:
                    song_errors.append(pool.error_row(
                        f"{path}::{song_id}",
                        Rb3ConError(f"no song folder for {song_id} (songs/{folder or song_id}/ isn't in the package)")))
                continue
            matched += 1
            try:
                songs.append(_rb3con_song(stfs, song_id, song_entry, folder_path, mods.get(song_id), mid_name))
            except Exception as exc:
                song_path = f"{path}::{song_id}"
                song_errors.append(pool.error_row(song_path, exc))
                try:
                    failed[song_path] = _meta_row(song_entry, song_path, mods.get(song_id))
                except Exception:
                    pass

        if not matched:
            raise Rb3ConError(f"{path}: no song folders matched an entry in songs.dta")
        return songs, song_errors, failed
    finally:
        stfs.close()


# -----------
# Search loop - parallel, one package per task
# -----------

def _rb3con_worker(task):
    file, mods = task
    try:
        return rb3con_songs(file, mods), None
    except Exception as exc:
        return None, pool.error_row(file, exc)


# packages -> (ini_rows, note_index, failed_songs, failed_packages)
#   failed_songs     {song_path: meta_row} songs that failed inside a package that opened
#   failed_packages  [package path] packages that couldn't be opened or read at all
#   mods_by_file:    {package path: {shortname: rb_mods.Mods}} for the songs that have overlays
def rb3con_loop(files, errors=None, max_workers=None, mods_by_file=None):
    errors = errors if errors is not None else []
    files = list(files)
    mods_by_file = mods_by_file or {}
    tasks = [(file, mods_by_file.get(str(pathlib.Path(file).resolve()))) for file in files]
    ini_rows, note_index, failed_songs, failed_packages = {}, {}, {}, []
    for file, (result, error) in zip(files, pool.run_parallel(_rb3con_worker, tasks, "Parsing rb3con", "file",
                                                                max_workers, chunksize=1)):
        if result is None:
            errors.append(error)
            failed_packages.append(str(pathlib.Path(file).resolve()))
            continue
        songs, song_errors, failed = result
        errors.extend(song_errors)
        failed_songs.update(failed)
        for meta_row, note_stream in songs:
            errors.extend(note_stream.pop('warnings', []))
            ini_rows[meta_row['SongPath']] = meta_row
            note_index[meta_row['SongPath']] = note_stream
    return ini_rows, note_index, failed_songs, failed_packages


# a package that couldn't be read -> (meta_row, checksums) for its unanalyzed row
def rb3con_unparsed(path):
    path = pathlib.Path(path)
    try:
        with open(path, 'rb') as f:
            md5 = hashlib.file_digest(f, 'md5').hexdigest()
            f.seek(0)
            sha1 = hashlib.file_digest(f, 'sha1').hexdigest()
    except OSError:
        return None, {}
    meta_row = {'SongPath': str(path.resolve()), 'Name': path.name, 'Artist': 'unk', 'Charter': 'unk',
                'Release': 'Custom', 'Difficulty': {}}
    return meta_row, {CONTAINER: md5, f'sha1:{CONTAINER}': sha1}