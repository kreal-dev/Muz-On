#!/usr/bin/env python3
"""Builds Muz On Sync for the system it runs on.

    pip install -r requirements.txt pyinstaller pillow
    python build.py [output folder]
"""
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
sys.path.insert(0, str(HERE))
from muzon_sync import __version__  # noqa: E402

NAME = "Muz On Sync"
SPEC = """
a = Analysis([{entry!r}], pathex=[{here!r}], datas={datas!r}, hiddenimports=['mutagen'], excludes=['tkinter', 'numpy', 'PIL'])
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, exclude_binaries=True, name={name!r}, console=False, icon={icon!r})
out = COLLECT(exe, a.binaries, a.datas, name={name!r})
if {mac!r}:
    app = BUNDLE(out, name={name!r} + '.app', icon={icon!r}, bundle_identifier='dev.kreal.muzon.sync', version={version!r}, info_plist={{
        'NSAppleEventsUsageDescription': 'Muz On Sync brings hearts and playlists from the phone into Music.',
        'NSAppleMusicUsageDescription': 'Muz On Sync reads the library of Music.',
        'NSLocalNetworkUsageDescription': 'Muz On Sync reaches the phone over Wi-Fi.',
        'CFBundleDevelopmentRegion': 'en',
        'CFBundleLocalizations': ['en', 'ru'],
        'NSHighResolutionCapable': True,
        'LSMinimumSystemVersion': '12.0',
    }})
"""


def main():
    output = Path(sys.argv[1] if len(sys.argv) > 1 else HERE / "dist").expanduser().resolve()
    package = HERE / "muzon_sync"
    datas = [(str(package / "web"), "muzon_sync/web"), (str(package / "scripts"), "muzon_sync/scripts"),
             (str(REPO / "tools/apply-changes.js"), "muzon_sync/scripts"), (str(REPO / "tools/playlist-order.applescript"), "muzon_sync/scripts")]
    with tempfile.TemporaryDirectory(prefix="muzon-build-") as tmp:
        tmp = Path(tmp)
        entry = tmp / "muzon_sync_app.py"
        entry.write_text("import sys\nfrom muzon_sync.__main__ import main\nsys.exit(main())\n")
        spec = tmp / "app.spec"
        spec.write_text(SPEC.format(entry=str(entry), here=str(HERE), datas=datas, name=NAME, icon=str(REPO / "docs/store/icon-512.png"),
                                    mac=sys.platform == "darwin", version=__version__), "utf-8")
        subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--log-level", "WARN", "--distpath", str(tmp / "dist"), "--workpath", str(tmp / "work"), str(spec)], check=True)
        built = NAME + (".app" if sys.platform == "darwin" else "")
        output.mkdir(parents=True, exist_ok=True)
        if (output / built).exists():
            shutil.rmtree(output / built)
        shutil.copytree(tmp / "dist" / built, output / built, symlinks=True)
    print(output / built)


if __name__ == "__main__":
    main()
