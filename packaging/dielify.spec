# PyInstaller build: one folder with Dielify.exe (desktop app) and dielify-cli.exe
# (command line) sharing the same Python and libraries. Build with:  python packaging\build.py
# (Not "dielify.exe": Windows file names ignore case, so it would overwrite Dielify.exe.)
# FFmpeg and Deno are not bundled here: the installer puts them in {app}\bin.
from PyInstaller.utils.hooks import collect_data_files, collect_submodules, copy_metadata

ROOT = SPECPATH + "\\.."
# The whole standard library: a newer yt-dlp / ytmusicapi that Dielify downloads by itself (deps.py) may
# import parts of it the built-in copies never did.
import importlib.util as _iu
import sys as _sys
stdlib = [m for m in sorted(_sys.stdlib_module_names) if not m.startswith(("_", "idlelib", "test", "turtledemo"))
          and _iu.find_spec(m) is not None]  # (Unix-only modules don't exist here)
hidden = (collect_submodules("uvicorn") + collect_submodules("websockets") + collect_submodules("dielify")
          + collect_submodules("watchdog.observers")  # Observer picks the Windows one at run time
          + ["pystray._win32", "webview.platforms.winforms", "webview.platforms.edgechromium"] + stdlib)
datas = [(ROOT + "\\src\\dielify\\ui", "dielify\\ui")] + collect_data_files("ytmusicapi")
# package versions for Settings > Maintenance (deps.py compares them with PyPI)
datas += copy_metadata("ytmusicapi") + copy_metadata("yt-dlp") + copy_metadata("yt-dlp-ejs")

common = dict(pathex=[ROOT + "\\src"], hiddenimports=hidden, datas=datas,
              excludes=["pytest", "PyInstaller"])  # keep tkinter: `auth login --clipboard`
app = Analysis([SPECPATH + "\\entry_desktop.py"], **common)
cli = Analysis([SPECPATH + "\\entry_cli.py"], **common)

app_exe = EXE(PYZ(app.pure), app.scripts, [], exclude_binaries=True, name="Dielify",
              icon=SPECPATH + "\\dielify.ico", console=False, version=SPECPATH + "\\version_info.txt")
cli_exe = EXE(PYZ(cli.pure), cli.scripts, [], exclude_binaries=True, name="dielify-cli",
              icon=SPECPATH + "\\dielify.ico", console=True, version=SPECPATH + "\\version_info.txt")

COLLECT(app_exe, app.binaries, app.datas, cli_exe, cli.binaries, cli.datas,
        name="Dielify", strip=False, upx=False)
