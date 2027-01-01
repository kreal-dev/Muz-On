"""The phone's side: a phone over adb, or a folder that stands for its Music folder (a memory card,
a mounted phone, a folder another program carries to the phone)."""
import json
import os
import re
import shlex
import shutil
import tempfile
from pathlib import Path

from .errors import SyncError
from .library import key, safe_name

APPS = ("dev.kreal.muzon", "dev.kreal.muzon.debug")
LIBRARY_DIRS = {"musicdb": "Music/Music Library.musiclibrary", "xml": "iTunes"}
LIBRARY_NAMES = {"musicdb": "Library.musicdb", "xml": "iTunes Music Library.xml"}
ORDER, APPLIED, CHANGES, PART = "playlist-order.txt", "muzon-applied.txt", "library-changes.json", ".muzon-part"


class Target:
    """Paths are relative to the Music folder, with "/" between names."""

    def __init__(self):
        self.files, self._dirs = {}, {}
        self.progress = lambda size: None  # bytes of the current file that have arrived
        self.stopped = lambda: False

    def scan(self):
        """{path: size} of every file in the Music folder."""
        self.files = {p: s for p, s in self._list() if not p.endswith(PART)}
        self._dirs = {}
        for path in self.files:
            while "/" in path:
                path = path.rsplit("/", 1)[0]
                self._dirs.setdefault(key(path), path)
        return self.files

    def place(self, rel):
        """Where a song goes: into the folders that are there already, however they are spelled."""
        parts = [safe_name(s.strip()) for s in rel.split("/")]
        for n in range(len(parts) - 1, 0, -1):
            found = self._dirs.get(key("/".join(parts[:n])))
            if found:
                return "/".join([found] + parts[n:])
        return "/".join(parts)

    def read_json(self, text):
        try:
            value = json.loads(text) if text else {}
            return value if isinstance(value, dict) else {}
        except ValueError:
            return {}

    def read_text(self, rel):
        return self.read(rel).decode("utf-8", "replace")


class AdbTarget(Target):
    ROOT = "/sdcard/Music/"

    def __init__(self, adb, serial):
        super().__init__()
        self.adb, self.serial = adb, serial
        self.app = None

    def _adb(self, *args, **kw):
        return self.adb.run("-s", self.serial, *args, **kw)

    def sh(self, command, **kw):
        return self._adb("exec-out", command, **kw)

    def info(self):
        ask = ["getprop ro.config.marketing_name", "getprop ro.product.marketname", "getprop ro.product.manufacturer",
               "getprop ro.product.model", "dumpsys battery | grep -m1 '^  level'", "df -k /sdcard | tail -1",
               "pm list packages dev.kreal.muzon", "dumpsys package dev.kreal.muzon | grep -m1 versionName"]
        out = self.sh("; echo =muzon=; ".join(ask)).split("=muzon=")
        name1, name2, maker, model, battery, space, apps, version = (out + [""] * 8)[:8]
        name = name1.strip() or name2.strip() or ("%s %s" % (maker.strip(), model.strip())).strip()
        level = re.search(r"\d+", battery)
        sizes = re.findall(r"\s(\d+)", space)
        packages = re.findall(r"package:(\S+)", apps)
        return {
            "name": name, "battery": int(level.group()) if level else None,
            "total": int(sizes[0]) * 1024 if len(sizes) > 2 else None, "free": int(sizes[2]) * 1024 if len(sizes) > 2 else None,
            "app": next((a for a in APPS if a in packages), None), "version": version.strip().partition("=")[2].split("\n")[0].strip(),
        }

    def _list(self):
        raw = self.sh("find /sdcard/Music -type f -printf '%s %p\\n' 2>/dev/null", binary=True, timeout=180)
        lines = raw.decode("utf-8", "replace").splitlines()
        if not lines:  # a find without -printf
            raw = self.sh("find /sdcard/Music -type f -exec stat -c '%s %n' {} + 2>/dev/null", binary=True, timeout=300)
            lines = raw.decode("utf-8", "replace").splitlines()
        for line in lines:
            size, _, path = line.partition(" ")
            if size.isdigit() and path.startswith(self.ROOT):
                yield path[len(self.ROOT):], int(size)

    def _cat(self, path):
        return self.sh("cat %s 2>/dev/null" % shlex.quote(path), binary=True, timeout=120)

    def read(self, rel):
        return self._cat(self.ROOT + rel)

    def changes(self):
        for app in APPS if self.app is None else (self.app,):
            value = self.read_json(self._cat("/sdcard/Android/data/%s/files/%s" % (app, CHANGES)).decode("utf-8", "replace"))
            if value:
                return value
        return {}

    def _shell(self, command):
        # exec-out does not return the exit code, so the command says itself how it went.
        out = self.sh("%s && echo muzon-ok" % command, timeout=120)
        if "muzon-ok" not in out:
            raise SyncError("phone_write", out)

    def _size(self, path):
        try:
            out = self.sh("stat -c %%s %s 2>/dev/null" % shlex.quote(path), timeout=10).strip()
            return int(out) if out.isdigit() else 0
        except SyncError:
            return 0

    def put(self, source, rel):
        """Copies under another name and renames at the end: a broken copy never passes for a song."""
        path = self.ROOT + rel
        part = path + PART
        self._shell("mkdir -p %s" % shlex.quote(path.rsplit("/", 1)[0]))
        try:
            self.adb.send(self.serial, source, part, lambda: self._size(part), self.progress, self.stopped)
            self._shell("[ $(stat -c %%s %s) = %d ] && mv -f %s %s" % (shlex.quote(part), os.path.getsize(source), shlex.quote(part), shlex.quote(path)))
        except SyncError:
            try:
                self.sh("rm -f %s" % shlex.quote(part), timeout=10, check=False)
            except SyncError:
                pass
            raise
        self.files[rel] = os.path.getsize(source)

    def get(self, rel, dest):
        self._adb("pull", self.ROOT + rel, str(dest), timeout=900)

    def announce(self, rels):
        """Tells the phone's media library about new files, so players see them at once."""
        if not rels:
            return
        with tempfile.TemporaryDirectory() as tmp:
            names = Path(tmp) / "scan"
            names.write_bytes(b"".join((self.ROOT + r).encode() + b"\0" for r in rels))
            self._adb("push", str(names), "/data/local/tmp/muzon-scan.txt")
        self.sh("xargs -0 -P 4 -n 1 sh -c 'content call --uri content://media/external --method scan_file --arg \"$0\" >/dev/null 2>&1' "
                "< /data/local/tmp/muzon-scan.txt; rm -f /data/local/tmp/muzon-scan.txt", timeout=600, check=False)

    def free(self):
        sizes = re.findall(r"\s(\d+)", self.sh("df -k /sdcard | tail -1"))
        return int(sizes[2]) * 1024 if len(sizes) > 2 else None


class FolderTarget(Target):
    def __init__(self, root):
        super().__init__()
        self.root = self.music_folder(Path(root))

    @staticmethod
    def music_folder(root):
        """A phone or card picked whole has its music in Music."""
        if root.name != "Music" and (root / "Music").is_dir() and not (root / "Music/Music Library.musiclibrary").exists():
            return root / "Music"
        return root

    def info(self):
        if not self.root.is_dir():
            raise SyncError("no_folder", self.root)
        use = shutil.disk_usage(self.root)
        return {"name": self.root.parent.name if self.root.name == "Music" and self.root.parent.name else self.root.name,
                "battery": None, "total": use.total, "free": use.free, "app": None, "version": ""}

    def _list(self):
        if not self.root.is_dir():
            raise SyncError("no_folder", self.root)
        for folder, dirs, names in os.walk(self.root):
            for name in names:
                path = os.path.join(folder, name)
                try:
                    yield os.path.relpath(path, self.root).replace(os.sep, "/"), os.path.getsize(path)
                except OSError:
                    pass

    def read(self, rel):
        try:
            return (self.root / rel).read_bytes()
        except OSError:
            return b""

    def changes(self):
        for path in [self.root / CHANGES] + [self.root.parent / "Android/data" / a / "files" / CHANGES for a in APPS]:
            try:
                return self.read_json(path.read_text("utf-8"))
            except OSError:
                continue
        return {}

    def put(self, source, rel):
        path = self.root / rel
        part = Path(str(path) + PART)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, part)
            part.replace(path)
        except OSError as e:
            part.unlink(missing_ok=True)
            raise SyncError("phone_write", e)
        self.files[rel] = os.path.getsize(source)

    def get(self, rel, dest):
        try:
            shutil.copyfile(self.root / rel, dest)
        except OSError as e:
            raise SyncError("phone_read", e)

    def announce(self, rels):
        pass

    def free(self):
        return shutil.disk_usage(self.root).free
