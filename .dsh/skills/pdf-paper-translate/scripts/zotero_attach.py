#!/usr/bin/env python3
"""把译稿 PDF 挂到 Zotero 论文条目下，走 Zotero 本地 API。

为什么优先走本地 API
--------------------
Zotero 的「Run JavaScript」方案（见 attach_to_zotero.py）需要人工打开
工具 → 开发者 → 粘贴执行。本地 API 打开时，同样的挂载可以一次命令完成，
且仍然只用 Zotero 自己的接口，不直接改 zotero.sqlite。

上传是三步握手，缺一个头就会失败
--------------------------------
  1. POST /items                   建 attachment 条目（linkMode=imported_file）
  2. POST /items/<key>/file        表单提交 md5/filename/filesize/mtime
                                   必须带 If-None-Match: *，否则 428
  3. POST /api/local/uploads/<上传键>  直接 POST 文件字节（此端点不需要 API key）
  4. POST /items/<key>/file        表单 upload=<上传键> 注册，移动进 storage

注意事项
--------
* 每个写入请求都要带 `Zotero-Server-ID`，值是 zotero.sqlite 里
  settings 表的 localAPI/serverID。重装 Zotero 后会变，所以每次现读。
* 本地 API 的写操作要 API key；本脚本从 profile 的 localAPIKeys.json
  取一个已授权的 key，也可用 --api-key 指定。
* 写操作要求「工具 → 设置 → 高级 → 允许其他应用与 Zotero 通信」已打开
  （prefs 里的 httpServer.localAPI.enabled）。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import mimetypes
import sqlite3
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

BASE = "http://127.0.0.1:23119"


# ------------------------------------------------------------------ discovery
def profile_dir() -> Path | None:
    """Locate the active Zotero profile directory."""
    candidates = [
        Path.home() / ".zotero" / "zotero",
        Path.home() / "Library" / "Application Support" / "Zotero" / "Profiles",
    ]
    appdata = Path.home() / "AppData" / "Roaming" / "Zotero" / "Zotero"
    if appdata.is_dir():
        candidates.insert(0, appdata)
    for root in candidates:
        if (root / "prefs.js").is_file():
            return root
        if (root / "profiles.ini").is_file():
            for line in (root / "profiles.ini").read_text(
                    encoding="utf-8", errors="replace").splitlines():
                if line.startswith("Path="):
                    candidate = (root / line[5:].strip()).resolve()
                    if (candidate / "prefs.js").is_file():
                        return candidate
    return None


def data_dir(override: Path | None = None) -> Path:
    """Zotero data directory, i.e. the one holding zotero.sqlite and storage/."""
    if override:
        return override
    profile = profile_dir()
    if profile and (profile / "prefs.js").is_file():
        text = (profile / "prefs.js").read_text(encoding="utf-8", errors="replace")
        use_dir = 'user_pref("extensions.zotero.useDataDir", true)' in text
        for line in text.splitlines():
            if line.startswith('user_pref("extensions.zotero.dataDir"'):
                raw = line.split(",", 1)[1].strip().rstrip(");").strip().strip('"')
                if use_dir and raw:
                    return Path(raw.replace("\\\\", "\\"))
    return Path.home() / "Zotero"


def server_id(db: Path) -> str:
    con = sqlite3.connect(f"file:{db.as_posix()}?mode=ro&immutable=1", uri=True)
    try:
        row = con.execute(
            "SELECT value FROM settings WHERE setting='localAPI' AND key='serverID'"
        ).fetchone()
        return row[0] if row else ""
    finally:
        con.close()


def api_key(override: str | None = None) -> str:
    """Reuse an already authorised local-API key from the profile."""
    if override:
        return override
    profile = profile_dir()
    if not profile:
        return ""
    path = profile / "localAPIKeys.json"
    if not path.is_file():
        return ""
    try:
        keys = json.loads(path.read_text(encoding="utf-8")).get("keys", [])
    except (json.JSONDecodeError, OSError):
        return ""
    for entry in keys:
        if entry.get("remember") and entry.get("key"):
            return entry["key"]
    return keys[0]["key"] if keys and keys[0].get("key") else ""


# ---------------------------------------------------------------------- http
class Client:
    def __init__(self, sid: str, key: str):
        self.sid = sid
        self.key = key

    def call(self, method: str, path: str, *, body: bytes | None = None,
             content_type: str | None = None, extra: dict[str, str] | None = None,
             auth: bool = True) -> tuple[int, bytes]:
        request = urllib.request.Request(BASE + path, data=body, method=method)
        request.add_header("Zotero-API-Version", "3")
        request.add_header("Zotero-Server-ID", self.sid)
        if auth and self.key:
            request.add_header("Zotero-API-Key", self.key)
        if content_type:
            request.add_header("Content-Type", content_type)
        for name, value in (extra or {}).items():
            request.add_header(name, value)
        try:
            with urllib.request.urlopen(request, timeout=300) as response:
                return response.status, response.read()
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read()


def find_parent(client: Client, query: str) -> str | None:
    """Resolve an item key from a title fragment or DOI."""
    status, body = client.call(
        "GET", "/api/users/0/items/top?limit=25&q=" + urllib.parse.quote(query))
    if status != 200:
        return None
    items = json.loads(body)
    for item in items:
        data = item.get("data", {})
        haystack = " ".join(str(data.get(f, "")) for f in ("title", "DOI", "shortTitle"))
        if query.lower() in haystack.lower():
            return item["key"]
    return items[0]["key"] if len(items) == 1 else None


def child_titles(client: Client, parent: str) -> set[str]:
    status, body = client.call("GET", f"/api/users/0/items/{parent}/children?limit=100")
    if status != 200:
        return set()
    return {c.get("data", {}).get("title") for c in json.loads(body)
            if c.get("data", {}).get("itemType") == "attachment"}


def attach(client: Client, parent: str, pdf: Path, title: str) -> str:
    data = pdf.read_bytes()
    md5 = hashlib.md5(data).hexdigest()
    content_type = mimetypes.guess_type(pdf.name)[0] or "application/pdf"

    status, body = client.call("POST", "/api/users/0/items",
                               body=json.dumps([{
                                   "itemType": "attachment",
                                   "parentItem": parent,
                                   "linkMode": "imported_file",
                                   "title": title,
                                   "filename": pdf.name,
                                   "contentType": content_type,
                               }]).encode("utf-8"),
                               content_type="application/json")
    if status != 200:
        return f"建条目失败 status={status} {body[:160]!r}"
    key = json.loads(body).get("success", {}).get("0")
    if not key:
        return f"建条目失败 {body[:160]!r}"

    form = urllib.parse.urlencode({
        "md5": md5,
        "filename": pdf.name,
        "filesize": str(len(data)),
        "mtime": str(int(pdf.stat().st_mtime * 1000)),
        "contentType": content_type,
    }).encode()
    status, body = client.call("POST", f"/api/users/0/items/{key}/file", body=form,
                               content_type="application/x-www-form-urlencoded",
                               extra={"If-None-Match": "*"})
    if status != 200:
        return f"申请上传失败 status={status} {body[:160]!r}"
    info = json.loads(body)
    if info.get("exists"):
        return f"文件已存在 key={key}"
    upload_key = info["uploadKey"]

    status, body = client.call("POST", f"/api/local/uploads/{upload_key}",
                               body=data, content_type=content_type, auth=False)
    if status not in (200, 201, 204):
        return f"上传字节失败 status={status} {body[:160]!r}"

    status, body = client.call(
        "POST", f"/api/users/0/items/{key}/file",
        body=urllib.parse.urlencode({"upload": upload_key}).encode(),
        content_type="application/x-www-form-urlencoded",
        extra={"If-None-Match": "*"})
    if status != 204:
        return f"注册失败 status={status} {body[:160]!r}"
    return f"已添加 key={key}"


# ---------------------------------------------------------------------- main
def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pdf", nargs="+", type=Path)
    ap.add_argument("--parent-key", help="Zotero key of the paper item")
    ap.add_argument("--find", help="title fragment or DOI, resolved to a key")
    ap.add_argument("--mono-suffix", default="-中文")
    ap.add_argument("--dual-suffix", default="-双语对照")
    ap.add_argument("--title", help="explicit attachment title (single PDF only)")
    ap.add_argument("--data-dir", type=Path, help="Zotero data directory")
    ap.add_argument("--api-key", help="local API key (default: reuse from profile)")
    ap.add_argument("--skip-existing", action="store_true", default=True)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    db = data_dir(args.data_dir) / "zotero.sqlite"
    if not db.is_file():
        print(f"[attach] zotero.sqlite not found: {db}")
        return 2
    sid = server_id(db)
    if not sid:
        print(f"[attach] no localAPI serverID in {db}; enable the local API first")
        return 2
    key = api_key(args.api_key)
    if not key:
        print("[attach] no local API key found; pass --api-key")
        return 2
    print(f"[attach] serverID={sid}")

    client = Client(sid, key)
    parent = args.parent_key
    if not parent and args.find:
        parent = find_parent(client, args.find)
        if not parent:
            print(f"[attach] no item matched {args.find!r}")
            return 2
        print(f"[attach] matched key={parent}")
    if not parent:
        print("[attach] need --parent-key or --find")
        return 2

    existing = child_titles(client, parent)
    status, body = client.call("GET", f"/api/users/0/items/{parent}")
    parent_title = json.loads(body).get("data", {}).get("shortTitle", "") if status == 200 else ""
    if status == 200 and not parent_title:
        parent_title = json.loads(body).get("data", {}).get("title", "")

    results = []
    for pdf in args.pdf:
        pdf = pdf.resolve()
        if not pdf.is_file():
            results.append((pdf.name, "文件不存在"))
            continue
        name = pdf.name
        if args.title and len(args.pdf) == 1:
            title = args.title
        elif ".dual." in name:
            title = f"{parent_title}{args.dual_suffix}".strip()
        elif ".mono." in name:
            title = f"{parent_title}{args.mono_suffix}".strip()
        else:
            title = name
        if title in existing:
            results.append((title, "已存在，跳过"))
            continue
        if args.dry_run:
            size = pdf.stat().st_size
            results.append((title, f"DRY-RUN 将上传 {size} 字节（未写入 Zotero）"))
            continue
        results.append((title, attach(client, parent, pdf, title)))

    print()
    for title, message in results:
        print(f"  {message}  <-  {title}")
    return 0 if all("失败" not in m for _, m in results) else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
