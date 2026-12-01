#!/usr/bin/env python3
"""生成一段 Zotero「Run JavaScript」脚本，把译稿一键挂为附件。

为什么不直接写数据库
--------------------
原项目挂附件走的是 Zotero 自己的 API：

    Zotero.Attachments.importFromFile({file, parentItemID, ...})

它内部完成「复制到 storage → 分配 KEY → 插 itemAttachments → 记账同步」。
这个 API 只在 Zotero 进程内可用，外部 Python 调不到——这也是原项目把这一步
放在插件里的原因。

手写 zotero.sqlite 不可行：需要同时维护 items / itemData / itemAttachments /
syncedSettings，任一不一致都可能让库打不开。所以本脚本只生成一段 JS，
由 Zotero 自己执行导入，既不碰数据库也不用手工拖拽。

用法
----
  python attach_to_zotero.py --work <work> --parent-key 7JWX8KBY --out attach.js
  然后在 Zotero：工具 → 开发者 → Run JavaScript，粘贴运行。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

TEMPLATE = r"""// 由 pdf-paper-translate 生成 —— 在 Zotero 中运行以挂载译稿附件
// 工具 → 开发者 → Run JavaScript，勾选「作为异步函数执行」，粘贴运行
const CONFIG = {
    parentKey: __PARENT_KEY__,
    files: [
__FILES__
    ],
};

const parent = Zotero.Items.getByLibraryAndKey(
    Zotero.Libraries.userLibraryID, CONFIG.parentKey);
if (!parent) return `找不到条目 key=${CONFIG.parentKey}`;

const out = [];
for (const path of CONFIG.files) {
    const isDual = /\.dual\.pdf$/i.test(path);
    const leaf = path.split('/').pop();
    const shortTitle = parent.getField('shortTitle');
    const kind = isDual ? '双语对照' : '中文';
    const title = shortTitle ? `${shortTitle}-${kind}` : `PDF2zh-${kind}`;
    try {
        const dup = parent.getAttachments().map((id) => Zotero.Items.get(id))
            .find((a) => a && a.getField('title') === title);
        if (dup) { out.push(`跳过（已存在）: ${title}`); continue; }
        const att = await Zotero.Attachments.importFromFile({
            file: path,
            parentItemID: parent.id,
            libraryID: parent.libraryID,
            fileBaseName: leaf.replace(/\.pdf$/i, ''),
            title: title,
        });
        out.push(att && att.id
            ? `已添加: ${title}  (itemID=${att.id})`
            : `失败: ${title}`);
    } catch (e) {
        out.push(`出错: ${title} — ${e}`);
    }
}
out.push(`\n条目: ${parent.getField('title')}`);
return out.join('\n');
"""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    ap.add_argument("--pdf-dir", type=Path,
                    help="directory with PDFs from a verified generation run")
    ap.add_argument("--parent-key", required=True,
                    help="Zotero item key of the paper (parent item)")
    ap.add_argument("--out", default=None,
                    help="write the JS here instead of stdout")
    args = ap.parse_args()

    work = Path(args.work).resolve()
    out_dir = args.pdf_dir.resolve() if args.pdf_dir else work / "out"
    pdfs = sorted(out_dir.glob("*.pdf")) if out_dir.is_dir() else []
    if not pdfs:
        print(f"[attach] no PDFs in {out_dir}")
        return 2

    lines = ",\n".join(
        f"        {json.dumps(p.as_posix(), ensure_ascii=False)}" for p in pdfs
    )
    js = (TEMPLATE
          .replace("__PARENT_KEY__", json.dumps(args.parent_key))
          .replace("__FILES__", lines))

    if args.out:
        Path(args.out).write_text(js, encoding="utf-8")
        print(f"[attach] 已生成 {args.out}")
        print("[attach] Zotero → 工具 → 开发者 → Run JavaScript")
        print("         勾选「作为异步函数执行」，粘贴该文件内容运行")
    else:
        print(js)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
