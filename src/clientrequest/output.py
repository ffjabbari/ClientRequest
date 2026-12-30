"""The Output folder Fred opens in VS Code:
  Output/SQL.sql, Output/PROGRAM.py, Output/REACT.jsx     the latest answer of each kind
  Output/History/V001/SQL.sql, V002/REACT.jsx, ...         every request, numbered in order
Files are written whole (to a temp file, then renamed), so VS Code never shows half a draft."""
from __future__ import annotations
import os
import re
import tempfile
from pathlib import Path

FILES = {"sql": "SQL.sql", "program": "PROGRAM.py", "react": "REACT.jsx"}


def next_version(out: Path) -> str:
    hist = out / "History"
    nums = [int(m.group(1)) for p in (hist.iterdir() if hist.exists() else []) if (m := re.fullmatch(r"V(\d+)", p.name)) and p.is_dir()]
    return f"V{(max(nums) + 1 if nums else 1):03d}"


def write_whole(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-")
    with os.fdopen(fd, "w") as f:
        f.write(text)
    os.replace(tmp, path)


def save(out: Path, kind: str, version: str, text: str) -> tuple[Path, Path]:
    """Write History/<version>/<FILE> and the latest copy Output/<FILE>. Returns both paths."""
    name = FILES[kind]
    vpath = out / "History" / version / name
    if vpath.exists():
        raise FileExistsError(f"{vpath} already exists")
    write_whole(vpath, text)
    latest = out / name
    write_whole(latest, text)
    return vpath, latest
