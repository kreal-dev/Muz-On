"""The engine against a made-up library: an iTunes XML on the "computer", a folder as the phone."""
import json
import plistlib
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from muzon_sync import computer as computer_module  # noqa: E402
from muzon_sync.engine import LIBRARY, Engine  # noqa: E402
from muzon_sync.errors import SyncError  # noqa: E402
from muzon_sync.library import key, parse_xml  # noqa: E402
from muzon_sync.matcher import Twins  # noqa: E402
from muzon_sync.phone import AdbTarget, FolderTarget  # noqa: E402
from muzon_sync.plan import merge  # noqa: E402
from muzon_sync.server import Server  # noqa: E402

A, B, C, LIST = "A" * 16, "B" * 16, "C" * 16, "D" * 16


def xml(root, songs, lists=()):
    numbers = {pid: n for n, pid in enumerate(songs, 1)}
    return plistlib.dumps({
        "Music Folder": root.as_uri() + "/",
        "Tracks": {str(numbers[p]): {"Track ID": numbers[p], "Persistent ID": p, "Name": name, "Artist": "Band", "Loved": loved,
                                     "Location": (root / rel).as_uri()} for p, (name, rel, loved) in songs.items()},
        "Playlists": [{"Playlist Persistent ID": p, "Name": name, "Playlist Items": [{"Track ID": numbers[i]} for i in items]} for p, name, items in lists],
    })


@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.setenv("MUZON_SYNC_DATA", str(tmp_path / "data"))
    music, phone = tmp_path / "mac/Music", tmp_path / "phone/Music"
    for root in (music, phone):
        (root / "Band").mkdir(parents=True)
    (phone / "iTunes").mkdir()

    class World:
        pass
    w = World()
    w.music, w.phone, w.xml = music, phone, tmp_path / "Library.xml"

    def write(songs, lists=()):
        w.xml.write_bytes(xml(music, songs, lists))
    w.write = write

    def engine():
        e = Engine()
        e.store.set(library=str(w.xml), music_root=str(music))
        e.computer = computer_module.Computer(e.store)
        return e
    w.engine = engine
    return w


def run(e):
    end = time.time() + 20
    while e.busy and time.time() < end:
        time.sleep(.01)
    assert e.job["result"] == "done", e.job
    return e.plan


def compare(e, w):
    e.compare("folder:" + str(w.phone))
    return run(e)


def ids(p, **want):
    return [i["id"] for i in p["items"] if all(i.get(k) == v for k, v in want.items())]


def test_merge_keeps_both_edits():
    assert merge(["a", "b", "c"], ["a", "c", "m"], ["c", "a", "b", "p"]) == ["c", "a", "p", "m"]


def test_key_ignores_spelling():
    assert key("Йога /Ёж.mp3") == key("Йога/ёж.mp3")
    assert key("a/What?.mp3") == key("a/What_.mp3")


def test_twins():
    t = Twins(["Juice/FLAC/Goodbye & Good Riddance [2018]/05 Lean Wit Me.flac", "Juice/FLAC/Goodbye & Good Riddance [2018]/04 Lucid Dreams (Remix).flac", "Juice/Unreleased/Time.mp3"])
    assert t.find("Juice/MP3/(2018) Goodbye & Good Riddance/04 - Lean Wit' Me.mp3").endswith("05 Lean Wit Me.flac")
    assert t.find("Juice/Unreleased/Time (v2).mp3") is None
    assert t.find("Other/MP3/(2018) Goodbye & Good Riddance/04 - Lean Wit' Me.mp3") is None


def test_whole_round(world):
    w = world
    for name in ("one.mp3", "two.mp3", "йод.mp3"):
        (w.music / "Band" / name).write_bytes(name.encode() * 50)
    (w.music / "Band/two.lrc").write_text("[00:01.00]la")
    (w.phone / "Band/one.mp3").write_bytes((w.music / "Band/one.mp3").read_bytes())
    (w.phone / "Band/mine.mp3").write_bytes(b"phone")
    w.write({A: ("One", "Band/one.mp3", False)})
    (w.phone / "iTunes/iTunes Music Library.xml").write_bytes(w.xml.read_bytes())
    w.write({A: ("One", "Band/one.mp3", True), B: ("Two", "Band/two.mp3", False), C: ("Iod", "Band/йод.mp3", False)}, [(LIST, "Mix", [A, B])])
    e = w.engine()
    p = compare(e, w)
    assert len(ids(p, kind="song", dir="phone", group="new", on=True)) == 2
    assert ids(p, kind="heart", dir="phone") == ["heart>" + A]
    assert ids(p, kind="playlist", dir="phone", what="new") == ["list>" + LIST]
    only = ids(p, kind="song", dir="computer")
    assert len(only) == 1 and not ids(p, dir="computer", on=True)
    e.apply([i["id"] for i in p["items"] if i.get("on")] + only + [LIBRARY])
    run(e)
    assert e.job["report"]["done"] == {"songsToPhone": 2, "songsToComputer": 1, "hearts": 0, "playlists": 0, "library": True}
    assert (w.phone / "Band/two.lrc").exists() and (w.music / "Band/mine.mp3").read_bytes() == b"phone"
    assert (w.phone / "iTunes/iTunes Music Library.xml").read_bytes() == w.xml.read_bytes()
    assert not list(w.phone.rglob("*.muzon-part")) and len(e.store.history()) == 1
    again = compare(e, w)
    assert again["items"] == [] and not again["library"]["differs"]


def phone_state(w, base_songs, base_lists, changes, applied=""):
    w.write(base_songs, base_lists)
    (w.phone / "iTunes/iTunes Music Library.xml").write_bytes(w.xml.read_bytes())
    (w.phone / "iTunes/muzon-applied.txt").write_text(applied)
    (w.phone / "library-changes.json").write_text(json.dumps(changes))


def test_phone_changes(world, monkeypatch):
    w = world
    monkeypatch.setattr(computer_module.Computer, "can_apply", property(lambda s: True))
    monkeypatch.setattr(computer_module.Computer, "can_heart", property(lambda s: True))
    songs = {p: (p[0], "Band/%s.mp3" % p[0], False) for p in (A, B, C)}
    for p in songs:
        (w.music / songs[p][1]).write_bytes(b"x")
        (w.phone / songs[p][1]).write_bytes(b"x")
    change = {"id": LIST, "rev": "r1", "name": "Mix", "tracks": [B, A]}
    phone_state(w, songs, [(LIST, "Mix", [A, B])], {"favourites": [{"id": A, "on": True}], "playlists": [change, {"id": "own-1", "rev": "r2", "new": True, "name": "Mine", "tracks": [C]}]}, "own-1 %s r2\n" % ("E" * 16))
    w.write(songs, [(LIST, "Mix", [A, B, C])])  # meanwhile a song was added on the computer
    e = w.engine()
    p = compare(e, w)
    assert ids(p, dir="computer", on=True) == ["heart<" + A, "list<" + LIST]  # own-1 was applied before
    assert e.by_id["list<" + LIST]["change"]["tracks"] == [B, A, C] and e.by_id["list<" + LIST]["both"]

    def apply(self, changes, tmp):
        assert changes["favourites"] == [{"id": A, "on": True}]
        w.write({**songs, A: ("A", "Band/A.mp3", True)}, [(LIST, "Mix", changes["playlists"][0]["tracks"])])
        return [LIST + " r1"]
    monkeypatch.setattr(computer_module.Computer, "apply", apply)
    e.apply(["heart<" + A, "list<" + LIST])
    run(e)
    assert e.job["report"]["done"]["hearts"] == 1 and e.job["report"]["done"]["playlists"] == 1 and not e.job["report"]["failed"]
    lines = (w.phone / "iTunes/muzon-applied.txt").read_text().splitlines()
    assert lines == ["own-1 %s r2" % ("E" * 16), LIST + " r1"]
    # The app was not opened yet, its list of changes is the old one: nothing is offered twice.
    assert compare(e, w)["items"] == []


def test_read_only_library_keeps_phone_changes(world):
    w = world
    (w.music / "Band/A.mp3").write_bytes(b"x")
    (w.phone / "Band/A.mp3").write_bytes(b"x")
    phone_state(w, {A: ("A", "Band/A.mp3", False)}, [], {"favourites": [{"id": A, "on": True}]})
    e = w.engine()
    if sys.platform == "win32":
        pytest.skip("iTunes is there")
    p = compare(e, w)
    assert p["items"][0]["locked"] and not p["items"][0]["on"]


def test_hide_and_changed(world):
    w = world
    (w.music / "Band/A.mp3").write_bytes(b"longer")
    (w.music / "Band/B.mp3").write_bytes(b"x")
    (w.phone / "Band/A.mp3").write_bytes(b"x")
    w.write({A: ("A", "Band/A.mp3", False), B: ("B", "Band/B.mp3", False)})
    e = w.engine()
    p = compare(e, w)
    assert ids(p, group="changed", on=False) == ["song>band/a.mp3"]
    e.hide("song>band/b.mp3", True)
    assert ids(compare(e, w), group="hidden") == ["song>band/b.mp3"]
    e.hide("song>band/b.mp3", False)
    assert ids(compare(e, w), group="new", on=True) == ["song>band/b.mp3"]


def test_stop_and_failures(world, monkeypatch):
    w = world
    songs = {}
    for n in range(5):
        pid = "%016X" % (n + 1)
        songs[pid] = ("S%d" % n, "Band/%d.mp3" % n, False)
        (w.music / songs[pid][1]).write_bytes(b"x")
    w.write(songs)
    e = w.engine()
    p = compare(e, w)
    put = FolderTarget.put

    def flaky(self, source, rel):
        if rel.endswith("1.mp3"):
            raise SyncError("phone_write", "no")
        if rel.endswith("3.mp3"):
            e.cancel()
        put(self, source, rel)
    monkeypatch.setattr(FolderTarget, "put", flaky)
    e.apply(ids(p, on=True) + [LIBRARY])
    while e.busy:
        time.sleep(.01)
    assert e.job["result"] == "cancelled" and not (w.phone / "iTunes/iTunes Music Library.xml").exists()
    r = e.job["report"]
    assert r["done"]["songsToPhone"] == 3 and [f["title"] for f in r["failed"]] == ["S1"] and not r["complete"]
    assert len(ids(compare(e, w), group="new")) == 2


def test_folders_only(world):
    w = world
    (w.music / "Band/A.mp3").write_bytes(b"x")
    (w.phone / "Band/B.mp3").write_bytes(b"x")
    e = w.engine()
    e.set_settings(library="none")
    p = compare(e, w)
    assert ids(p, dir="phone", on=True) == ["song>band/a.mp3"] and ids(p, dir="computer") == ["song<band/b.mp3"] and p["library"] is None


def test_place_uses_folders_that_are_there():
    t = AdbTarget(None, "x")
    t._list = lambda: [("Кишлак /Ёлка/a.mp3", 1)]
    t.scan()
    assert t.place("Кишлак/Ёлка/b?.mp3") == "Кишлак /Ёлка/b_.mp3"


def test_server_needs_the_key(world):
    s = Server(world.engine())
    base = s.url.split("#")[0]

    def post(**headers):
        return urllib.request.urlopen(urllib.request.Request(base + "api/history", b"{}", headers), timeout=5)
    assert json.load(post(**{"X-Token": s.token})) == {"ok": True, "result": []}
    for headers in ({}, {"X-Token": "no"}, {"X-Token": s.token, "Host": "evil.example"}):
        with pytest.raises(urllib.error.HTTPError) as x:
            post(**headers)
        assert x.value.code == 403
    for path in ("../engine.py", "%2e%2e/engine.py"):
        with pytest.raises(urllib.error.HTTPError):
            urllib.request.urlopen(base + path, timeout=5)


def test_xml_windows_paths():
    lib = parse_xml(plistlib.dumps({"Tracks": {"1": {"Track ID": 1, "Persistent ID": A, "Name": "x", "Location": "file://localhost/D:/Music/%D0%B9.mp3"}}}))
    assert lib.tracks[A].path == "D:/Music/й.mp3"


def test_library_from_another_computer(world):
    """An iTunes library from Windows opened on Linux or the Mac: the songs are found by the end of the path."""
    w = world
    for rel in ("Band/Album/01 Intro.mp3", "Band/Other/01 Intro.mp3", "Band/Album/02 Song.mp3"):
        (w.music / rel).parent.mkdir(parents=True, exist_ok=True)
        (w.music / rel).write_bytes(rel.encode())
    songs = {A: "D:/iTunes/Music/Band/Album/01 Intro.mp3", B: "D:/iTunes/Music/band/album/02 Song.mp3", C: "D:/iTunes/Music/Gone/01 Intro.mp3"}
    w.xml.write_bytes(plistlib.dumps({"Music Folder": "file://localhost/D:/iTunes/", "Tracks": {
        str(n): {"Track ID": n, "Persistent ID": p, "Name": p[0], "Location": "file://localhost/" + path.replace(" ", "%20")} for n, (p, path) in enumerate(songs.items(), 1)}}))
    e = w.engine()
    p = compare(e, w)
    assert sorted(i["rel"] for i in p["items"]) == ["Band/Album/01 Intro.mp3", "Band/Album/02 Song.mp3"] and p["missing"] == 1
    e.apply(ids(p, on=True) + [LIBRARY])
    run(e)
    assert (w.phone / "Band/Album/01 Intro.mp3").read_bytes() == b"Band/Album/01 Intro.mp3"
