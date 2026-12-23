"""Build the portable TreasureHaulBot folder (<dist>/TreasureHaulBot/TreasureHaulBot.exe) with PyInstaller.

usage: python packaging/build_exe.py [--dist DIR] [--venv DIR] [--system-site-packages] [--seed-from VENV]
                                    [--source-date-epoch SECONDS]

PyInstaller runs in a private virtual environment (build/venv by default), never in the shared Python. By default
that environment is created empty and filled with pip from requirements.txt and packaging/requirements-build.txt.
For an offline build, --system-site-packages lets it see numpy, Pillow and mss from the Python it was created with,
and --seed-from copies the PyInstaller packages of an existing build environment (only read).

The game's files are NOT bundled: the program reads them from the player's own Puzzle Pirates installation.
The portable folder gets README.txt, LICENSE, THIRD_PARTY_NOTICES.md and licenses/ (the bundled components'
licence texts). The build is checked with `TreasureHaulBot.exe --selftest`, whose result is written to
build/selftest.json (not into the portable folder). Files a player keeps in an existing portable folder
(runs/, settings.json) are never deleted.

--source-date-epoch (or the SOURCE_DATE_EPOCH environment variable) pins the executable's PE timestamp and the
modification times of the portable folder's files to that moment, so a release does not record when and where it
was built.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SEED_PACKAGES = ("PyInstaller", "_pyinstaller_hooks_contrib", "altgraph", "ordlookup", "packaging", "pefile.py",
                 "peutils.py", "win32ctypes", "setuptools", "_distutils_hack", "distutils-precedence.pth")


def seed(venv: Path, src: Path) -> None:
    sp_src, sp_dst = src / "Lib" / "site-packages", venv / "Lib" / "site-packages"
    for item in sp_src.iterdir():
        if item.name == "__pycache__" or item.name.startswith("pip"):
            continue
        if not (item.name in SEED_PACKAGES or item.name.endswith(".dist-info")):
            continue
        dst = sp_dst / item.name
        if dst.exists():
            continue
        if item.is_dir():
            shutil.copytree(item, dst, ignore=shutil.ignore_patterns("__pycache__"))
        else:
            shutil.copy2(item, dst)


def collect_licenses(py: Path, dest: Path) -> list:
    """Copy the licence texts of the bundled components (Python, Tcl/Tk and the packages the build used) into dest."""
    code = r'''
import json, os, sys, sysconfig
from importlib import metadata
out = {}
base = sys.base_prefix
for name in ("LICENSE.txt", "LICENSE"):
    p = os.path.join(base, name)
    if os.path.isfile(p):
        out["Python"] = [(name, p)]
        break
tcl = os.path.join(base, "tcl")
if os.path.isdir(tcl):
    for d in sorted(os.listdir(tcl)):
        p = os.path.join(tcl, d, "license.terms")
        if os.path.isfile(p):
            out["Tcl-Tk-" + d] = [("license.terms", p)]
for dist in ("numpy", "pillow", "mss", "pyinstaller"):
    try:
        d = metadata.distribution(dist)
    except metadata.PackageNotFoundError:
        continue
    files = [(str(f), str(d.locate_file(f))) for f in (d.files or [])
             if any(k in f.name.upper() for k in ("LICENSE", "LICENCE", "COPYING", "NOTICE"))]
    out[dist + "-" + d.version] = [(rel, p) for rel, p in files if os.path.isfile(p)]
print(json.dumps(out))
'''
    found = json.loads(subprocess.run([str(py), "-c", code], capture_output=True, text=True, check=True).stdout)
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    written = []
    for comp, files in found.items():
        for rel, f in files:
            if len(files) == 1:
                name = f"{comp}.txt"
            else:                                    # several files: keep their place in the package as the name
                name = f"{comp}--" + rel.replace("\\", "/").replace("/", "--")
            shutil.copyfile(f, dest / name)
            written.append(name)
    return written


def pin_times(py: Path, folder: Path, epoch: int) -> None:
    """Set the executable's build timestamps (file header and debug directory, checksum updated; PyInstaller's own
    helper) and every file's mtime to `epoch`."""
    code = ("import sys\n"
            "from PyInstaller.utils.win32 import winutils\n"
            "winutils.set_exe_build_timestamp(sys.argv[1], int(sys.argv[2]))\n"
            "winutils.update_exe_pe_checksum(sys.argv[1])\n")
    subprocess.run([str(py), "-c", code, str(folder / "TreasureHaulBot.exe"), str(epoch)], check=True)
    for p in sorted(folder.rglob("*"), reverse=True):
        os.utime(p, (epoch, epoch))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--venv", default=str(ROOT / "build" / "venv"))
    ap.add_argument("--dist", default=str(ROOT / "dist"))
    ap.add_argument("--system-site-packages", action="store_true")
    ap.add_argument("--seed-from", default="")
    ap.add_argument("--source-date-epoch", type=int, default=int(os.environ.get("SOURCE_DATE_EPOCH") or 0))
    a = ap.parse_args(argv)
    venv = Path(a.venv)
    py = venv / "Scripts" / "python.exe"
    if not py.exists():
        cmd = [sys.executable, "-m", "venv", str(venv)]
        if a.system_site_packages:
            cmd.insert(3, "--system-site-packages")
        subprocess.run(cmd, check=True)
    if subprocess.run([str(py), "-c", "import numpy, PIL, mss"], capture_output=True).returncode != 0:
        subprocess.run([str(py), "-m", "pip", "install", "--disable-pip-version-check", "-r",
                        str(ROOT / "requirements.txt")], check=True)
    if subprocess.run([str(py), "-c", "import PyInstaller"], capture_output=True).returncode != 0:
        if a.seed_from:
            seed(venv, Path(a.seed_from))
        else:
            subprocess.run([str(py), "-m", "pip", "install", "--disable-pip-version-check", "-r",
                            str(ROOT / "packaging" / "requirements-build.txt")], check=True)
    running = subprocess.run(["tasklist", "/FI", "IMAGENAME eq TreasureHaulBot.exe", "/NH"], capture_output=True,
                             text=True).stdout
    if "TreasureHaulBot.exe" in running:
        sys.exit("TreasureHaulBot.exe is running: close it, then build again (nothing was changed)")
    work, stage = ROOT / "build" / "pyinstaller", ROOT / "build" / "dist_stage"
    subprocess.run([str(py), "-m", "PyInstaller", "--noconfirm", "--clean", "--distpath", str(stage), "--workpath",
                    str(work), str(ROOT / "packaging" / "TreasureHaulBot.spec")], check=True, cwd=str(ROOT),
                   env=dict(os.environ, SOURCE_DATE_EPOCH=str(a.source_date_epoch)) if a.source_date_epoch else None)
    built = stage / "TreasureHaulBot"
    shutil.copy2(ROOT / "packaging" / "README.txt", built / "README.txt")
    shutil.copy2(ROOT / "LICENSE", built / "LICENSE.txt")
    shutil.copy2(ROOT / "THIRD_PARTY_NOTICES.md", built / "THIRD_PARTY_NOTICES.md")
    print("licence texts:", ", ".join(collect_licenses(py, built / "licenses")))
    if a.source_date_epoch:
        pin_times(py, built, a.source_date_epoch)
    out = Path(a.dist) / "TreasureHaulBot"
    out.mkdir(parents=True, exist_ok=True)
    for item in built.iterdir():                     # the program's files only: the player's files stay
        dst = out / item.name
        if item.is_dir():
            if dst.exists():
                shutil.rmtree(dst)
            shutil.copytree(item, dst)
        else:
            shutil.copy2(item, dst)
    size = sum(p.stat().st_size for p in out.rglob("*") if p.is_file()) / 2 ** 20
    print(f"updated {out} ({size:.0f} MB)")
    res = ROOT / "build" / "selftest.json"
    if res.exists():
        res.unlink()
    subprocess.run([str(out / "TreasureHaulBot.exe"), "--selftest", str(res)], timeout=180)
    print(json.dumps(json.loads(res.read_text(encoding="utf-8")), indent=1) if res.exists() else "no self-test result")


if __name__ == "__main__":
    main()
