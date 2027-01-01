"""What the interface talks to: devices, comparing, applying. Long work runs on one thread at a time."""
import hashlib
import os
import sys
import tempfile
import threading
import time
import traceback
from pathlib import Path

from . import library, plan
from .adb import Adb
from .computer import Computer
from .errors import SyncError
from .library import key, safe_name
from .phone import APPLIED, LIBRARY_DIRS, LIBRARY_NAMES, ORDER, AdbTarget, FolderTarget
from .store import Store

LIBRARY = "library"  # the one item that carries hearts and playlists to the phone


class Cancelled(Exception):
    pass


class Engine:
    def __init__(self):
        self.store = Store()
        self.adb = Adb(self.store.dir)
        self.computer = Computer(self.store)
        self.devices, self.nearby, self.infos = [], [], {}
        self.adb_error = ""
        self.device, self.target, self.plan, self.paths = None, None, None, {}
        self.base_raw = b""
        self.job = None  # {"kind", "step", "done", "total", "bytes", "allBytes", "name", "error", "detail", "result"}
        self.stop = threading.Event()
        self.lock = threading.RLock()
        self.version = 0
        self.closing = False

    # ---- Devices

    def watch(self):
        threading.Thread(target=self._watch, daemon=True).start()

    def _watch(self):
        for address in self.store.settings["wifi"][:3]:
            try:
                self.adb.connect(address)
            except SyncError:
                pass
        turn = 0
        while not self.closing:
            try:
                self.devices = self._devices()
                self.adb_error = ""
                if turn % 4 == 0:
                    here = {d["id"] for d in self.devices}
                    self.nearby = [n for n in self.adb.nearby() if n["address"] not in here and not any(n["name"] in i for i in here)]
            except SyncError as e:
                self.devices, self.nearby, self.adb_error = [], [], e.code
            turn += 1
            time.sleep(2)

    def _devices(self):
        found = self.adb.devices()
        online = {d["id"] for d in found if d["state"] == "device"}
        for gone in set(self.infos) - online:
            self.infos.pop(gone, None)
        for d in found:
            if d["id"] in online and d["id"] not in self.infos:
                try:
                    self.infos[d["id"]] = AdbTarget(self.adb, d["id"]).info()
                except SyncError:
                    continue
            d.update(self.infos.get(d["id"], {}))
        return found

    def folders(self):
        out = []
        for path in self.store.settings["folders"]:
            d = {"id": "folder:" + path, "folder": path, "name": os.path.basename(path.rstrip("/\\")) or path, "wifi": False, "state": "offline"}
            try:
                d.update(FolderTarget(path).info(), state="device")
            except (SyncError, OSError):
                pass
            out.append(d)
        return out

    def connect(self, address):
        address = self.adb.connect(address)
        self.store.set(wifi=[address] + [a for a in self.store.settings["wifi"] if a != address][:5])
        return address

    def disconnect(self, address):
        self.store.set(wifi=[a for a in self.store.settings["wifi"] if a != address])
        self.adb.run("disconnect", address, check=False)

    def add_folder(self, path):
        path = os.path.abspath(os.path.expanduser(path.strip()))
        if not path or not os.path.isdir(path):
            raise SyncError("no_folder", path)
        root = os.path.realpath(FolderTarget(path).root)
        if root == os.path.realpath(self.computer.music_root):
            raise SyncError("same_folder", path)
        self.store.set(folders=[path] + [f for f in self.store.settings["folders"] if f != path])
        return "folder:" + path

    def remove_folder(self, path):
        self.store.set(folders=[f for f in self.store.settings["folders"] if f != path])

    def set_settings(self, **values):
        if self.busy:
            raise SyncError("busy")
        self.store.set(**values)
        if {"library", "music_root"} & set(values):
            self.computer = Computer(self.store)
            self.plan = None
            self.version += 1

    # ---- Work in the background

    @property
    def busy(self):
        return bool(self.job and self.job["result"] is None)

    def start(self, kind, work, *args):
        with self.lock:
            if self.busy:
                raise SyncError("busy")
            self.stop.clear()
            self.job = {"kind": kind, "step": "", "done": 0, "total": 0, "bytes": 0, "allBytes": 0, "name": "", "error": "", "detail": "", "result": None}
        threading.Thread(target=self._work, args=(work, args), daemon=True).start()

    def _work(self, work, args):
        job = self.job
        result = "failed"
        try:
            work(*args)
            result = "done"
        except Cancelled:
            result = "cancelled"
        except SyncError as e:
            job["error"], job["detail"] = e.code, e.detail
        except Exception as e:
            traceback.print_exc()
            job["error"], job["detail"] = "unexpected", "%s: %s" % (type(e).__name__, e)
        self.version += 1
        job["result"] = result

    def step(self, name, total=0, size=0):
        if self.stop.is_set():
            raise Cancelled
        self.job.update(step=name, done=0, total=total, bytes=0, allBytes=size, name="")

    # ---- Comparing

    def compare(self, device):
        self.start("compare", self._compare, device)

    def _open(self, device):
        if device.startswith("folder:"):
            return FolderTarget(device[7:])
        target = AdbTarget(self.adb, device)
        target.app = (self.infos.get(device) or target.info()).get("app")
        return target

    def _phone_library(self, target):
        """The library as the phone has it: its copy from the last sync."""
        kinds = [self.computer.kind] if self.computer.kind else []
        for kind in kinds:
            folder = LIBRARY_DIRS[kind]
            raw = target.read(folder + "/" + LIBRARY_NAMES[kind])
            if not raw:
                continue
            try:
                lib = self.computer.parse(raw)
            except Exception:
                continue  # a broken copy counts as none: this sync replaces it
            library.apply_order(lib, target.read_text(folder + "/" + ORDER))
            return raw, lib, target.read_text(folder + "/" + APPLIED).splitlines()
        return b"", None, []

    def _compare(self, device):
        self.plan = None
        self.step("library")
        raw = self.computer.load()
        self.step("phone")
        target = self._open(device)
        target.scan()
        self.step("phone_library")
        self.base_raw, base, self.applied = self._phone_library(target)
        self.changes = target.changes() if self.computer.kind else {}
        self.step("compare")
        disk = self.computer.disk()
        p = plan.build(self.computer, disk, target, base, self.changes, self.applied, self.store.exceptions())
        items = p["items"]
        brings = [i for i in items if i["dir"] == "phone" and i["kind"] != "song"]
        stale = bool(self.computer.kind) and hashlib.sha1(raw).digest() != hashlib.sha1(self.base_raw).digest()
        matters = p["first"] or brings or p["edited"] or p["added"] or p["removed"]
        p["library"] = {"differs": stale, "matters": bool(matters), "on": stale} if self.computer.kind else None
        p["free"] = target.free()
        p["time"] = time.time()
        self.paths = {}
        for n, item in enumerate(items):
            if item.get("path"):
                self.paths[str(n)] = item.pop("path")
                item["art"] = str(n)
        self.by_id = {i["id"]: i for i in items}
        self.device, self.target, self.plan = device, target, p
        if self.stop.is_set():
            raise Cancelled
        self.store.set(last=device)

    def hide(self, item_id, on):
        if self.busy:
            raise SyncError("busy")
        item = self.by_id[item_id]
        self.store.set_exception(item["rel"], on)
        item["group"], item["on"] = ("hidden", False) if on else ("twin" if item.get("twin") else "new", item["dir"] == "phone" and not item.get("twin"))
        self.version += 1

    # ---- Applying

    def apply(self, ids):
        if not self.plan:
            raise SyncError("no_plan")
        self.start("apply", self._apply, set(ids))

    def _apply(self, ids):
        computer, target = self.computer, self.target
        chosen = [i for i in self.plan["items"] if i["id"] in ids and not i.get("locked")]
        pick = lambda kind, way: [i for i in chosen if i["kind"] == kind and i["dir"] == way]
        to_phone, to_computer = pick("song", "phone"), pick("song", "computer")
        new_hearts, new_lists = pick("heart", "computer"), pick("playlist", "computer")
        send_library = bool(computer.kind) and (LIBRARY in ids or bool(new_hearts or new_lists))
        done = {"songsToPhone": 0, "songsToComputer": 0, "hearts": 0, "playlists": 0, "library": False}
        failed, notes = [], []
        finished = False
        try:
            self.step("check")
            need = sum(i["size"] for i in to_phone)
            free = target.free()
            if free is not None and need + 50_000_000 > free:
                raise SyncError("phone_full", need - free)
            if computer.kind and (send_library or to_computer):
                self.store.backup({"computer-" + LIBRARY_NAMES[computer.kind]: computer.raw(), "phone-" + LIBRARY_NAMES[computer.kind]: self.base_raw})
            with tempfile.TemporaryDirectory(prefix="muzon-") as tmp:
                if to_computer:
                    self._to_computer(to_computer, tmp, done, failed, notes)
                applied = []
                if new_hearts or new_lists:
                    applied = self._to_library(new_hearts, new_lists, tmp, done, failed, notes)
                if to_phone:
                    self._to_phone(to_phone, done, failed)
                if send_library:
                    self._send_library(applied, tmp)
                    done["library"] = True
            finished = True
        finally:
            if finished or any(done.values()):
                name = (self.infos.get(self.device) or {}).get("name") or os.path.basename(self.device)
                self.report = {"time": time.time(), "device": name, "done": done, "failed": failed[:200], "notes": notes, "complete": finished,
                               "songs": [{"title": i["title"], "artist": i["artist"], "dir": i["dir"]} for i in to_phone + to_computer if i.get("copied")][:500],
                               "hearts": [{"title": i["title"], "artist": i["artist"], "heart": i["heart"]} for i in new_hearts if i.get("copied")][:500]}
                self.store.add_history(self.report)
                self.job["report"] = self.report
            self.plan = None

    def _copy(self, items, work, failed):
        size = self.job["allBytes"]
        for n, item in enumerate(items):
            if self.stop.is_set():
                raise Cancelled
            self.job.update(done=n, name=" — ".join(filter(None, [item["artist"] if item.get("album") else "", item["title"]])))
            before = self.job["bytes"]
            self.target.progress = lambda got: self.job.update(bytes=min(size, before + got))
            self.target.stopped = self.stop.is_set
            try:
                work(item)
                item["copied"] = True
            except SyncError as e:
                if e.code == "stopped":
                    raise Cancelled
                if e.code in ("phone_lost", "phone_timeout"):
                    raise
                failed.append({"title": item["title"], "code": e.code, "detail": e.detail})
            self.job["bytes"] = min(size, before + item["size"])
        self.job["done"] = len(items)

    def _to_phone(self, items, done, failed):
        target, sent = self.target, []
        self.step("to_phone", len(items), sum(i["size"] for i in items))

        def send(item):
            source = Path(self.paths[item["art"]])
            if not source.is_file():
                raise SyncError("no_file", source)
            rel = item.get("to") or target.place(item["rel"])
            target.put(source, rel)
            sent.append(rel)
            done["songsToPhone"] += 1
            words = source.with_suffix(".lrc")
            if words.is_file():
                target.put(words, rel.rsplit(".", 1)[0] + ".lrc")

        try:
            self._copy(items, send, failed)
        finally:
            # Whatever did arrive must show on the phone, also after a stop.
            try:
                target.announce(sent)
            except SyncError:
                pass

    def _to_computer(self, items, tmp, done, failed, notes):
        root, got = self.computer.music_root, []
        self.step("to_computer", len(items), sum(i["size"] for i in items))

        def fetch(item):
            parts = item["rel"].split("/")
            if sys.platform == "win32":
                parts = [safe_name(s).rstrip(". ") or "_" for s in parts]
            dest = root.joinpath(*parts)
            if root.resolve() not in dest.resolve().parents:
                raise SyncError("computer_write", dest)
            if dest.exists():
                raise SyncError("exists", dest)
            part = dest.with_name(dest.name + ".muzon-part")
            try:
                dest.parent.mkdir(parents=True, exist_ok=True)
                self.target.get(item["rel"], part)
                if part.stat().st_size != item["size"]:
                    raise SyncError("phone_read", item["rel"])
                part.replace(dest)
            except OSError as e:
                raise SyncError("computer_write", e)
            finally:
                part.unlink(missing_ok=True)
            got.append(dest)
            done["songsToComputer"] += 1

        self._copy(items, fetch, failed)
        if got and self.computer.can_apply:
            self.step("add_songs")
            try:
                self.computer.add_songs(got, tmp)
                want = {key(self.computer.rel(str(p))) for p in got}
                self.computer.wait(lambda lib: want <= {key(self.computer.rel(t.path)) for t in lib.tracks.values() if t.path}, 30, self.stop.is_set)
            except SyncError as e:
                notes.append({"code": "not_added", "detail": e.detail or e.code})

    def _to_library(self, hearts, lists, tmp, done, failed, notes):
        """Hearts and playlists from the phone into Music; then waits until its database has them."""
        self.step("to_library", len(hearts) + len(lists))
        applied = self.computer.apply({"version": 1, "favourites": [i["change"] for i in hearts], "playlists": [i["change"] for i in lists]}, tmp)
        arrived = {line.split()[0].upper() for line in applied}
        for i in lists:
            if i["change"]["id"].upper() in arrived:
                done["playlists"] += 1
            else:
                failed.append({"title": i["title"], "code": "not_applied", "detail": ""})
        self.step("wait_library")
        made = {line.split()[1].upper() for line in applied if len(line.split()) == 3}
        # Without waiting, the phone would get the library from before the changes.
        fresh = self.computer.wait(
            lambda lib: made <= set(lib.playlists) and all(i["track"] in lib.tracks and lib.tracks[i["track"]].loved == i["heart"] for i in hearts),
            cancelled=self.stop.is_set)
        lib = self.computer.parse(self.computer.raw())
        for i in hearts:
            t = lib.tracks.get(i["track"])
            if t and t.loved == i["heart"]:
                i["copied"] = True
                done["hearts"] += 1
            else:
                failed.append({"title": i["title"], "code": "not_applied", "detail": ""})
        if not fresh:
            notes.append({"code": "library_late", "detail": ""})
        return applied

    def _send_library(self, applied, tmp):
        self.step("send_library")
        computer, target = self.computer, self.target
        target.progress, target.stopped = lambda size: None, lambda: False
        folder = LIBRARY_DIRS[computer.kind] + "/"
        order = computer.read_order()
        copy = Path(tmp) / "library"
        copy.write_bytes(computer.raw())
        computer.parse(copy.read_bytes())  # never sends a file caught half-written
        target.put(copy, folder + LIBRARY_NAMES[computer.kind])
        if order.strip():
            copy.write_text(order, "utf-8", newline="\n")
            target.put(copy, folder + ORDER)
        # Last, so the phone never reads it before the library that shows it. What an earlier sync
        # applied stays listed while the app has not taken note of it.
        waiting = {(str(c.get("id")).upper(), str(c.get("rev"))) for c in self.changes.get("playlists", [])}
        now = {line.split()[0].upper() for line in applied}
        kept = [s for s in self.applied if len(s.split()) > 1 and (s.split()[0].upper(), s.split()[-1]) in waiting and s.split()[0].upper() not in now]
        copy.write_text("".join(s.strip() + "\n" for s in kept + applied), "utf-8", newline="\n")
        target.put(copy, folder + APPLIED)

    # ---- For the interface

    def cancel(self):
        self.stop.set()

    def state(self, seen):
        out = {"devices": self.devices + self.folders(), "nearby": self.nearby, "adb": self.adb_error or ("" if self.adb.path else "no_adb"),
               "computer": self.computer.info(), "job": self.job, "version": self.version, "device": self.device if self.plan else None,
               "settings": {k: v for k, v in self.store.settings.items() if k not in ("window",)}}
        if seen != self.version:
            out["plan"] = self.plan and {**self.plan, "items": [{k: v for k, v in i.items() if k != "change"} for i in self.plan["items"]]}
        return out
