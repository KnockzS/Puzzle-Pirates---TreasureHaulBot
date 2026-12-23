# PyInstaller spec for TreasureHaulBot.exe (portable folder build). Build: python packaging/build_exe.py
import re
from pathlib import Path

from PyInstaller.utils.win32.versioninfo import (FixedFileInfo, StringFileInfo, StringStruct, StringTable,
                                                 VarFileInfo, VarStruct, VSVersionInfo)

ROOT = Path(SPECPATH).resolve().parent
VERSION = re.search(r'^VERSION = "([^"]+)"', (ROOT / "thbot" / "app.py").read_text(encoding="utf-8"), re.M).group(1)
NUMS = tuple(int(x) for x in (VERSION.split(".") + ["0", "0", "0"])[:4])

# Neutral version resource: product name, version and licence only.
version_info = VSVersionInfo(
    ffi=FixedFileInfo(filevers=NUMS, prodvers=NUMS, mask=0x3F, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0),
    kids=[
        StringFileInfo([StringTable("040904B0", [
            StringStruct("ProductName", "TreasureHaulBot"),
            StringStruct("FileDescription", "TreasureHaulBot - Treasure Haul solver for Puzzle Pirates"),
            StringStruct("FileVersion", VERSION),
            StringStruct("ProductVersion", VERSION),
            StringStruct("OriginalFilename", "TreasureHaulBot.exe"),
            StringStruct("InternalName", "TreasureHaulBot"),
            StringStruct("LegalCopyright", "MIT License, TreasureHaulBot contributors"),
        ])]),
        VarFileInfo([VarStruct("Translation", [0x0409, 1200])]),
    ],
)

a = Analysis(
    [str(ROOT / "packaging" / "thbot_main.py")],
    pathex=[str(ROOT)],
    datas=[],                     # no game media: art and fonts are read from the player's own installation
    hiddenimports=[],
    # No network code: ssl/_hashlib (OpenSSL) are left out. OpenCV, Qt, matplotlib, scipy and the AVIF/WebP
    # codecs are never used (template matching is numpy FFT, sprites are PNG).
    excludes=["cv2", "matplotlib", "scipy", "pandas", "IPython", "pytest", "pyautogui", "PIL.ImageQt", "PyQt5", "PySide2",
              "PIL._avif", "PIL.AvifImagePlugin", "PIL._webp", "PIL.WebPImagePlugin",
              "PyQt6", "PySide6", "ssl", "_ssl", "_hashlib"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="TreasureHaulBot", console=False, upx=False,
          icon=None, version=version_info, debug=False, strip=False)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="TreasureHaulBot")
