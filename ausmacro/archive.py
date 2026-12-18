"""Stores raw source files unchanged, with fetch time, release vintage and a SHA-256 fingerprint.

Layout: archive/<source_id>/<vintage>/<retrieved_at>/<filename> plus meta.json beside it. When one
fetch stores a second file in the same folder, its record is <filename>.meta.json, so no record is replaced.
A stored file is never edited or overwritten.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from . import PROJECT_ROOT

ARCHIVE_ROOT = PROJECT_ROOT / "archive"


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def store(source_id: str, filename: str, data: bytes, *, url: str, retrieved_at: str,
          vintage: str | None, method: str, root: Path | None = None) -> Path:
    """Save one raw response. method says how it was obtained, such as http or fetch_tool_transcript."""
    root = root or ARCHIVE_ROOT
    folder = root / source_id / (vintage or "unknown") / retrieved_at.replace(":", "")
    path = folder / filename
    digest = sha256(data)
    if path.exists():
        if sha256(path.read_bytes()) == digest:
            return path
        raise FileExistsError(f"{path} already holds different content and is never overwritten")
    folder.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    meta = {"source_id": source_id, "url": url, "filename": filename, "retrieved_at": retrieved_at,
            "vintage": vintage, "method": method, "sha256": digest}
    first = folder / "meta.json"
    target = first if not first.exists() else folder / f"{filename}.meta.json"
    target.write_text(json.dumps(meta, indent=2) + "\n")
    return path


def meta_files(base: Path, pattern: str) -> list[Path]:
    """Every record under base: meta.json and any <filename>.meta.json."""
    return sorted(set(base.glob(f"{pattern}/meta.json")) | set(base.glob(f"{pattern}/*.meta.json")))


def entries(source_id: str, root: Path | None = None) -> list[tuple[Path, dict]]:
    root = root or ARCHIVE_ROOT
    out = []
    for meta_path in sorted(meta_files(root / source_id, "*/*")):
        meta = json.loads(meta_path.read_text())
        out.append((meta_path.parent / meta["filename"], meta))
    return sorted(out, key=lambda e: (e[1]["vintage"] or "", e[1]["retrieved_at"]))


def latest(source_id: str, filename: str | None = None, root: Path | None = None) -> tuple[Path, dict]:
    found = [e for e in entries(source_id, root) if filename is None or e[1]["filename"] == filename]
    if not found:
        raise FileNotFoundError(f"nothing archived for {source_id}")
    return found[-1]


def verify(path: Path, meta: dict) -> bool:
    return sha256(path.read_bytes()) == meta["sha256"]
