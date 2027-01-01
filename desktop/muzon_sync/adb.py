"""The adb program: finding it, downloading it from Google when asked, devices and Wi-Fi."""
import io
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request
import zipfile
from pathlib import Path

from .errors import SyncError

HIDE = {"creationflags": 0x08000000} if sys.platform == "win32" else {}
EXE = "adb.exe" if sys.platform == "win32" else "adb"


class Adb:
    def __init__(self, data_dir: Path):
        self.tools = data_dir / "platform-tools"
        self.path = self.find()

    def find(self):
        home = Path.home()
        places = [
            shutil.which("adb"),
            self.tools / EXE,
            "/opt/homebrew/bin/adb", "/usr/local/bin/adb", "/usr/bin/adb",
            home / "Library/Android/sdk/platform-tools/adb",
            home / "Android/Sdk/platform-tools/adb",
            Path(os.environ.get("LOCALAPPDATA", home)) / "Android/Sdk/platform-tools" / EXE,
        ]
        for var in ("ANDROID_HOME", "ANDROID_SDK_ROOT"):
            if os.environ.get(var):
                places.append(Path(os.environ[var]) / "platform-tools" / EXE)
        return next((str(p) for p in places if p and os.path.isfile(p)), None)

    def download(self):
        """Google's own platform-tools, into the app's folder."""
        system = {"darwin": "darwin", "win32": "windows"}.get(sys.platform, "linux")
        url = "https://dl.google.com/android/repository/platform-tools-latest-%s.zip" % system
        try:
            with urllib.request.urlopen(url, timeout=60) as r:
                archive = zipfile.ZipFile(io.BytesIO(r.read()))
        except (OSError, zipfile.BadZipFile) as e:
            raise SyncError("adb_download", e)
        root = self.tools.parent.resolve()
        for info in archive.infolist():
            target = (root / info.filename).resolve()
            if info.is_dir() or self.tools.resolve() not in target.parents:
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(archive.read(info))
            if info.external_attr >> 16 & 0o111:
                target.chmod(0o755)
        self.path = self.find()

    def run(self, *args, timeout=30, binary=False, check=True):
        if not self.path:
            raise SyncError("no_adb")
        try:
            r = subprocess.run([self.path, *args], capture_output=True, timeout=timeout, stdin=subprocess.DEVNULL, **HIDE)
        except subprocess.TimeoutExpired:
            raise SyncError("phone_timeout")
        except OSError as e:
            raise SyncError("no_adb", e)
        err = r.stderr.decode("utf-8", "replace")
        if check and r.returncode:
            text = err or r.stdout.decode("utf-8", "replace")
            if re.search(r"device .*(not found|offline)|no devices|unauthorized|closed", text):
                raise SyncError("phone_lost", text)
            raise SyncError("adb", text)
        return r.stdout if binary else r.stdout.decode("utf-8", "replace")

    def send(self, serial, source, dest, size_now, progress, stopped):
        """Pushes a file, telling [progress] how many bytes are there and ending early when [stopped]."""
        command = [self.path, "-s", serial, "push", "-Z", str(source), dest]  # songs are compressed already
        p = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, **HIDE)
        last, moved = 0, time.time()
        try:
            while True:
                try:
                    out = p.communicate(timeout=1)[0].decode("utf-8", "replace")
                    break
                except subprocess.TimeoutExpired:
                    pass
                if stopped():
                    raise SyncError("stopped")
                now = size_now()
                if now > last:
                    last, moved = now, time.time()
                    progress(now)
                elif time.time() - moved > 60:
                    raise SyncError("phone_timeout")
        finally:
            if p.poll() is None:
                p.kill()
                p.communicate()
        if p.returncode:
            raise SyncError("phone_lost" if re.search(r"not found|offline|closed|no devices", out) else "phone_write", out)

    def devices(self):
        out = []
        for line in self.run("devices", "-l", timeout=15).splitlines()[1:]:
            m = re.match(r"(\S.*?)\s+(device|offline|unauthorized|no permissions|authorizing|connecting|recovery|sideload)\b(.*)", line)
            if not m:
                continue
            serial, state, rest = m.groups()
            model = re.search(r"model:(\S+)", rest)
            wifi = bool(re.search(r":\d+$", serial)) or "._adb" in serial
            out.append({"id": serial, "state": state, "wifi": wifi and not serial.startswith("emulator"),
                        "name": model.group(1).replace("_", " ") if model else serial})
        return out

    def nearby(self):
        """Phones on this network that announce wireless debugging: [(name, address)]."""
        out = []
        for line in self.run("mdns", "services", timeout=10, check=False).splitlines():
            m = re.match(r"(\S+)\s+_adb(?:-tls-connect)?\._tcp\.?\s+([\d.]+:\d+)", line)
            if m:
                out.append({"name": m.group(1), "address": m.group(2)})
        return out

    def connect(self, address):
        address = address.strip()
        if not re.fullmatch(r"[\w.\-]+(:\d{1,5})?", address) or address.startswith("-"):
            raise SyncError("bad_address", address)
        if ":" not in address:
            address += ":5555"
        text = self.run("connect", address, timeout=20, check=False)
        if "connected to" not in text:
            raise SyncError("wifi_connect", text)
        return address

    def pair(self, address, code):
        address, code = address.strip(), re.sub(r"\D", "", code)
        if not re.fullmatch(r"[\w.\-]+:\d{1,5}", address) or address.startswith("-") or len(code) != 6:
            raise SyncError("bad_pair", address)
        text = self.run("pair", address, code, timeout=30, check=False)
        if "uccessfully paired" not in text:
            raise SyncError("wifi_pair", text)
