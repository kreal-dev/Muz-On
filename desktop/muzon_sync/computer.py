"""The computer's side: Music on the Mac, iTunes on Windows, or just a folder with music."""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

from . import library
from .adb import HIDE
from .errors import SyncError
from .library import is_audio, key

HERE = Path(__file__).resolve().parent


def music_folder():
    """The person's Music folder: Windows and Linux let it be moved and, on Linux, be named otherwise."""
    if sys.platform == "win32":
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as k:
                return Path(os.path.expandvars(winreg.QueryValueEx(k, "My Music")[0]))
        except OSError:
            pass
    elif sys.platform != "darwin":
        try:
            out = subprocess.run(["xdg-user-dir", "MUSIC"], capture_output=True, text=True, timeout=5).stdout.strip()
            if out and Path(out) != Path.home() and Path(out).is_dir():
                return Path(out)
        except (OSError, subprocess.TimeoutExpired):
            pass
    return Path.home() / "Music"


def script(name):
    """Scripts shared with tools/: beside the package in a build, in the repository otherwise."""
    for folder in (HERE / "scripts", HERE.parent.parent / "tools", HERE.parent.parent / "tools/windows"):
        if (folder / name).is_file():
            return str(folder / name)
    raise SyncError("broken_install", name)


class Computer:
    def __init__(self, store):
        self.store = store
        self.state_file = store.dir / "made-playlists.txt"
        self.music_root = music_folder()
        self.file = self._library_file()
        self.kind = {".musicdb": "musicdb", ".xml": "xml"}.get(self.file.suffix.lower(), "") if self.file else ""
        self.library = library.Library()
        self.order = ""
        if store.settings["music_root"]:
            self.music_root = Path(store.settings["music_root"])

    def _library_file(self):
        chosen = self.store.settings["library"]
        if chosen == "none":
            return None
        music = music_folder()
        places = [Path(chosen)] if chosen else []
        for place in places:
            if place.is_dir():
                places += [place / "Library.musicdb", place / "iTunes Music Library.xml", place / "iTunes Library.xml", place / "Library.xml"]
        if not chosen:
            places = [music / "Music/Music Library.musiclibrary/Library.musicdb", music / "iTunes/iTunes Music Library.xml", music / "iTunes/iTunes Library.xml"]
        return next((p for p in places if p.is_file()), None)

    @property
    def can_apply(self):
        """Whether changes can go into the library: only into the one the running program shows."""
        own = Path.home() / "Music/Music/Music Library.musiclibrary/Library.musicdb"
        return (sys.platform == "darwin" and self.kind == "musicdb" and self.file == own) or (
            sys.platform == "win32" and self.kind == "xml" and self.file.parent == music_folder() / "iTunes")

    @property
    def can_heart(self):
        return self.can_apply and sys.platform == "darwin"  # iTunes for Windows has no way to set one

    def info(self):
        return {"kind": self.kind or "folder", "file": str(self.file or ""), "root": str(self.music_root), "platform": sys.platform,
                "canApply": self.can_apply, "canHeart": self.can_heart, "songs": len(self.library.tracks), "playlists": len(self.library.playlists),
                "time": os.path.getmtime(self.file) if self.file and self.file.exists() else None}

    def raw(self):
        return self.file.read_bytes() if self.file else b""

    def parse(self, raw):
        return library.parse_xml(raw) if self.kind == "xml" else library.parse_musicdb(raw)

    def load(self, with_order=True):
        if not self.file:
            self.library = library.Library()
            return b""
        try:
            raw = self.raw()
        except PermissionError as e:
            raise SyncError("no_media" if sys.platform == "darwin" else "library_format", e)
        try:
            self.library = self.parse(raw)
        except Exception as e:
            raise SyncError("library_format", e)
        if self.library.music_folder and not self.store.settings["music_root"] and Path(self.library.music_folder).is_dir():
            self.music_root = Path(self.library.music_folder)
        self._find_moved()
        if with_order:
            self.order = self.read_order()
        library.apply_order(self.library, self.order)
        return raw

    def _find_moved(self):
        """A library written on another computer, or for another drive letter, names files where they
        were there (D:/Music/Band/a.mp3). They are found in the music folder here by the end of the
        path: the more folders agree, the better."""
        lost = [t for t in self.library.tracks.values() if t.path and not os.path.isfile(t.path)]
        if not lost:
            return
        by_end = {}
        for rel in self.disk():
            parts = key(rel).split("/")
            for n in range(1, len(parts) + 1):
                by_end.setdefault("/".join(parts[-n:]), []).append(rel)
        for t in lost:
            parts = key(t.path).split("/")
            for n in range(len(parts), 0, -1):
                found = by_end.get("/".join(parts[-n:]))
                if found:
                    # One name alone may be any "01 Intro.mp3": only when there is no other.
                    if len(found) == 1:
                        t.path = str(self.music_root / found[0])
                    break

    def read_order(self):
        """The order playlists show in Music. Music keeps it outside its database, so only the running
        program can tell; it is not started just for that."""
        if not (sys.platform == "darwin" and self.can_apply) or subprocess.run(["pgrep", "-xq", "Music"]).returncode:
            return ""
        try:
            return self._run(["osascript", script("playlist-order.applescript")], 90)
        except SyncError as e:
            if e.code == "no_permission":
                raise
            return ""

    def rel(self, path):
        """A song's path under Music/ on the phone. One kept elsewhere on the computer keeps its last
        folders, by which the app finds it."""
        path = path.replace("\\", "/")
        root = str(self.music_root).replace("\\", "/").rstrip("/") + "/"
        if key(path).startswith(key(root)):
            return path[len(root):] if path.startswith(root) else "/".join(path.split("/")[root.count("/"):])
        return "/".join(path.strip("/").split("/")[-3:])

    def disk(self):
        """{path under the music folder: size} of the audio files there."""
        out = {}
        for folder, dirs, names in os.walk(self.music_root):
            dirs[:] = [d for d in dirs if not d.startswith(".")]
            for name in names:
                if is_audio(name):
                    path = os.path.join(folder, name)
                    try:
                        out[os.path.relpath(path, self.music_root).replace(os.sep, "/")] = os.path.getsize(path)
                    except OSError:
                        pass
        return out

    # ---- Changing the library

    def _run(self, command, timeout):
        try:
            r = subprocess.run(command, capture_output=True, timeout=timeout, stdin=subprocess.DEVNULL, **HIDE)
        except subprocess.TimeoutExpired:
            raise SyncError("music_timeout")
        err = r.stderr.decode("utf-8", "replace")
        if r.returncode:
            raise SyncError("no_permission" if "-1743" in err else "music", err)
        self.log = [s for s in err.splitlines() if s.strip()]
        return r.stdout.decode("utf-8", "replace")

    def apply(self, changes, tmp):
        """Applies hearts and playlists; returns the lines that tell the phone what was done."""
        source = Path(tmp) / "changes.json"
        source.write_text(json.dumps(changes, ensure_ascii=False), "utf-8")
        if sys.platform == "darwin":
            out = self._run(["osascript", "-l", "JavaScript", script("apply-changes.js"), str(source), str(self.state_file)], 600)
        else:
            out = self._powershell("-Changes", str(source), "-State", str(self.state_file))
        return [s.strip() for s in out.splitlines() if s.strip()]

    def add_songs(self, paths, tmp):
        names = Path(tmp) / "songs.txt"
        names.write_text("\n".join(map(str, paths)), "utf-8")
        if sys.platform == "darwin":
            self._run(["osascript", "-l", "JavaScript", script("add-songs.js"), str(names)], 600)
        else:
            self._powershell("-Songs", str(names))

    def _powershell(self, *args):
        return self._run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", script("apply-changes.ps1"), *args], 600)

    def wait(self, done, seconds=45, cancelled=lambda: False):
        """Music writes its library a little after a change. Reads it until [done] says it is there."""
        before = None
        end = time.time() + seconds
        while time.time() < end and not cancelled():
            stamp = os.path.getmtime(self.file)
            if stamp != before:
                before = stamp
                try:
                    lib = self.parse(self.raw())
                except Exception:  # caught in the middle of writing
                    before = None
                else:
                    if done(lib):
                        return True
            time.sleep(1)
        return False
