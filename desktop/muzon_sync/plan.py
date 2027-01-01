"""What differs between the computer and the phone, and which way each difference should go.

Three states are compared, not two: the library as it was at the last sync (the copy on the phone),
the library on the computer now, and the changes made on the phone since. So a heart taken off on the
Mac is told from one that was set on the phone."""
import os

from .library import Library, is_audio, key
from .matcher import Twins


def merge(base, ours, theirs):
    """The phone's list [theirs] with what the computer added to and took from [base] since."""
    was, now, have = set(base), set(ours), set(theirs)
    return [x for x in theirs if x not in was or x in now] + [x for x in ours if x not in was and x not in have]


def _song(track, rel, **more):
    return {"title": track.title or os.path.basename(rel), "artist": track.artist, "album": track.album, "rel": rel, **more}


def _file(rel, **more):
    parts = rel.split("/")
    return {"title": parts[-1].rsplit(".", 1)[0], "artist": " / ".join(parts[:-1][-2:]), "album": "", "rel": rel, **more}


def songs(computer, disk, phone_files, base, skipped):
    """Song files to copy, each with a [group]: new, changed, twin (the other side has the song in
    another format), removed (taken out of the computer's library), hidden."""
    lib = computer.library
    wanted = {}  # key -> (rel, full path, track)
    for t in lib.tracks.values():
        if t.path:
            rel = computer.rel(t.path)
            wanted.setdefault(key(rel), (rel, t.path, t))
    here = {key(r): r for r in disk}
    if not computer.kind:
        for k, r in here.items():
            wanted[k] = (r, str(computer.music_root / r), None)
    there = {key(r): r for r in phone_files if is_audio(r)}
    skipped = [key(s) for s in skipped]
    hidden = lambda k: any(k == s or k.startswith(s + "/") for s in skipped)

    items, missing = [], 0
    phone_twins = Twins([r for k, r in there.items() if k not in wanted])
    for k, (rel, path, t) in wanted.items():
        try:
            size = os.path.getsize(path)
        except OSError:
            missing += k not in there
            continue
        make = lambda **m: {"kind": "song", "dir": "phone", "path": path, "size": size, **(_song(t, rel) if t else _file(rel)), **m}
        if k in there:
            if phone_files[there[k]] != size:
                items.append(make(id="song>" + k, group="hidden" if hidden(k) else "changed", on=False, to=there[k]))
        elif hidden(k):
            items.append(make(id="song>" + k, group="hidden", on=False))
        else:
            twin = phone_twins.find(rel, t.title if t else "")
            items.append(make(id="song>" + k, group="twin" if twin else "new", on=not twin, twin=twin))

    was = {key(computer.rel(t.path)): t for t in base.tracks.values() if t.path} if base else {}
    only = {k: r for k, r in there.items() if k not in here and k not in wanted}
    # A computer file that the phone has as well is no twin of a third one.
    twins = Twins([r for k, r in here.items() if k not in there]) if only else None
    for k, rel in only.items():
        twin = twins.find(rel)
        group = "hidden" if hidden(k) else "removed" if k in was else "twin" if twin else "new"
        about = _song(was[k], rel) if k in was else _file(rel)
        items.append({"kind": "song", "dir": "computer", "id": "song<" + k, "group": group, "on": False, "twin": twin, "size": phone_files[rel], **about})
    return items, missing


def _ids(items):
    return [x if x.startswith("path:") else x.upper() for x in items]


def hearts(computer, base, changes):
    """Hearts to bring to the phone (they travel with the library) and hearts set on the phone."""
    lib, out = computer.library, []
    if base:
        for t in lib.tracks.values():
            old = base.tracks.get(t.id)
            if (old.loved if old else False) != t.loved:
                out.append({"kind": "heart", "dir": "phone", "id": "heart>" + t.id, "heart": t.loved, **_about(computer, t)})
    by_path = None
    for f in changes.get("favourites", []):
        pid, value = str(f.get("id", "")).upper(), bool(f.get("on"))
        t = lib.tracks.get(pid)
        if not t and f.get("path"):
            if by_path is None:
                by_path = {key(computer.rel(x.path)): x for x in lib.tracks.values() if x.path}
            t = by_path.get(key(f["path"]))
        if t:
            # The phone's copy of the library already says so: this was settled at an earlier sync,
            # and the app has not been opened since to forget it.
            old = base.tracks.get(t.id) if base else None
            if t.loved == value or (old and old.loved == value):
                continue
            out.append({"kind": "heart", "dir": "computer", "id": "heart<" + pid, "heart": value, "on": computer.can_heart,
                        "locked": not computer.can_heart, "change": f, "track": t.id, **_about(computer, t)})
        elif f.get("path"):
            out.append({"kind": "heart", "dir": "computer", "id": "heart<" + pid, "heart": value, "on": False, "locked": True,
                        "why": "not_in_library", "change": f, **_file(f["path"])})
    return out


def _about(computer, t):
    rel = computer.rel(t.path) if t.path else ""
    return _song(t, rel, path=t.path)


def _difference(old, new):
    was, now = set(old), set(new)
    added, gone = [x for x in new if x not in was], [x for x in old if x not in now]
    moved = not added and not gone and old != new
    return added, gone, moved


def playlists(computer, base, changes, applied):
    lib, out = computer.library, []

    def names(ids):
        found = [lib.tracks.get(i) or (base.tracks.get(i) if base else None) for i in ids[:40]]
        return [{"title": t.title, "artist": t.artist} if t else {"title": i.removeprefix("path:").rsplit("/", 1)[-1], "artist": ""} for i, t in zip(ids, found)]

    def entry(way, pid, pl_name, smart, what, added=(), gone=(), moved=False, **more):
        return {"kind": "playlist", "dir": way, "id": "list%s%s" % (">" if way == "phone" else "<", pid), "title": pl_name, "smart": smart, "what": what,
                "added": len(added), "removed": len(gone), "moved": moved, "addedNames": names(list(added)), "removedNames": names(list(gone)), **more}

    if base:
        for pid, pl in lib.playlists.items():
            old = base.playlists.get(pid)
            if not old:
                out.append(entry("phone", pid, pl.name, pl.smart, "new", pl.items))
                continue
            added, gone, moved = _difference(old.items, pl.items)
            moved = moved and not pl.smart
            if added or gone or moved or old.name != pl.name:
                out.append(entry("phone", pid, pl.name, pl.smart, "changed", added, gone, moved, was=old.name if old.name != pl.name else ""))
        for pid, old in base.playlists.items():
            if pid not in lib.playlists:
                out.append(entry("phone", pid, old.name, old.smart, "deleted"))

    done = {(line.split()[0].upper(), line.split()[-1]) for line in applied if len(line.split()) > 1}
    for change in changes.get("playlists", []):
        pid, rev = str(change.get("id", "")), str(change.get("rev", ""))
        if not pid or (pid.upper(), rev) in done:
            continue
        common = {"on": computer.can_apply, "locked": not computer.can_apply}
        if change.get("new"):
            items = _ids(change.get("tracks") or [])
            out.append(entry("computer", pid, change.get("name", ""), False, "new", items, change=change, **common))
            continue
        pl = lib.playlists.get(pid.upper())
        if not pl or pl.smart:
            continue  # gone from the computer: the app drops its change by itself
        if change.get("deleted"):
            out.append(entry("computer", pid, pl.name, False, "deleted", gone=pl.items, change=change, **common))
            continue
        old = base.playlists.get(pid.upper()) if base else None
        todo, both = dict(change), False
        items = _ids(change["tracks"]) if change.get("tracks") is not None else pl.items
        if old and change.get("tracks") is not None and sorted(old.items) != sorted(pl.items):
            both = True
            items = merge(old.items, pl.items, items)
            todo["tracks"] = items
        if old and change.get("name") == old.name and pl.name != old.name:
            todo["name"] = pl.name  # renamed on the computer, only its songs changed on the phone
        added, gone, moved = _difference(pl.items, items)
        name = todo.get("name") or pl.name
        out.append(entry("computer", pid, name, False, "changed", added, gone, moved, was=pl.name if name != pl.name else "", both=both, change=todo, **common))
    return out


def build(computer, disk, target, base: Library | None, changes, applied, skipped):
    files, missing = songs(computer, disk, target.files, base, skipped)
    items = files + hearts(computer, base, changes) + playlists(computer, base, changes, applied)
    lib = computer.library
    edited = added = removed = 0
    if base:
        for t in lib.tracks.values():
            old = base.tracks.get(t.id)
            added += old is None
            edited += bool(old and (old.title, old.artist, old.album) != (t.title, t.artist, t.album))
        removed = sum(1 for i in base.tracks if i not in lib.tracks)
    return {"items": items, "missing": missing, "first": base is None, "edited": edited, "added": added, "removed": removed}
