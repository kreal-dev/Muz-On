"""Reads music libraries: Library.musicdb of Music on the Mac and the XML library of iTunes."""
from __future__ import annotations

import plistlib
import struct
import unicodedata
import urllib.parse
import zlib
from dataclasses import dataclass, field

import pyaes

KEY = b"BHUILuilfghuila3"
LOVED = 2  # what Music stores for a heart; other values mean "no heart"

AUDIO = {"mp3", "flac", "m4a", "aac", "ogg", "opus", "wav", "aiff", "aif", "alac", "wma", "mka", "ape", "dsf"}


class FormatError(Exception):
    pass


@dataclass
class Track:
    id: str
    title: str = ""
    artist: str = ""
    album: str = ""
    loved: bool = False
    path: str = ""  # full path on the computer that wrote the library
    duration: int = 0  # ms


@dataclass
class Playlist:
    id: str
    name: str
    smart: bool = False
    items: list = field(default_factory=list)


@dataclass
class Library:
    tracks: dict = field(default_factory=dict)  # id -> Track
    playlists: dict = field(default_factory=dict)  # id -> Playlist
    music_folder: str = ""


def key(path: str) -> str:
    """One spelling for a path: macOS and Android write й, case and outer spaces differently, and
    the phone's storage refuses a few characters that are then written as "_"."""
    path = unicodedata.normalize("NFC", path.replace("\\", "/"))
    return "/".join(safe_name(s.strip()) for s in path.split("/")).casefold()


def safe_name(name: str) -> str:
    return "".join("_" if c in ':*?"<>|' or ord(c) < 32 else c for c in name)


def is_audio(path: str) -> bool:
    name = path.rsplit("/", 1)[-1]
    return not name.startswith(".") and "." in name and name.rsplit(".", 1)[-1].lower() in AUDIO


def url_path(url: str) -> str:
    if not url.startswith("file://"):
        return ""
    path = urllib.parse.unquote(url[7:])
    if path.startswith("localhost"):
        path = path[9:]
    # file:///D:/Music/a.mp3 is D:/Music/a.mp3
    if len(path) > 2 and path[0] == "/" and path[2] == ":":
        path = path[1:]
    return path


def _u32(b, o):
    return struct.unpack_from("<I", b, o)[0]


def _pid(b, o):
    return b[o:o + 8][::-1].hex().upper()


def _text(b, q, size):
    n = min(_u32(b, q + 24), size - 36)
    raw = b[q + 36:q + 36 + n]
    return raw.decode("utf-16-le" if _u32(b, q + 20) == 1 else "utf-8", "replace")


def _unpack(raw: bytes) -> bytes:
    if raw[:4] != b"hfma":
        raise FormatError("not a Music library")
    header = _u32(raw, 4)
    body = raw[header:]
    n = min(_u32(raw, 84), len(body))
    n -= n % 16
    aes = pyaes.AES(KEY)
    plain = b"".join(bytes(aes.decrypt(body[i:i + 16])) for i in range(0, n, 16))
    return zlib.decompress(plain + body[n:])


def parse_musicdb(raw: bytes) -> Library:
    d = _unpack(raw)
    lib, o = Library(), 0
    while o + 16 <= len(d):
        if d[o:o + 4] != b"hsma":
            raise FormatError("unknown section at %d" % o)
        total, kind, start = _u32(d, o + 8), _u32(d, o + 12), o + _u32(d, o + 4)
        if total <= 0:
            raise FormatError("empty section at %d" % o)
        if kind in (1, 2):
            tag = b"itma" if kind == 1 else b"lpma"
            p = start + _u32(d, start + 4)
            while p < o + total:
                if d[p:p + 4] != tag:
                    raise FormatError("unknown record at %d" % p)
                head, size = _u32(d, p + 4), _u32(d, p + 8)
                blocks, q = [], p + head
                while q < p + size:
                    n = _u32(d, q + 8)
                    if n <= 0:
                        raise FormatError("empty block at %d" % q)
                    blocks.append((_u32(d, q + 12), q, n))
                    q += n
                if kind == 1:
                    _track(lib, d, p, blocks)
                else:
                    _playlist(lib, d, p, blocks)
                p += size
        o += total
    return lib


def _track(lib, d, p, blocks):
    t = Track(_pid(d, p + 16), loved=d[p + 62] == LOVED)
    text = {}
    for kind, q, size in blocks:
        if kind == 1:
            t.duration = _u32(d, q + 20 + 156)
        elif kind in (0x02, 0x03, 0x04, 0x0B, 0x1B) and size >= 36 and _u32(d, q + 20) in (1, 2):
            text[kind] = _text(d, q, size)
    t.title, t.album = text.get(2, ""), text.get(3, "")
    t.artist = text.get(4) or text.get(0x1B, "")
    t.path = url_path(text.get(0x0B, ""))
    lib.tracks[t.id] = t


def _playlist(lib, d, p, blocks):
    if d[p + 44] or struct.unpack_from("<H", d, p + 78)[0]:
        return  # the library itself and the built-in lists
    pl = Playlist(_pid(d, p + 30), "")
    for kind, q, size in blocks:
        if kind == 0xC8:
            pl.name = _text(d, q, size)
        elif kind == 0xC9:
            pl.smart = True
        elif kind == 0xCE:
            pl.items.append(_pid(d, q + 40))
    lib.playlists[pl.id] = pl


def parse_xml(raw: bytes) -> Library:
    root = plistlib.loads(raw)
    lib = Library(music_folder=url_path(root.get("Music Folder", "")))
    by_number = {}
    for number, t in root.get("Tracks", {}).items():
        pid = str(t.get("Persistent ID", "")).upper()
        if not pid or t.get("Movie") or t.get("Podcast"):
            continue
        by_number[int(number)] = pid
        lib.tracks[pid] = Track(
            pid, t.get("Name", ""), t.get("Artist") or t.get("Album Artist", ""), t.get("Album", ""),
            bool(t.get("Loved") or t.get("Favorited")), url_path(t.get("Location", "")), t.get("Total Time", 0))
    for p in root.get("Playlists", []):
        pid = str(p.get("Playlist Persistent ID", "")).upper()
        if not pid or p.get("Master") or "Distinguished Kind" in p or p.get("Folder") or p.get("Visible") is False:
            continue
        items = [by_number[i["Track ID"]] for i in p.get("Playlist Items", []) if i.get("Track ID") in by_number]
        lib.playlists[pid] = Playlist(pid, p.get("Name", ""), "Smart Criteria" in p, items)
    return lib


def apply_order(lib: Library, text: str) -> None:
    """Puts playlists in the order of playlist-order.txt: "#<playlist id>", then its song ids. An
    order that does not hold the same songs as the database is from another moment and is ignored."""
    orders, current = {}, None
    for line in text.splitlines():
        line = line.strip().upper()
        if line.startswith("#"):
            current = orders.setdefault(line[1:], [])
        elif line and current is not None:
            current.append(line)
    for pid, order in orders.items():
        pl = lib.playlists.get(pid)
        if pl and sorted(pl.items) == sorted(order):
            pl.items = order
