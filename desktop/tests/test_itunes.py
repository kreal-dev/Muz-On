"""The bridge to iTunes on Windows, run by PowerShell against a stand-in for iTunes."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
SHELL = shutil.which("powershell") or shutil.which("pwsh")
D, E, OLD = "D" * 16, "E" * 16, "9" * 16


@pytest.mark.skipif(not SHELL, reason="no PowerShell")
@pytest.mark.parametrize("tracks,result", [("ABC", "ABC"), ("B", "B"), ("CBA", "CBA"), ("", "")])
def test_bridge(tmp_path, tracks, result):
    changes, state = tmp_path / "changes.json", tmp_path / "folder/made.txt"
    changes.write_text(json.dumps({"playlists": [
        {"id": D, "rev": "r1", "name": "Микс", "tracks": [c * 16 for c in tracks]},
        {"id": "own-1", "rev": "r2", "new": True, "name": "Новый", "tracks": ["A" * 16, "path:Band/x.mp3"]},
        {"id": E, "rev": "r3", "name": "No", "tracks": []},
        {"id": OLD, "rev": "r4", "deleted": True},
        {"id": "1" * 16, "rev": "r5", "deleted": True},
    ]}, ensure_ascii=False), "utf-8")

    def go():
        r = subprocess.run([SHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(HERE / "fake-itunes.ps1"),
                            str(HERE.parent / "muzon_sync/scripts/apply-changes.ps1"), str(changes), str(state)], capture_output=True, timeout=60)
        assert r.returncode == 0, r.stderr.decode("utf-8", "replace")
        return r.stdout.decode("utf-8").replace("\r", "").strip().split("\n"), r.stderr.decode("utf-8", "replace")
    out, notes = go()
    assert out[:3] == [D + " r1", "own-1 FEDCBA9876543210 r2", OLD + " r4"], notes
    assert [s.strip() for s in out[3:]] == ["LIST Микс " + result if result else "LIST Микс", "LIST Smart", "LIST Новый A"], notes
    assert state.read_text("utf-8").split() == ["own-1", "FEDCBA9876543210"]
    assert "no playlist" in notes and "smart" in notes
