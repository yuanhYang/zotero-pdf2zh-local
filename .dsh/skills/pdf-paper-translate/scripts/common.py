#!/usr/bin/env python3
"""Shared helpers: content identity for segments, run isolation, byte-safe IO.

Why content hashes
------------------
Segment order is not stable across capture runs: re-parsing a PDF, changing pdf2zh
options, or a different BabelDOC version can reorder or re-split segments. Keying
translations by list index would then apply an old translation to a different
paragraph. Every record therefore carries a short hash of its exact source text,
and `build` refuses to use a translation whose hash no longer matches.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path

_PLACEHOLDER = re.compile(r"\{v\d+\}")
# Common English function words. Real prose contains these in quantity; a
# bibliography entry contains almost none, which is what separates the two.
_PROSE_WORDS = re.compile(
    r"\b(?:we|our|us|the|this|that|these|those|is|are|was|were|be|been|being"
    r"|can|could|may|might|should|would|shall|will"
    r"|and|or|but|if|then|than|because|while|where|which|who|whose|when"
    r"|from|into|over|under|between|across|for|with|without|within|by|as|at"
    r"|each|all|some|both|more|most|such|only|also|however|therefore|thus"
    r"|not|no|has|have|had|does|do|did|its|their|it|they|them)\b",
    re.IGNORECASE,
)
_CITATION_YEAR = re.compile(r"\b(?:19|20)\d{2}\b")
# "Chalapathy, R.;" / "Su et al." / "J. Smith" patterns that mark a bibliography.
_AUTHORISM = re.compile(
    r"\bet al\.|\b[A-Z][a-z'-]+,\s*(?:[A-Z]\.\s*)+(?:;|\b)"
    r"|\b[A-Z]\.\s*(?:[A-Z]\.\s*)*[A-Z][a-z]+\b")


def looks_like_prose(text: str) -> bool:
    """True when a segment reads as running prose rather than a bibliography entry.

    Used to guard the skip list: a long block of ordinary sentences must never be
    dropped as "references", because that silently removes whole sections from the
    translated PDF.
    """
    residue = _PLACEHOLDER.sub("", text).strip()
    if len(residue) < 150:
        return False

    tokens = residue.split()
    words = max(len(tokens), 1)
    prose_hits = len(_PROSE_WORDS.findall(residue))
    years = len(_CITATION_YEAR.findall(residue))
    authors = len(_AUTHORISM.findall(residue))
    # Name lists, affiliations and titles are Capitalised-Heavy; sentences are not.
    capitals = len(re.findall(r"\b[A-Z][a-z]+", residue))
    if capitals / words > 0.40:
        return False

    # A bibliography entry is dense in years and venue markers. Long descriptive
    # paper titles inside it can read like prose, so the density of citation
    # evidence outranks the prose signal.
    venues = len(re.findall(
        r"\b(?:In\s+Proceedings|Proceedings of|IEEE|ACM|arXiv|vol\.|no\.|pp\.|"
        r"Conference|Journal|Transactions|Symposium|Workshop)\b", residue))
    if years >= 5 and (venues >= 3 or authors >= 3):
        return False

    # Dense author/venue markers with many years -> bibliography.
    if authors >= 3 and years >= 2:
        return False
    # Long text that is mostly ordinary sentences -> prose.
    if prose_hits >= 8 and prose_hits / words > 0.10:
        return True
    return prose_hits > authors * 4 and prose_hits >= 10


def text_id(text: str) -> str:
    """Stable identifier for a segment: first 16 hex chars of the SHA-256."""
    return hashlib.sha256(text.encode("utf-8", "surrogateescape")).hexdigest()[:16]


def run_dir(work: Path) -> Path:
    """Directory holding per-run artefacts, isolated so stale data cannot leak in."""
    d = work / "runs"
    d.mkdir(parents=True, exist_ok=True)
    return d


def new_run(work: Path, purpose: str) -> Path:
    """Create a fresh run directory for one pipeline execution.

    Deliberately not tempfile.mkdtemp: on Windows it creates the directory with
    mode 0o700, which writes an owner-only ACL that denies every other identity.
    Under a sandbox that runs the pipeline as a different user (DSH, Codex), the
    run directory then exists but cannot be written to, and the first artefact
    write fails with PermissionError. A plain mkdir inherits the parent ACL.
    """
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%f")
    path = run_dir(work) / f"{purpose}-{stamp}-{uuid.uuid4().hex[:8]}"
    path.mkdir(parents=True, exist_ok=False)
    return path


def latest_run(work: Path, purpose: str) -> Path | None:
    runs = sorted(run_dir(work).glob(f"{purpose}-*"))
    return max(runs, key=lambda p: p.stat().st_mtime_ns) if runs else None


def read_jsonl(path: Path, *, required: bool = False) -> list[dict]:
    out: list[dict] = []
    if not required and not path.exists():
        return out
    with path.open(encoding="utf-8", errors="surrogateescape") as fh:
        for lineno, line in enumerate(fh, 1):
            line = line.strip()
            if not line:
                continue
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError as exc:
                raise ValueError(f"{path}:{lineno}: invalid JSONL") from exc
    return out


def write_json_atomic(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)


def dumps_line(rec: dict) -> str:
    """Serialise one record as a single JSONL line, keeping CJK readable.

    ``ensure_ascii=False`` keeps Chinese readable and the file ~36% smaller. The
    failure it can cause happens at the *UTF-8 encoding* step, not inside
    ``json.dumps``: a lone surrogate (produced when UTF-16LE figure labels are
    decoded with surrogateescape) survives ``json.dumps`` but cannot be encoded to
    UTF-8. So we probe the encoding and fall back to escaping only when that probe
    fails, rather than paying the readability cost for every record.
    """
    line = json.dumps(rec, ensure_ascii=False)
    try:
        line.encode("utf-8")
    except UnicodeEncodeError:
        # Writing this record as-is would fail; escape it so it stays valid JSONL.
        line = json.dumps(rec, ensure_ascii=True)
    return line


def write_jsonl_atomic(path: Path, records: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with tmp.open("w", encoding="utf-8") as fh:
        for rec in records:
            fh.write(dumps_line(rec) + "\n")
    os.replace(tmp, path)
