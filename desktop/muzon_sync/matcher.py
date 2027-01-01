"""Finds the copy of a song in another format, by the rules the app itself uses to play a library
entry from a twin file (PathResolver.kt)."""
import re

from .library import key

_BRACKETS = re.compile(r"\([^)]*\)|\[[^\]]*\]")
_NUMBER = re.compile(r"^\s*(\d{1,3})(?:\s*[-.]\s*|\s+)")
_NOT_WORD = re.compile(r"[\W_]+")


def _stem(path):
    leaf = path.rsplit("/", 1)[-1]
    return leaf.rsplit(".", 1)[0] if "." in leaf[1:] else leaf


def _ext(path):
    return path.rsplit(".", 1)[-1].lower()


def _compact(s):
    return _NOT_WORD.sub("", s.casefold())


def _clean(s):
    return _compact(_BRACKETS.sub(" ", s))


def _words(s):
    return {w for w in _NOT_WORD.split(s.casefold()) if len(w) > 2 and not w.isdigit()}


class _Song:
    def __init__(self, path):
        self.path = path
        k = key(path)
        parts = k.split("/")
        self.top, self.bare, self.ext = parts[0], k.rsplit(".", 1)[0], _ext(k)
        leaf = _stem(k)
        m = _NUMBER.match(leaf)
        self.number = int(m.group(1)) if m else None
        rest = leaf[m.end():] if m else leaf
        self.name, self.words = _clean(rest), _words(rest)
        self.folder = _words(parts[-2]) if len(parts) > 1 else set()


class Twins:
    """[paths] are the files that may be somebody's twin. A file that is itself a song of the library
    must be left out, or "Time (v2)" would pass for a copy of "Time"."""

    def __init__(self, paths):
        self.bare, self.top = {}, {}
        for path in paths:
            s = _Song(path)
            self.bare.setdefault(s.bare, s)
            self.top.setdefault(s.top, []).append(s)

    def find(self, path, title=""):
        want = _Song(path)
        same = self.bare.get(want.bare)
        if same and same.ext != want.ext:
            return same.path
        names = {n for n in (want.name, _clean(title)) if n}
        best, best_score = None, 0
        for c in self.top.get(want.top, ()):
            if c.ext == want.ext:
                continue  # the same format under another name is another song
            number = want.number is not None and c.number == want.number
            shared = len(c.folder & want.folder)
            if not (c.name in names or (number and c.name and any(n.startswith(c.name) or c.name.startswith(n) for n in names))):
                continue
            extra = len(c.words - want.words)
            if extra and not (number and shared):
                continue
            if not number and not shared:
                continue
            score = 1 + 4 * number + 2 * len(c.words & want.words) - extra + shared
            if best is None or score > best_score:
                best, best_score = c, score
        return best.path if best else None
