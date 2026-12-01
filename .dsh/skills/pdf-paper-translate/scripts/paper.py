#!/usr/bin/env python3
"""Prepare, resume, or finish one paper with the current model as translator."""
from __future__ import annotations

import argparse
import hashlib
import os
from pathlib import Path
import subprocess
import sys

from common import new_run
from run import pdf2zh_exe

HERE = Path(__file__).resolve().parent


def default_work_root() -> Path:
    for root in (HERE.parents[3], *Path.cwd().parents, Path.cwd()):
        if (root / "server" / "server.py").is_file():
            return root / "server" / "manual-translate"
    return Path.cwd() / ".pdf-paper-translate"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", type=Path)
    parser.add_argument("--work-root", type=Path)
    parser.add_argument("--pages", help="pdf2zh_next page range, for example 1-3")
    parser.add_argument("--finish", action="store_true")
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--mono-only", action="store_true")
    output.add_argument("--dual-only", action="store_true")
    args = parser.parse_args()
    pdf = args.pdf.resolve()
    if not pdf.is_file() or pdf.suffix.lower() != ".pdf":
        parser.error(f"PDF not found: {pdf}")
    if not pdf2zh_exe(Path(sys.executable)).is_file():
        parser.error("run this script with the Python environment containing pdf2zh_next")

    with pdf.open("rb") as source:
        digest = hashlib.file_digest(source, "sha256")
    digest.update(b"\0" + (args.pages or "").encode("utf-8"))
    work = (args.work_root or default_work_root()).resolve() / f"paper-{digest.hexdigest()[:24]}"
    print(f"WORK_DIR={work}", flush=True)

    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"}

    def run(script: str, *options: str) -> None:
        subprocess.run(
            [sys.executable, str(HERE / script), "--work", str(work), *options],
            env=env,
            check=True,
        )

    pipeline = ["--pdf", str(pdf), "--venv", sys.prefix]
    if args.pages:
        pipeline.extend(["--pages", args.pages])
    try:
        if not (work / "segments.jsonl").is_file():
            run("run.py", *pipeline, "--capture")
        if not all((work / name).is_file() for name in ("todo.json", "skipped.jsonl")):
            run("prepare.py")
        if not args.finish:
            return 0

        run("build.py")
        out = new_run(work, "output")
        if args.mono_only:
            pipeline.append("--mono-only")
        if args.dual_only:
            pipeline.append("--dual-only")
        run("run.py", *pipeline, "--out", str(out))
        for path in sorted(out.glob("*.pdf")):
            print(f"OUTPUT_PDF={path}")
    except subprocess.CalledProcessError as exc:
        return exc.returncode
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
