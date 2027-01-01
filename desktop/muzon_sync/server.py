"""A server for the window alone: it listens on this computer only and answers only requests that
carry the key made at the start."""
import json
import mimetypes
import secrets
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from .errors import SyncError

WEB = Path(__file__).resolve().parent / "web"


def cover(path):
    """(type, bytes) of the picture in a song's tags."""
    import mutagen
    try:
        f = mutagen.File(path)
    except Exception:
        return None
    if f is None:
        return None
    if getattr(f, "pictures", None):
        return f.pictures[0].mime, f.pictures[0].data
    tags = f.tags or {}
    if "covr" in tags and tags["covr"]:
        data = bytes(tags["covr"][0])
        return ("image/png" if data[:4] == b"\x89PNG" else "image/jpeg"), data
    for name in tags:
        if str(name).startswith("APIC"):
            return tags[name].mime, tags[name].data
    return None


def reveal(path):
    command = {"darwin": ["open", "-R", path], "win32": ["explorer", "/select,", path]}.get(sys.platform, ["xdg-open", str(Path(path).parent)])
    subprocess.Popen(command)


class Server:
    def __init__(self, engine, pick=None):
        self.engine, self.pick = engine, pick
        self.alive = threading.Event()  # the page has loaded and asked for the state
        self.token = secrets.token_urlsafe(24)
        server = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def answer(self, status, body=b"", kind="application/json", cache=False):
                self.send_response(status)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "max-age=3600" if cache else "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Content-Security-Policy", "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'")
                self.end_headers()
                try:
                    self.wfile.write(body)
                except OSError:
                    pass

            def allowed(self, token):
                return self.headers.get("Host") == server.host and secrets.compare_digest(token or "", server.token)

            def do_GET(self):
                url = urlsplit(self.path)
                query = {k: v[0] for k, v in parse_qs(url.query).items()}
                if self.headers.get("Host") != server.host:
                    return self.answer(403)
                if url.path == "/art":
                    path = server.engine.paths.get(query.get("n", "")) if self.allowed(query.get("t")) else None
                    found = cover(path) if path else None
                    if not found or not found[0].startswith("image/") or "svg" in found[0]:
                        return self.answer(404)
                    return self.answer(200, found[1], found[0], cache=True)
                file = (WEB / (url.path.lstrip("/") or "index.html")).resolve()
                if WEB not in file.parents or not file.is_file():
                    return self.answer(404)
                kind = {".js": "text/javascript", ".ttf": "font/ttf"}.get(file.suffix) or mimetypes.guess_type(file.name)[0] or "application/octet-stream"
                self.answer(200, file.read_bytes(), kind + ("; charset=utf-8" if kind.startswith("text/") else ""))

            def do_POST(self):
                if not self.allowed(self.headers.get("X-Token")):
                    return self.answer(403)
                try:
                    size = int(self.headers.get("Content-Length") or 0)
                    args = json.loads(self.rfile.read(size) or b"{}")
                    result = server.call(self.path.rsplit("/", 1)[-1], args)
                    body = {"ok": True, "result": result}
                except SyncError as e:
                    body = {"ok": False, "error": e.code, "detail": e.detail}
                except Exception as e:
                    body = {"ok": False, "error": "unexpected", "detail": "%s: %s" % (type(e).__name__, e)}
                self.answer(200, json.dumps(body, ensure_ascii=False).encode())

        self.http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.http.daemon_threads = True
        self.host = "127.0.0.1:%d" % self.http.server_address[1]
        self.url = "http://%s/#%s" % (self.host, self.token)
        threading.Thread(target=self.http.serve_forever, daemon=True).start()

    def call(self, name, a):
        e = self.engine
        if name == "state":
            self.alive.set()
        calls = {
            "state": lambda: e.state(a.get("seen")),
            "compare": lambda: e.compare(a["device"]),
            "apply": lambda: e.apply(a["ids"]),
            "cancel": e.cancel,
            "hide": lambda: e.hide(a["id"], a["on"]),
            "connect": lambda: e.connect(a["address"]),
            "disconnect": lambda: e.disconnect(a["address"]),
            "pair": lambda: e.adb.pair(a["address"], a["code"]),
            "folder": lambda: e.add_folder(a["path"]),
            "forget": lambda: e.remove_folder(a["path"]),
            "pick": lambda: self.pick(a.get("what", "folder")) if self.pick else None,
            "settings": lambda: e.set_settings(**a),
            "history": e.store.history,
            "adb": e.adb.download,
            "reveal": lambda: reveal(e.paths[a["n"]]),
            "backups": lambda: reveal(str(e.store.dir / "backups")),
        }
        if name not in calls:
            raise SyncError("unexpected", name)
        return calls[name]()
