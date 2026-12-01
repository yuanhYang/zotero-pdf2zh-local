// 在 Zotero 中把译稿作为附件挂到原论文条目上。
//
// 用法
//   1. Zotero → 工具 → 开发者 → Run JavaScript
//   2. 勾选「作为异步函数执行」（Run as async function）
//   3. 修改下方 CONFIG 里的两个路径，粘贴运行
//
// 原理
//   调用 Zotero 自己的 Zotero.Attachments.importFromFile()，由 Zotero 负责
//   复制到 storage、分配 KEY、写入数据库并记账同步。这与原项目插件
//   (plugin/src/modules/pdf2zhHelper.ts 的 addAttachment) 走的是同一个 API，
//   因此不需要手动拖拽，也不会碰 zotero.sqlite。

const CONFIG = {
    // 原论文条目的 Zotero key（在 Zotero 里右键条目 → 显示所在文件夹可看到目录名，
    // 或从 URL / 首选项里查；也可写成父条目 key 7JWX8KBY 这种形式）
    parentKey: "7JWX8KBY",

    // 要挂上去的文件（绝对路径，用正斜杠或双反斜杠）
    files: [
        "F:/zotero-pdf2zh/server/manual-translate/paper-kairos/out/Hu 等 - 2026 - Kairos time-sensitive scheduling for ad-oriented ML workloads with heterogeneous time-utility funct.no_watermark.zh-CN.mono.pdf",
        "F:/zotero-pdf2zh/server/manual-translate/paper-kairos/out/Hu 等 - 2026 - Kairos time-sensitive scheduling for ad-oriented ML workloads with heterogeneous time-utility funct.no_watermark.zh-CN.dual.pdf",
    ],
};

const Zotero = Zotero || globalThis.Zotero;

const parent = Zotero.Items.getByLibraryAndKey(
    Zotero.Libraries.userLibraryID,
    CONFIG.parentKey
);

if (!parent) {
    return `找不到条目 key=${CONFIG.parentKey}，请确认库 ID 与 key 是否正确`;
}

const results = [];
for (const path of CONFIG.files) {
    const isDual = /\.dual\.pdf$/i.test(path);
    const leaf = path.split("/").pop();

    // 附件标题：沿用原项目风格（短标题 + 类型），无短标题则用类型名
    const shortTitle = parent.getField("shortTitle");
    const kind = isDual ? "双语对照" : "中文";
    const title = shortTitle ? `${shortTitle}-${kind}` : `PDF2zh-${kind}`;

    try {
        const existing = parent.getAttachments().map((id) =>
            Zotero.Items.get(id)
        ).find((a) => a && a.getField("title") === title);

        if (existing) {
            results.push(`跳过（已存在）: ${title}`);
            continue;
        }

        const attachment = await Zotero.Attachments.importFromFile({
            file: path,
            parentItemID: parent.id,
            libraryID: parent.libraryID,
            fileBaseName: leaf.replace(/\.pdf$/i, ""),
            title: title,
        });

        results.push(
            attachment && attachment.id
                ? `已添加: ${title}  (itemID=${attachment.id})`
                : `失败（importFromFile 未返回附件）: ${title}`
        );
    } catch (error) {
        results.push(`出错: ${title} — ${error}`);
    }
}

results.push(`\n条目: ${parent.getField("title")}`);
return results.join("\n");
