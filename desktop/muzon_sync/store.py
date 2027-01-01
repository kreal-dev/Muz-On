"""Settings, history and backups of the app, in the folder the older scripts already used."""
import json
import os
import shutil
import sys
import threading
import time
from pathlib import Path


def data_dir() -> Path:
    if os.environ.get("MUZON_SYNC_DATA"):
        return Path(os.environ["MUZON_SYNC_DATA"])
    if sys.platform == "darwin":
        return Path.home() / "Library/Application Support/Muz On"
    if sys.platform == "win32":
        return Path(os.environ.get("APPDATA", Path.home())) / "Muz On"
    return Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")) / "muz-on"


DEFAULTS = {"language": "", "theme": "auto", "library": "", "music_root": "", "folders": [], "wifi": [], "last": "", "window": None}


class Store:
    def __init__(self):
        self.dir = data_dir()
        self.dir.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.settings = {**DEFAULTS, **self._read("settings.json", {})}

    def _read(self, name, default):
        try:
            return json.loads((self.dir / name).read_text("utf-8"))
        except (OSError, ValueError):
            return default

    def _write(self, name, value):
        tmp = self.dir / (name + ".tmp")
        tmp.write_text(json.dumps(value, ensure_ascii=False, indent=1), "utf-8")
        tmp.replace(self.dir / name)

    def set(self, **values):
        with self.lock:
            self.settings.update({k: v for k, v in values.items() if k in DEFAULTS})
            self._write("settings.json", self.settings)

    # Songs never offered for copying; one path under Music/ per line, "#" for notes.
    @property
    def exceptions_file(self):
        return self.dir / "sync-exceptions.txt"

    def exceptions(self):
        try:
            lines = self.exceptions_file.read_text("utf-8").splitlines()
        except OSError:
            return []
        return [s.strip().strip("/") for s in lines if s.strip() and not s.strip().startswith("#")]

    def set_exception(self, rel, on):
        from .library import key
        with self.lock:
            try:
                lines = self.exceptions_file.read_text("utf-8").splitlines()
            except OSError:
                lines = []
            lines = [s for s in lines if key(s.strip().strip("/")) != key(rel)]
            if on:
                lines.append(rel)
            self.exceptions_file.write_text("\n".join(lines) + "\n" if lines else "", "utf-8")

    def history(self):
        return self._read("history.json", [])

    def add_history(self, entry):
        with self.lock:
            self._write("history.json", ([entry] + self.history())[:100])

    def backup(self, files: dict) -> Path:
        """Keeps [files] (name -> bytes) of the last ten syncs."""
        root = self.dir / "backups"
        folder = root / time.strftime("%Y-%m-%d %H-%M-%S")
        folder.mkdir(parents=True, exist_ok=True)
        for name, data in files.items():
            if data:
                (folder / name).write_bytes(data)
        for old in sorted(p for p in root.iterdir() if p.is_dir())[:-10]:
            shutil.rmtree(old, ignore_errors=True)
        return folder
