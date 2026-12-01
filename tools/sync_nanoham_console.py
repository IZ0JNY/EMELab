# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""Copies the core of nanoHam Console into EMELab, unchanged: link.py, analysis.py and __init__.py of the
«nanoham_pc» package (repo IZ0JNY/nanoHam) → emelab/nanoham_pc/. The NanoHam tab imports them from there, so the
code is never edited by hand in EMELab: change it in nanoHam, then run this script again.

    python tools/sync_nanoham_console.py                       # clone the nanoHam default branch from GitHub
    python tools/sync_nanoham_console.py ../nanoHam            # a local clone of the nanoHam repo
    python tools/sync_nanoham_console.py --ref <branch|tag|sha>

The folder of the package is looked up (today «pc-app/nanoham_pc»): the nanoHam repo may rename its folders.
The copied files and the nanoHam commit they come from are written in emelab/nanoham_pc/SOURCE.txt."""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = "https://github.com/IZ0JNY/nanoHam.git"
FILES = ("__init__.py", "link.py", "analysis.py")
DEST = Path(__file__).resolve().parent.parent / "emelab" / "nanoham_pc"


def find_package(repo: Path) -> Path:
    """The «nanoham_pc» folder inside a nanoHam checkout (pc-app/nanoham_pc today, wherever it moves)."""
    first = repo / "pc-app" / "nanoham_pc"
    if (first / "link.py").is_file():
        return first
    found = sorted(p.parent for p in repo.glob("**/nanoham_pc/link.py") if ".git" not in p.parts
                   and "emelab" not in p.parts)
    if not found:
        raise SystemExit(f"nanoham_pc/link.py non trovato in {repo}")
    return found[0]


def _git(repo: Path, *args) -> str:
    try:
        return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return ""


def sync(repo: Path, dest: Path = DEST) -> list[Path]:
    pkg = find_package(repo)
    dest.mkdir(parents=True, exist_ok=True)
    out = []
    for name in FILES:
        src = pkg / name
        if not src.is_file():
            raise SystemExit(f"manca {src}")
        shutil.copyfile(src, dest / name)                     # byte for byte: no edits
        out.append(dest / name)
    sha = _git(repo, "rev-parse", "HEAD")
    branch = _git(repo, "rev-parse", "--abbrev-ref", "HEAD")
    rel = pkg.relative_to(repo).as_posix()
    (dest / "SOURCE.txt").write_text(
        "Copied unchanged from nanoHam Console by tools/sync_nanoham_console.py: do not edit these files here,\n"
        "change them in the nanoHam repo and run the script again.\n\n"
        f"repo:   {REPO}\nfolder: {rel}\nbranch: {branch or '?'}\ncommit: {sha or '?'}\nfiles:  {', '.join(FILES)}\n",
        encoding="utf-8")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("repo", nargs="?", help="local clone of the nanoHam repo (default: clone it from GitHub)")
    ap.add_argument("--ref", help="branch, tag or commit to clone (default: the repo's default branch)")
    a = ap.parse_args(argv)
    if a.repo:
        files = sync(Path(a.repo).resolve())
    else:
        with tempfile.TemporaryDirectory() as tmp:
            cmd = ["git", "clone", "--quiet", "--depth", "1"] + (["--branch", a.ref] if a.ref else []) + [REPO, tmp]
            subprocess.run(cmd, check=True)
            files = sync(Path(tmp))
    for f in files:
        print(f"  {f.relative_to(DEST.parent.parent)}")
    print((DEST / "SOURCE.txt").read_text(encoding="utf-8"))


if __name__ == "__main__":
    sys.exit(main())
