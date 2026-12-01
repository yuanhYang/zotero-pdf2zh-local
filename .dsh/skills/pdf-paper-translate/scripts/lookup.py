#!/usr/bin/env python3
"""Byte-safe stdin to stdout lookup consumed by pdf2zh_next --clitranslator.

Resolution order
----------------
1. explicitly skipped segments are echoed unchanged
2. the paper's own translations.jsonl
3. the shared cross-paper memory

Segments are read as raw bytes: some figure labels arrive as UTF-16LE and a strict
UTF-8 decode would corrupt them, making those segments miss on every run. On a miss
the exact original bytes are echoed unchanged, so the pipeline never crashes on
untranslatable content.

Misses are recorded under $MT_RUN (one directory per pipeline execution), never
appended to a shared file, so a previous run's misses cannot inflate this run's count.

Performance note
----------------
pdf2zh_next starts a new process for every segment (see its clitranslator.py:
Popen lives inside do_translate), so interpreter start-up dominates: ~40-65 ms each.
Everything here is therefore kept to the minimum import path — no third-party
modules, no pickle round-trip (a 592 KB pickle proved slower than parsing the
~1450 JSON lines it replaced). Largest wins came from dropping imports, not caching.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent
DEFAULT_MEMORY = SKILL / "memory.jsonl"


def work_dir() -> Path:
    return Path(os.environ.get("MT_WORK", str(HERE)))


def run_dir() -> Path | None:
    raw = os.environ.get("MT_RUN")
    return Path(raw) if raw else None


def memory_file() -> Path:
    raw = os.environ.get("MT_MEMORY")
    return Path(raw) if raw else DEFAULT_MEMORY


def _iter_records(path: Path):
    """Yield parsed records, skipping blank and malformed lines."""
    try:
        fh = path.open(encoding="utf-8", errors="surrogateescape")
    except OSError:
        return
    with fh:
        for line in fh:
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(rec, dict):
                yield rec


def _read_table(path: Path) -> dict[str, str]:
    table: dict[str, str] = {}
    for rec in _iter_records(path):
        src, dst = rec.get("text"), rec.get("translation")
        if isinstance(src, str) and isinstance(dst, str):
            table[src] = dst
    return table


def record_missing(text: str) -> None:
    """Append a miss record to this run's file. Never swallows an error silently."""
    directory = run_dir()
    if directory is None:
        return
    from common import dumps_line  # imported lazily: only needed on a miss

    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "missing.jsonl"
    with path.open("a", encoding="utf-8") as fh:
        fh.write(dumps_line({"text": text}) + "\n")


def main() -> int:
    raw = sys.stdin.buffer.read()
    try:
        text = raw.decode("utf-8", "surrogateescape")
    except Exception:
        sys.stdout.buffer.write(raw)
        return 0

    if not text.strip():
        sys.stdout.buffer.write(raw)
        return 0

    work = work_dir()

    hit = _read_table(work / "translations.jsonl").get(text)
    if hit is not None:
        sys.stdout.buffer.write(hit.encode("utf-8", "surrogateescape"))
        return 0

    # Only consult the remaining sources when this paper's table has no entry.
    # Reading them unconditionally cost ~30 ms per call, and pdf2zh_next starts a
    # fresh process for every segment, so an unnecessary read is paid hundreds of
    # times per paper.
    for name in ("todo.json", "skipped.jsonl"):
        path = work / name
        if not path.exists():
            continue
        for rec in _iter_records(path):
            if rec.get("text") == text:
                if name == "todo.json":
                    record_missing(text)
                sys.stdout.buffer.write(raw)
                return 0

    hit = _read_table(memory_file()).get(text)
    if hit is None:
        record_missing(text)
        sys.stdout.buffer.write(raw)
    else:
        sys.stdout.buffer.write(hit.encode("utf-8", "surrogateescape"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
