# Zotero PDF2zh 本地改版

本项目提供两种翻译论文 PDF 的方式：

| 方式 | 适合的场景 | 译文从哪里来 | 结果如何进入 Zotero |
|---|---|---|---|
| **论文翻译 skill** | 在 DeepSeek Harness 或 Codex 对话中指定论文和输出格式 | 当前对话的模型批量翻译，`pdf2zh_next` 负责拆分和排版 | 可经 Zotero 本地 API 自动挂到原论文条目，也可手动导入 |
| **Zotero 插件 + Server** | 在 Zotero 右键菜单中直接翻译 | 插件中选择的翻译服务 | 翻译完成后由插件添加附件 |

两种方式都可以生成纯中文版和中英对照版，但配置和使用流程不同。skill 不需要启动本项目的 Server；Zotero 插件的右键翻译需要 Server 和插件内配置的翻译服务。

skill 使用 `pdf2zh_next --clitranslator` 接收模型预先写好的译文，无须另配翻译 API Key。Codex 或其他模型本身是否收费取决于所使用的服务；首次安装或运行时也可能需要联网下载依赖和模型资源。

上游插件的完整说明见 [README.upstream.md](README.upstream.md)。本改版使用本机环境，不包含 Docker 部署文件；上游说明中涉及 Docker 的章节仅供参考。

## 一、准备环境

以下命令以 Windows PowerShell 为例，从项目根目录执行。先安装 Zotero、Python 3.12 和 [uv](https://docs.astral.sh/uv/)，或使用已有的相应环境。项目目录可以位于任意位置，命令中的 `$PWD` 指当前项目根目录。

### 翻译引擎环境

skill 需要包含 `pdf2zh_next` 和 PyMuPDF 的 Python 环境。已有 `server\zotero-pdf2zh-next-venv` 时可以直接使用；没有时可创建：

```powershell
$Project = $PWD.Path
$EngineEnv = Join-Path $Project 'server\zotero-pdf2zh-next-venv'

uv venv "$EngineEnv" --python 3.12
uv pip install --python "$EngineEnv\Scripts\python.exe" 'pdf2zh_next>=2.9.0,<3.0.0' 'bitstring<5' PyMuPDF pypdf
```

这个环境与运行 Server 的 `server\venv` 是两个不同环境。通过项目 Server 管理环境时，也可以使用其创建的翻译引擎环境；默认配置示例见 [server/config/venv.json.example](server/config/venv.json.example)。

### 将 skill 安装到 Codex

项目中的 skill 位于 [.dsh/skills/pdf-paper-translate](.dsh/skills/pdf-paper-translate)。如 Codex 尚未发现它，可将其复制到当前用户的 Codex skills 目录：

```powershell
$Source = Join-Path $PWD.Path '.dsh\skills\pdf-paper-translate'
$Installed = Join-Path $env:USERPROFILE '.codex\skills\pdf-paper-translate'
$InstalledScripts = Join-Path $Installed 'scripts'
New-Item -ItemType Directory -Force -Path $InstalledScripts | Out-Null
Copy-Item -LiteralPath "$Source\SKILL.md" -Destination $Installed -Force
Copy-Item -Path "$Source\scripts\*" -Destination $InstalledScripts -Force
```

这是复制操作；日后修改项目中的 skill 后，需要重新同步到安装目录才能供已安装的版本使用。上述命令保留安装目录中已有的翻译记忆文件。重启或重新打开 Codex 会话后，可让 Codex 使用 `pdf-paper-translate`。项目内的 [SKILL.md](.dsh/skills/pdf-paper-translate/SKILL.md) 是面向助手的完整执行流程。

## 二、在 DeepSeek Harness 或 Codex 中翻译论文

在 DeepSeek Harness 中打开本项目工作区，使用 [.dsh/skills/pdf-paper-translate](.dsh/skills/pdf-paper-translate)。Codex 可以使用上一节安装的同一份技能。给出附件、路径或工作区内可唯一定位的论文名即可。

> 把工作区里的 Kairos 论文翻成中文，只给我左右并排的中英对照 PDF。

> 翻译这篇论文，然后把译文挂回 Zotero 的同一条目下。

当前会话的模型会使用技能提取段落、翻译、校验并生成 PDF。默认生成纯中文版及中英对照版。中断时用同一份 PDF 和相同页码范围继续，技能会从已保存的译文之后接着处理。模型调用使用当前会话所配置的模型服务。

| 输出文件 | 含义 |
|---|---|
| `*.mono.pdf` | 纯中文版 |
| `*.dual.pdf` | 默认左右双栏：原文与中文并排 |
| `*.LR_dual.pdf` | 明确标记为左右双栏的中英对照 |
| `*.TB_dual.pdf` | 原文和译文逐页交替的中英对照 |

生成双栏和纯中文版时，skill 使用同一份译文表；`--mono-only` 只生成纯中文版。它们不是分别翻译两遍。PDF 中的原文页保留原始语言，中文页使用相同的翻译结果。

默认处理规则是翻译正文和图注，保留公式、图内文字及参考文献。参考文献过滤依赖文本特征，图中文字是否需要跳过要结合原图判断；相同文本若同时出现在正文和图内，当前按文本查表的方式无法单独区分这两个位置。

## 三、手动运行 skill 脚本

这部分适用于需要自行控制每一步的用户。脚本不会自动调用模型生成译文：第 3 步必须由 Codex 或人工写入中文译文。

全流程由 `paper.py` 串起来，不用再手动拼接 `run.py`/`prepare.py`/`build.py`。先在 PowerShell 中设置路径：

```powershell
$Project = $PWD.Path
$Skill = Join-Path $Project '.dsh\skills\pdf-paper-translate'
$Venv = Join-Path $Project 'server\zotero-pdf2zh-next-venv'
$Py = Join-Path $Venv 'Scripts\python.exe'
$Pdf = 'D:\papers\paper.pdf'
```

如需使用已安装的 skill，将 `$Skill` 改为安装目录即可。用当前用户本机实际存在的环境替换 `$Venv`。

### 1. 提取并筛选段落

```powershell
& $Py "$Skill\scripts\paper.py" "$Pdf"
```

脚本先采集全部段落，再分类，并打印 `WORK_DIR=...`。同一份 PDF 加相同页码范围会复用已有拆分和译文，中断后用同样参数重跑即可续做。工作目录默认在 `server\manual-translate\paper-<内容哈希>`，也可用 `--work-root` 指定。

拿到工作目录后分批通读：

```powershell
& $Py "$Skill\scripts\show.py" --work "<WORK_DIR>" --start 0 --count 120
& $Py "$Skill\scripts\prepare.py" --work "<WORK_DIR>" --show-skipped
```

`show.py` 以 `###内容ID|字符数` 开头显示每段原文，继续查看下一批时把 `--start` 改为 `120`、`240`。`prepare.py` 会把可能不需要翻译的段落写入 `skipped.jsonl`，其余写入 `todo.json`。

自动分类只能处理数字、占位符、许可证页脚和参考文献。**图内文字必须对着原图人工确认**：把每页渲染成 PNG 逐页对照 `--show-skipped` 的预览，再把要保留原文的内容 ID 一次性传进去：

```powershell
& $Py "$Skill\scripts\prepare.py" --work "<WORK_DIR>" --skip-ids '图内文字ID1,图内文字ID2'
& $Py "$Skill\scripts\prepare.py" --work "<WORK_DIR>" --restore '误跳过的ID'
```

经验判断：算法伪代码块、图内轴标/图例、数据集与方法名、表格纯数字行保留英文；图注（`Figure N:`）、表题（`Table N:`）、章节标题、算法标题、附录正文和 prompt 文本需要翻译。

### 2. 写入中文译文

按内容 ID 写入 `<WORK_DIR>\src.jsonl`，每行一个 JSON 对象，UTF-8 编码：

```jsonl
{"id": "这里填写show.py显示的ID", "t": "这里填写对应的中文译文。"}
```

- ID 使用 `show.py` 显示的内容 ID，不使用段落序号；序号会随重新拆分变化。
- 原文中的 `{v1}`、`{v2}` 等占位符要按原有顺序和数量保留。这是最常见的报错来源：语序变了容易把占位符写反。
- 保留引用标记、数字和必要的专有名词。
- 条目多时写一个生成 `src.jsonl` 的小脚本，比手敲 JSONL 安全。

### 3. 校验并生成 PDF

```powershell
& $Py "$Skill\scripts\paper.py" "$Pdf" --finish
```

脚本先 `build.py` 校验（缺失、占位符顺序与数量、引用标记、内容 ID 是否匹配、明显未翻译、跳过硬长正文），再生成 PDF 并验证。报错时按输出中的 ID 改 `src.jsonl` 后重跑。

只需要一种格式时加 `--mono-only` 或 `--dual-only`。正常生成时脚本会自行验证。退出码 `0` 表示完成并通过验证；`1` 表示生成或验证失败、不完整；`2` 表示参数、文件或翻译计划等前置条件有问题。成功时逐行输出 `OUTPUT_PDF=`。

**验证通过不等于版面正确**，生成后要渲染输出页抽查首尾页和图表页：

| 现象 | 原因 | 处理 |
|---|---|---|
| 长 URL 被逐字竖排 | 中文行宽下 pdf2zh 对超长 token 逐字断行 | 在 URL 中插入空格分段，如 `https:// github.com/ Org/ Repo` |
| 表格文字压到下一行 | 该表行距极小（约 14pt），中文字身撑满 | 这类表的表头和参数名保留英文（`Chunk size`、`Parameter`、`Value`） |
| 中文页留白变多 | 译文比原文短 | 正常现象，不影响阅读 |

工作目录中较重要的文件：

| 文件 | 用途 |
|---|---|
| `segments.jsonl` | 从 PDF 提取的原始文本段 |
| `todo.json` / `skipped.jsonl` | 待译和跳过的段落 |
| `src.jsonl` | 按内容 ID 保存的中文译文 |
| `translations.jsonl` | 构建后供排版管线查询的译文表 |
| `runs/run-*/` | 每次生成的输出目录，`OUTPUT_PDF` 就在这里 |

修改译文或重新生成另一种格式时，保留并复用同一工作目录，只重跑 `--finish`，不必重新采集。

## 四、将 skill 的结果添加到 Zotero

生成 PDF 只会写入输出目录，**不会自动创建 Zotero 附件**。希望助手添加时，请在请求中明确说“添加到 Zotero 的原论文条目”。

### 方式一：本地 API 直接挂载（推荐）

Zotero 打开并允许本地 API 时，`zotero_attach.py` 可以一次命令完成挂载：

```powershell
# 先预演，确认要挂到哪个条目、会生成什么标题
& $Py "$Skill\scripts\zotero_attach.py" "<输出目录>\*.pdf" --find "论文标题片段" --dry-run
& $Py "$Skill\scripts\zotero_attach.py" "<输出目录>\*.pdf" --find "论文标题片段"
```

脚本会自动读取 Zotero 的 profile、数据目录和 `localAPI/serverID`，复用已授权的 API key，按 `-双语对照` / `-中文` 后缀命名附件标题，并跳过已存在的同名附件。也可以用 `--parent-key` 直接指定条目 key。

前置条件：Zotero 正在运行，且「设置 → 高级 → 允许其他应用与 Zotero 通信」已开启。开发过程中踩到的几个要求都已封装在脚本里——每个写入请求都要带 `Zotero-Server-ID`，上传要先用表单提交 `md5`/`filename`/`filesize`/`mtime` 拿上传键（必须带 `If-None-Match: *`），再单独传字节，最后注册。

### 方式二：手动导入

在 Zotero 中展开原论文条目，把 `*.mono.pdf`、`*.dual.pdf` 拖到该论文条目上，或用添加附件功能选文件。建议的附件标题：

| 格式 | 建议的 Zotero 附件标题 |
|---|---|
| 纯中文 | `论文短标题-中文` |
| 左右双栏 | `论文短标题-双语对照` |

### 方式三：生成 JS 脚本在 Zotero 内执行

本地 API 不可用时退回这个方案：

```powershell
& $Py "$Skill\scripts\attach_to_zotero.py" --work "<WORK_DIR>" --pdf-dir "<输出目录>" --parent-key <父条目KEY> --out attach.js
```

然后在 Zotero **工具 → 开发者 → Run JavaScript**，勾选“作为异步函数执行”，粘贴运行。

三种方式都只用 Zotero 自己的接口，**不要直接改写 `zotero.sqlite`**。挂载后要核对 Zotero 里实际出现的附件、尤其是文件大小与本地产物一致——建条目成功不代表文件已经上传。

若 PDF 已导入但标题不易识别，可运行 [zotero_titles.js](.dsh/skills/pdf-paper-translate/scripts/zotero_titles.js) 批量改标题；它只改已存在附件的标题，不负责导入。

## 五、使用 Zotero 插件右键翻译

这种方式使用插件所选的翻译服务，不会自动使用 Codex 对话中生成的译文。

1. 在 Zotero 的 **工具 → 插件** 中安装项目提供的 XPI，例如 [zotero-pdf-2-zh-v4.1.7.xpi](zotero-pdf-2-zh-v4.1.7.xpi)。插件未生效时重启 Zotero。
2. 双击 [server/start-pdf2zh.bat](server/start-pdf2zh.bat)。已有 `server\venv` 时选 `1`；已安装 uv、希望由 uv 管理服务端依赖时选 `2`。保持服务窗口运行，默认地址为 `http://127.0.0.1:8890`。
3. 在 Zotero 的 PDF2zh 插件设置中检查 Server 连接，选择翻译引擎和翻译服务。需要 API 的服务还须配置并启用对应的 Key、模型等信息。
4. 右键论文条目或 PDF 附件，在 PDF2zh 菜单中选择“翻译 PDF”或“双语对照”。前者使用插件设置的默认输出格式；后者生成左右对照文件。也可多选条目批量翻译。
5. 翻译结束后，在原论文条目下查看插件添加的附件。

服务端的 `server\venv` 仅用于启动 Server；插件所用的翻译引擎还需要单独的引擎环境。服务配置、远程部署和更多翻译选项见 [上游安装与使用说明](README.upstream.md#安装说明)。

## 六、与上游 Zotero 插件协作的不足和待完善项

目前可以把 skill 生成的 PDF 添加到上游插件使用的同一篇 Zotero 论文下，也可以分别使用插件的右键翻译。两者使用 `pdf2zh_next` 排版，但**插件的右键菜单还不能直接启动这套 Codex skill 流程**。

| 当前不足 | 需要完善的内容 |
|---|---|
| 右键操作不会把论文交给 Codex 翻译 | 在插件与 Server 之间加入明确的任务入口，把 PDF、论文或附件标识、输出格式等信息交给 skill 工作流程。保留现有翻译服务选项。 |
| 段落提取、Codex 翻译和 PDF 生成之间缺少自动衔接 | 建立任务调度和结果回传机制，依次完成提取、翻译、构建和排版。需先确定可用的 Codex 调用方式；当前对话不会自动监听 Zotero 任务。 |
| skill 输出后需要另行导入 Zotero | 将生成结果返回给插件，复用插件的附件导入逻辑，挂到发起任务的原论文下，并按纯中文或双栏格式设置附件标题。 |
| 插件界面无法展示 skill 的完整进度 | 对接现有任务状态，展示提取、翻译、生成、导入等阶段，以及失败原因、取消或重试结果，避免显示完成但附件实际未添加。 |
| 图内文字和参考文献的筛选仍需要人工确认 | 改善图注、图内标签和参考文献的识别。当前按文本内容查表，相同文字出现在正文和图中时无法分别处理，需要版面位置等信息才能解决。 |
| 译文表与插件服务的缓存没有统一管理 | 明确每篇论文的工作目录和译文复用方式，让纯中文版和双栏版共享同一份译文，同时避免引擎缓存覆盖新译文。 |
| 与上游不同版本插件的联动尚未验证 | 确定并验证插件与 Server 的请求、任务状态和文件返回协议；如需扩展协议，明确兼容的上游版本和安装方式。 |

预期流程是：**Zotero 右键提交任务 → Server 接收并调度 Codex 翻译 → 生成所选格式 → 插件将附件添加到原论文**。这是一项待开发功能；现有 `clitranslator` 配置和插件附件导入代码只是其中的基础，不能单独完成上述流程。

## 七、缓存与常见问题

- **纯中文版和双栏版用的是同一份译文吗？** skill 的默认生成流程使用同一份 `translations.jsonl`。重新排版时可复用它；切换格式不需要重新翻译。
- **引擎缓存会影响结果吗？** skill 的采集和生成都使用 `--ignore-cache`，跳过引擎翻译缓存的读取和写入，不会删除已有缓存。
- **翻译记忆是什么？** skill 可选地使用自身目录的 `memory.jsonl`，或由 `MT_MEMORY` 指定的文件。`memory.py merge --work "$Work"` 将已构建的译文合并到记忆；跨论文复用通常有限，同一论文重做时更有用。`build.py` 默认仍要求待译列表中的译文完整。
- **为什么 PDF 还没出现在 Zotero？** skill 生成文件与 Zotero 导入是两步；确认已明确请求添加，或按第四节用 `zotero_attach.py` 挂载。插件右键翻译则由插件负责挂附件。
- **`zotero_attach.py` 报 serverID 或 401/428 怎么办？** serverID 每次重装 Zotero 都会变，脚本已改为从 `zotero.sqlite` 现读；401 说明本地 API 没有可用 key，428 说明缺 `If-None-Match`/`Zotero-Server-ID`。先确认「设置 → 高级 → 允许其他应用与 Zotero 通信」已开启。
- **为什么图内文字或参考文献仍是英文？** 这是默认保留规则；图注和正文应翻译。PDF 字体或版面复杂时仍可能出现排版或字符问题。
- **提示乱码、缺失或占位符不一致怎么办？** 根据 `build.py` 输出的内容 ID 回到原文和 `src.jsonl` 修正，重新构建后再生成。不要将 `�` 这样的替换字符写进译文。
- **Server 无法启动或插件连接失败怎么办？** 先确认已选择可用的启动模式、服务窗口仍在运行，以及插件中地址和端口与 Server 一致；默认端口是 `8890`。

## 相关项目

本项目基于 [Zotero PDF2zh](https://github.com/guaguastandup/zotero-pdf2zh)，并使用 [PDF2zh](https://github.com/Byaidu/PDFMathTranslate)、[PDF2zh_next](https://github.com/PDFMathTranslate-next/PDFMathTranslate-next) 和 [BabelDOC](https://github.com/funstory-ai/BabelDOC)。项目遵循原项目的 AGPL 协议。
