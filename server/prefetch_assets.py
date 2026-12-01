#!/usr/bin/env python3
"""预下载 babeldoc 的资源，避免首次翻译时长时间等待。

背景
----
pdf2zh_next 启动时会先调用 babeldoc 的 warmup()，下载排版所需的字体、
CID cmap、tiktoken 编码表和版面模型，总计约 336 MB。缓存命中后 warmup
只需 1.2 秒；未命中时则要几分钟，且每个新环境都要重来一次。

用法
----
  python prefetch_assets.py              # 直接下载并报告结果
  python prefetch_assets.py --check      # 只看缓存现状，不下载

缓存位置
--------
Windows 下为 %USERPROFILE%\\.cache\\babeldoc，由 babeldoc 自己决定，
此处不覆盖，以免与服务端实际使用的路径不一致。
"""
from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")


def cache_root() -> Path:
    override = os.environ.get("BABELDOC_CACHE_DIR")
    if override:
        return Path(override)
    if os.name == "nt":
        return Path(os.path.expanduser("~/.cache/babeldoc"))
    return Path(os.environ.get("XDG_CACHE_HOME", os.path.expanduser("~/.cache"))) / "babeldoc"


def size_of(path: Path) -> tuple[int, int]:
    """(file count, total bytes)"""
    if not path.exists():
        return 0, 0
    files = [p for p in path.rglob("*") if p.is_file()]
    return len(files), sum(p.stat().st_size for p in files)


def report(root: Path) -> None:
    print(f"缓存目录: {root}")
    if not root.exists():
        print("  尚不存在")
        return
    for name in ("fonts", "models", "cmap", "tiktoken"):
        n, b = size_of(root / name)
        print(f"  {name:<10} {n:>4} 个文件  {b / 1024 / 1024:>8.1f} MB")
    n, b = size_of(root)
    print(f"  {'合计':<10} {n:>4} 个文件  {b / 1024 / 1024:>8.1f} MB")


def reexec_in_next_venv(argv: list[str]) -> int | None:
    """Re-run under the pdf2zh_next venv when babeldoc is missing here.

    babeldoc ships with pdf2zh_next, not with the server's own environment, so
    running this from server\\venv fails with "No module named 'babeldoc'". Rather
    than make the caller pick the right interpreter, hop into the next venv once.
    """
    here = Path(__file__).resolve().parent
    candidate = here / "zotero-pdf2zh-next-venv" / "Scripts" / "python.exe"
    if not candidate.exists():
        return None
    if Path(sys.executable).resolve() == candidate.resolve():
        return None

    import subprocess
    print(f"切换到 pdf2zh_next 环境: {candidate}")
    return subprocess.run([str(candidate), str(Path(__file__).resolve()), *argv]).returncode


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true",
                    help="only report the cache, do not download")
    ap.add_argument("--quiet", action="store_true",
                    help="print one line: OK when the cache is already complete")
    args = ap.parse_args()

    root = cache_root()
    if args.check:
        report(root)
        return 0

    try:
        from babeldoc.assets.assets import warmup
    except ImportError:
        code = reexec_in_next_venv(["--quiet"] if args.quiet else [])
        if code is None:
            if not args.quiet:
                print("无法导入 babeldoc，且未找到 zotero-pdf2zh-next-venv。")
            return 2
        return code

    # httpx parses no_proxy literally; a bracketed IPv6 entry makes it raise
    # InvalidURL("Invalid port: ':1]'"), which aborts the download outright.
    for key in ("no_proxy", "NO_PROXY"):
        raw = os.environ.get(key)
        if raw:
            os.environ[key] = ",".join(
                p.replace("[", "").replace("]", "").strip()
                for p in raw.split(",") if p.strip()
            )

    if not args.quiet:
        print("正在预热 babeldoc 资源（首次约需数分钟，之后为秒级）...")
    t0 = time.time()
    try:
        warmup()
    except Exception as e:
        print(f"预热失败: {type(e).__name__}: {e}")
        return 1

    elapsed = time.time() - t0
    if args.quiet:
        print(f"  资源就绪（{elapsed:.1f}s）")
        return 0

    print(f"完成，用时 {elapsed:.1f}s")
    print()
    report(root)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
