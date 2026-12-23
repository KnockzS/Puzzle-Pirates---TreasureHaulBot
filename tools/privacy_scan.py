"""Privacy scan before publishing a source tree or a portable build.

Looks in every file (raw bytes as ASCII and UTF-16) and, for a PyInstaller build, inside the compressed program
archive (code-object file names and string constants) and base_library.zip for:
  - absolute user-profile paths (X:\\Users\\<name>), e-mail addresses;
  - in text files (source, docs, data), any absolute drive path (X:\\...);
  - every line of an optional private pattern file (your own names, user names, computer name, pirate names...);
  - in a git repository, the commit and tag metadata (names, e-mails, messages) and any configured remote.
Private matches are reported as "pattern #n" only, so the report can be shared. Keep the pattern file outside the
repository. Third-party files in a portable build carry their authors' e-mail addresses and their build machines'
paths (for example NumPy's CI user, or an example path in a Python docstring): review those, they are expected.

python tools/privacy_scan.py dist/TreasureHaulBot [--patterns my_identifiers.txt]
(the archive check needs PyInstaller, e.g. the build environment: build/venv/Scripts/python tools/privacy_scan.py ...)
"""
import argparse
import marshal
import os
import re
import subprocess
import tempfile
import types
import zipfile

USER_PATH = re.compile(rb"[A-Za-z]:[\\/]+Users[\\/]+([^\\/\x00\"'<>|*?\r\n]{1,40})", re.I)
EMAIL = re.compile(rb"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
DRIVE_PATH = re.compile(rb"(?<![A-Za-z0-9])[A-Za-z]:[\\/]+[A-Za-z0-9_.$ ()-]{2,}")
TEXT = (".py", ".js", ".md", ".txt", ".json", ".spec", ".cfg", ".toml", ".ini", ".yml", ".yaml", ".bat", ".ps1")


class Scan:
    def __init__(self, patterns):
        self.patterns = [(i, p.lower().encode(), p.lower().encode("utf-16-le")) for i, p in enumerate(patterns, 1)]
        self.hits = {}

    def add(self, kind, where, what):
        self.hits.setdefault(kind, {}).setdefault(what, set()).add(where)

    def data(self, where, b):
        low = b.lower()
        for i, a, w in self.patterns:
            if a in low or w in low:
                self.add("private", where, f"pattern #{i}")
        for text in (b, b.decode("utf-16-le", errors="ignore").encode("latin-1", errors="ignore")):
            for m in USER_PATH.finditer(text):
                self.add("user path", where, m.group(0)[:60].decode("latin-1"))
        for m in EMAIL.finditer(b):
            self.add("e-mail", where, m.group(0)[:60].decode("latin-1"))

    def code(self, where, co):
        self.data(where, co.co_filename.encode("utf-8", "replace"))
        for c in co.co_consts:
            if isinstance(c, types.CodeType):
                self.code(where, c)
            elif isinstance(c, str):
                self.data(where, c.encode("utf-8", "replace"))
            elif isinstance(c, bytes):
                self.data(where, c)


def scan_tree(s, top):
    n = 0
    for d, dirs, files in os.walk(top):
        dirs[:] = [x for x in dirs if x not in (".git", "build", "__pycache__", ".venv")]
        for f in files:
            p = os.path.join(d, f)
            rel = os.path.relpath(p, top)
            with open(p, "rb") as fh:
                b = fh.read()
            s.data(rel, b)
            if f.lower().endswith(TEXT) or f in ("LICENSE", ".gitignore", ".gitattributes"):
                for m in DRIVE_PATH.finditer(b):
                    s.add("absolute path", rel, m.group(0)[:60].decode("latin-1"))
            n += 1
            if f == "base_library.zip":
                with zipfile.ZipFile(p) as z:
                    for name in z.namelist():
                        if name.endswith(".pyc"):
                            s.code(rel + "!" + name, marshal.loads(z.read(name)[16:]))
            if f.lower().endswith(".exe"):
                scan_archive(s, p, rel)
    return n


def scan_git(s, top):
    """Commit and tag metadata of every ref, and the remotes, of a git repository at `top`."""
    if not os.path.isdir(os.path.join(top, ".git")):
        return
    def git(*args):
        r = subprocess.run(["git", "-C", top, *args], capture_output=True)
        return r.stdout if r.returncode == 0 else b""
    s.data("git commits", git("log", "--all", "--format=%an%n%ae%n%cn%n%ce%n%B"))
    s.data("git tags", git("for-each-ref", "refs/tags", "--format=%(taggername)%n%(taggeremail)%n%(contents)"))
    s.data("git config", git("config", "--local", "--list"))
    for line in git("remote", "-v").decode("utf-8", "replace").splitlines():
        s.add("note", "git remote", line.split()[0] + " (a remote is configured)")


def scan_archive(s, exe, rel):
    try:
        from PyInstaller.archive.readers import CArchiveReader, ZlibArchiveReader
    except ImportError:
        s.add("note", rel, "PyInstaller not installed: archive not checked")
        return
    try:
        car = CArchiveReader(exe)
    except Exception:
        return                                         # not a PyInstaller executable
    for name in car.toc:
        data = car.extract(name)
        if not data:
            continue
        if name.endswith(".pyz") or name.startswith("PYZ"):
            fd, tmp = tempfile.mkstemp(suffix=".pyz")
            with os.fdopen(fd, "wb") as fh:
                fh.write(data)
            try:
                z = ZlibArchiveReader(tmp)
                for m in z.toc:
                    co = z.extract(m)
                    if isinstance(co, types.CodeType):
                        s.code(rel + "!PYZ!" + m, co)
            finally:
                os.remove(tmp)
        else:
            s.data(rel + "!" + name, bytes(data))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("folder")
    ap.add_argument("--patterns", help="file with one private string per line (kept outside the repository)")
    a = ap.parse_args(argv)
    pats = []
    if a.patterns:
        with open(a.patterns, encoding="utf-8") as f:
            pats = [x.strip() for x in f if x.strip()]
    s = Scan(pats)
    n = scan_tree(s, a.folder)
    scan_git(s, a.folder)
    print(f"{n} files scanned, {len(pats)} private patterns")
    for kind in ("private", "user path", "absolute path", "e-mail", "note"):
        found = s.hits.get(kind, {})
        print(f"{kind}: {len(found)} distinct")
        for what, where in sorted(found.items())[:40]:
            print(f"  {what!r:64} in {len(where)} file(s), e.g. {sorted(where)[0]}")
    return 1 if s.hits.get("private") else 0


if __name__ == "__main__":
    raise SystemExit(main())
