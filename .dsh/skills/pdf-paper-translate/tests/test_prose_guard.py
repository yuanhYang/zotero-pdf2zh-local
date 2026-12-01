#!/usr/bin/env python3
"""Regression: prose must never survive in the skip list.

The bug this pins: a long section was reclassified as "reference" by hand, so the
build reported success while that section stayed English in the PDF. Both the
detector (common.looks_like_prose) and the build guard now prevent it.
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))

from common import looks_like_prose, text_id, write_jsonl_atomic  # noqa: E402

PASS = FAIL = 0


def check(name: str, ok: bool, detail: str = "") -> None:
    global PASS, FAIL
    if ok:
        PASS += 1
        print(f"  PASS  {name}")
    else:
        FAIL += 1
        print(f"  FAIL  {name}  {detail}")


PROSE = (
    "To examine how PA%K alleviates the overestimation effect of PA and "
    "underestimation tendency of F1, we observed F{v1} varying with different PA%K "
    "thresholds K. Figure 6 shows the F{v2} for SWaT from Case 1 and the fully "
    "trained encoder-decoder when K changes in increments of 10 from 0 to 100. The "
    "F{v3} values of K {v4} and K {v5} are equal to the original F{v6} and F1."
)

BIB = (
    "Chalapathy, R.; and Chawla, S. 2019. Deep learning for anomaly detection: A "
    "survey. arXiv preprint arXiv:1901.03407. Chen, Z.; Chen, D.; Zhang, X.; Yuan, "
    "Z.; and Cheng, X. 2021. Learning Graph Structures with Transformer for "
    "Multivariate Time Series Anomaly Detection in IoT. IEEE Internet of Things "
    "Journal. Choi, K.; Yi, J.; Park, C.; and Yoon, S. 2021. Deep Learning for "
    "Anomaly Detection in Time-Series Data: Review, Analysis, and Guidelines."
)

AFFILIATION = (
    "{v1}Data Science and AI Laboratory, Seoul National University, Korea "
    "{v2}DIT Center, Samsung Electronics, Korea{v3}Ziovision, Korea{v4}Department "
    "of CSE and Education Research Team for Medical Big-data Convergence, Kangwon "
    "National University, Korea{v5}Department of Electronic and IT Media "
    "Engineering, Seoul National University of Science and Technology, Korea"
)


def main() -> int:
    print("=" * 66)
    print("prose-in-skip-list regression")
    print("=" * 66)

    print("\n[1] detector distinguishes prose from citations")
    check("running prose detected", looks_like_prose(PROSE))
    check("bibliography not prose", not looks_like_prose(BIB))
    check("affiliation block not prose", not looks_like_prose(AFFILIATION))
    check("short label not prose", not looks_like_prose("5.5 Effect of PA%K Protocol"))

    print("\n[2] build refuses to ship with prose in the skip list")
    work = Path(tempfile.mkdtemp(prefix="mt-prose-"))
    try:
        todo_text = "A reasonably long body paragraph that has a translation."
        write_jsonl_atomic(work / "todo.json", [
            {"id": text_id(todo_text), "idx": 0, "len": len(todo_text),
             "text": todo_text},
        ])
        write_jsonl_atomic(work / "src.jsonl", [
            {"id": text_id(todo_text), "t": "一段合理长度的正文段落，已经翻译。"},
        ])
        # The dropped section sits in skipped.jsonl, exactly as the bug produced.
        write_jsonl_atomic(work / "skipped.jsonl", [
            {"id": text_id(PROSE), "reason": "reference", "len": len(PROSE),
             "text": PROSE},
        ])

        import subprocess
        result = subprocess.run(
            [sys.executable, str(HERE.parent / "scripts" / "build.py"),
             "--work", str(work)],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            env={**os.environ, "PYTHONIOENCODING": "utf-8"},
        )
        check("build fails", result.returncode != 0, f"rc={result.returncode}")
        check("names the problem", "UNSKIPPED" in result.stdout, result.stdout[-300:])
        check("table not written", not (work / "translations.jsonl").exists())
    finally:
        shutil.rmtree(work, ignore_errors=True)

    print(f"\nRESULT: {PASS} passed, {FAIL} failed")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
