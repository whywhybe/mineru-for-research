# ![MinerU for Research — Document Parsing · Close Reading · Project Libraries](assets/mineru-for-research.png)

<p align="center">
  <a href="README.en.md">English</a> &nbsp;·&nbsp; <strong>简体中文</strong>
</p>

**MinerU for Research** 是一款面向科研阅读的 **Codex Skill**。用它精读论文、对照代码与实验数据，把结论和出处留在项目文献库里。下次打开项目，你可以查到上次读的是哪一版、读到了哪里，还有哪些问题没核实。

- **一次解析，跨项目复用**。只要 PDF 内容和解析参数一致，各项目就能共享已校验的解析结果，分别管理文献、笔记和阅读进度。
- **引用可追溯到原始版本**。即使本地 PDF 被替换，只要已校验的缓存完整，仍可离线找回当时解析的原件。
- **近零依赖**。本地建库、检索和续读只用 Python 标准库，无需下载模型、部署向量数据库或运行后台服务。

[下载 v0.1.0 安装包](https://github.com/whywhybe/mineru-for-research/releases/download/v0.1.0/mineru-for-research-v0.1.0.zip) · [更新记录与校验值](CHANGELOG.md) · [查看工作流](skill/SKILL.md)

## 主要功能

| 科研任务 | 主要用途 |
| --- | --- |
| [解析论文](skill/references/operations.md) | 用 MinerU 官方精准解析 API v4 处理获准上传的 PDF。将 Markdown、结构化 JSON 和图片保存在本地，方便核对公式、表格与原图。 |
| [建立项目文献库](skill/references/library.md) | 把预印本、发表版、附录和代码归到同一篇论文下。每份材料保留独立版本和条目标识，可按别名查找或按主题分组。 |
| [检索与续读](skill/references/discovery.md) | 在正文、笔记和阅读记录中检索，按行、解析页或内容块续读。做综述时可指定其他项目一起搜索。 |
| [追溯研究结论](skill/references/evidence.md) | 把结论关联到具体版本和原文位置，区分作者主张、自己的推导和复现实验。查看历史记录时可发现版本变化或引用文件缺失。 |
| [核对补充材料](skill/references/formats.md) | 对照代码行、电子表格单元格或幻灯片备注核查论文中的结果。支持本地导入 LaTeX、Word、Excel、PowerPoint、EPUB 等格式。 |
| [关联与迁移](skill/references/portability.md) | 离线匹配 Zotero 导出的 JSON，按需导出选定文献，迁移后校验文件并查看缺失项。 |

## 在 Codex 里试试

**精读证明**

> 用 `$mineru-for-research` 读 `paper.pdf` 的定理 1。逐条说明每个假设在附录证明的哪一步用到，标出原文位置，把尚未核实的步骤记下来。

**写文献综述**

> 用 `$mineru-for-research` 搜索项目文献库。哪些论文要求数据独立同分布，哪些放宽了这个假设？按论文版本列出原文依据，把你的推断单独列出。

**复审修订稿**

> 用 `$mineru-for-research` 找出上次审稿留下的待核问题。对照修订稿和 `results.xlsx`，核对表 2 的数值，记录工作表和单元格，保留上一版的判断。

## 安装

使用 Python 3.10 或更高版本。解压[安装包](https://github.com/whywhybe/mineru-for-research/releases/download/v0.1.0/mineru-for-research-v0.1.0.zip)，将 `mineru-for-research` 文件夹放入 Codex 技能目录。升级前请备份旧目录并保留本机 `config.json`。

如果设置了 `CODEX_HOME`，安装路径为 `$CODEX_HOME/skills/mineru-for-research`。打开该目录应直接看到 `SKILL.md`、`scripts/` 和 `references/`。安装不会改写全局指令。

如果只用**本地文献库**，无需额外安装 Python 包或配置 MinerU Token。运行 PDF 脚本 `reader.py` 还需在同一 Python 环境中安装 `requests`。

```sh
python -m pip install requests
```

<details>
<summary>从源码安装</summary>

```sh
git clone https://github.com/whywhybe/mineru-for-research.git
cd mineru-for-research
python -m pip install -r requirements.txt
```

将仓库里的整个 `skill/` 目录复制到 Codex 技能目录，把副本重命名为 `mineru-for-research`。

</details>

### 配置云端 PDF 解析

**新建解析任务会将 PDF 上传至 MinerU。** 仅在有权上传时使用。受保密或仅限本地处理约束的材料，请使用已有的可靠 Markdown、LaTeX 或本地解析结果。

- 在**所有平台**上，均可通过本机环境或密钥管理工具设置 `MINERU_API_TOKEN`。非空值优先于 Windows 加密凭据。
- **Windows** 用户也可在自己的 PowerShell 窗口中进入安装目录，运行 `.\scripts\configure-token.ps1`。按提示输入 Token，脚本会用 DPAPI 为当前用户加密保存。

不要把 Token 发到聊天、写进命令参数或提交到仓库。读取已完成的本地结果无需 Token。

<details>
<summary>Windows 凭据、Token 更换与到期提醒</summary>

在 Windows 的 Codex 沙箱中使用 DPAPI 时，从首次联网解析到后续查询，都要经正常审批，在保存凭据的用户环境中运行完整的 `reader.py` 命令。沿用同一缓存根目录。脚本不会自行提权。详见[凭据说明](skill/references/credentials.md)。

更换 Token 时，更新 `MINERU_API_TOKEN` 的来源，或取消该变量的覆盖，在原 Windows 账户下重新运行 `.\scripts\configure-token.ps1`。脚本不会额外请求 API 来探测有效期。

Windows 配置脚本可准备到期前一天 09:00（Asia/Shanghai）的单次提醒请求。实际创建提醒需要用户授权和可用的调度工具。详见[配置与操作](skill/references/operations.md)。

</details>

## 手动命令行操作指南（可选）

<details>
<summary>展开查看论文解析、文献库管理、阅读记录、任务续查与原文恢复命令</summary>

在 Codex 里可以直接使用上面的提问方式。手动运行时，以下命令以克隆仓库的根目录为起点。使用安装包时，请进入安装目录，将 `skill/scripts/` 换成 `scripts/`。把 `PROJECT` 换成已有的项目根目录，路径含空格时加引号。

### 解析并入库

```sh
python -B skill/scripts/reader.py "paper.pdf" --project PROJECT --title "Paper title"
```

脚本接收本地 PDF 或 HTTPS 直链，文件上限为 200 MiB。只有标题、DOI 或论文介绍页时，可请 Codex 先找有权访问的 PDF，核对标题、作者和版本。

默认使用 `vlm` 模式，启用公式和表格识别。默认语言为英文（`en`），中文文献加 `--language ch`，扫描件需要 OCR 时加 `--ocr`。解析失败会报告错误，不会静默改用 Agent 轻量接口或纯文本提取。

- **查看结果**。`state=done` 表示解析文件就绪。用 `markdown` 读正文，用 `structured_json` 查看结构，对照图片和 `original_pdf` 核查公式、表格和页码。保存返回的 `cache_id`。
- **确认入库**。`--project` 会更新 `literature/index.json`，默认生成项目阅读副本并登记到 `literature/library.json`。检查 `library` 和 `library_error`，入库失败可从缓存导入，无需重新上传。
- **初筛时可以只登记索引**。在 `--project` 后加上 `--reference-only`，仅更新旧版索引。省略项目参数则只使用全局缓存。

### 检索、精读和记录

先用 `lookup` 查找论文。从目标版本的 PDF 匹配结果中复制 `work` 和 `entry`，分别替换 `WORK` 和 `ENTRY`。下面的例子将本地附录关联到论文，检索定理并阅读对应的解析页，再记下待核问题。请根据实际材料调整文件名、页码和阅读范围。

```sh
python -B skill/scripts/library.py --project PROJECT lookup "Paper title"
python -B skill/scripts/library.py --project PROJECT add appendix.tex --work WORK --role supplement
python -B skill/scripts/library.py --project PROJECT search "Theorem 1" --limit 5
python -B skill/scripts/library.py --project PROJECT read ENTRY --page 4
python -B skill/scripts/library.py --project PROJECT record ENTRY --question "Where is bounded variance used?" --scope "Theorem 1" --pending "Check appendix"
python -B skill/scripts/library.py --project PROJECT history --work WORK --pending
```

以上文献库操作均可离线进行。`--page` 指 MinerU 解析页，引用页码前请核对同一版本的原始 PDF。解析完成、实际读过、复核过证明和复现过实验应分别记录。

<details>
<summary>导入旧索引、选择存储方式与管理缓存</summary>

用 `plan` 只读预览旧索引和缺失项。确认后把 `CACHE_ID` 换成目标文献的 `cache_id`，仅导入选中的材料。修复入库失败时，也可用 `plan --only CACHE_ID` 单独检查。

```sh
python -B skill/scripts/library.py --project PROJECT plan
python -B skill/scripts/library.py --project PROJECT import --only CACHE_ID
```

| 存储模式 | 项目内保留的 PDF 材料 |
| --- | --- |
| `reference` | 仅元数据，无法检索正文。 |
| `reading`（默认） | Markdown 全文、内容列表和引用的图片。 |
| `archive` | 在阅读副本基础上，加入经哈希校验的原始 PDF 及可用的图片和结构化 JSON。 |

用 `--mode` 选择导入模式。手写笔记放在 `literature/notes/`，保留原始解析文件和全局缓存。分享或备份前检查项目的 Git 跟踪规则。

默认缓存目录为 `~/Documents/Codex/MinerU-Library`。覆盖默认值的设置按优先级从高到低依次为 `--cache-root`、`MINERU_CACHE_ROOT`、`SKILL.md` 同目录下 `config.json` 中的 `cache_root`。本机配置请勿提交到仓库。

</details>

<details>
<summary>跨项目检索、版本追踪与多格式阅读</summary>

- **检索与续读**。`search` 默认只查当前项目。用 `--also` 指定其他项目，`--semantic` 根据本地词语共现扩展查询。可用 `reindex` 增量更新 SQLite FTS5 全文索引。`read` 支持按行、内容块或原始位置读取，用 `read --resume TOKEN` 继续上次读取，其中 `TOKEN` 是返回的续读标记。
- **版本与证据**。用 `alias` 给论文加别名，`collection` 整理专题文献。`record` 可保存结论、行号、内容块和当时的文献集合。用 `--supersedes` 修订记录，`history --all` 查看历次判断和版本变化提示。
- **本地材料**。`add` 支持 Markdown、LaTeX、BibTeX、HTML、XML、JATS、代码、CSV、JSON、XLSX、DOCX、PPTX、EPUB 和图片等。可以定位到代码行或工作表单元格，但不会运行代码或重算公式。独立图片保留原件并提取元数据，不自动做 OCR。
- **关联与导出**。`zotero` 按条目键或 DOI 匹配本地导出文件。`export` 默认仅导出目录等元数据。用 `--portable` 加入可迁移的阅读材料，用 `--originals` 加入已登记并通过校验的原件。用 `--portable --with-evidence` 一并导出阅读证据。若记录了原件已核验，还须加 `--originals` 并保留对应原件。迁移后运行 `verify`，核对遗漏清单，分享前检查内容与授权。

</details>

### 恢复任务与原文

已有批次时，沿用原缓存根目录和项目选项，把 `CACHE_ID` 换成保存的缓存标识。`--resume` 会继续查询并在结果就绪时下载，不会再次上传 PDF。查询未结束的远端任务需要网络和 Token。详见[批次恢复](skill/references/resume.md)。

```sh
python -B skill/scripts/reader.py --resume CACHE_ID --project PROJECT --title "Paper title"
```

<details>
<summary>上传后仍在等待，或只想查一次状态</summary>

上传返回 HTTP 200、201 或 204 后，MinerU 仍可能短暂返回 `waiting-file`。脚本从上传确认时起给出 **15 秒宽限期**，通常每 5 秒查询一次原批次。重复运行不会重置宽限期。进入 `pending`、`running` 或 `converting` 后，脚本继续正常轮询。

`--wait` 控制本次轮询等待时间，默认 45 秒，包含上述宽限期。网络请求另有超时限制。`--wait 0` 只查询一次。

| 运行结果 | 下一步 |
|---|---|
| `state=pending` | 保持缓存根目录不变，用 `--resume CACHE_ID` 续查。如果等待先到期，`current_remote_state` 可能仍为 `waiting-file`。 |
| `UPLOAD_RECONCILIATION_REQUIRED` | 宽限期已过或缺少上传确认。保留批次，核对上传情况，再用 `--resume CACHE_ID` 续查。 |
| `RECOVERY_BATCH_MISSING` | 找不到匹配的缓存记录。核对 PDF 内容、语言、OCR 设置和缓存根目录。若网址内容已改变，可使用经 SHA-256 核对的本地原文。 |
| `AMBIGUOUS_SUBMISSION` | 有批次 ID 时用 `--resume CACHE_ID` 续查。没有批次 ID 时先到服务端核对，避免重复提交。 |
| `PREPARED_NOT_SUBMITTED` | 已保存原文，尚未创建批次。解决凭据问题并确认允许上传后，按下文提交快照。 |

`--recover` 会读取本地 PDF 或重新获取来源 URL 的内容以匹配缓存，可下载已就绪的结果，不创建新批次或重新上传 PDF。

如果只想查看状态，无需获取原文或解析结果，可将下方的 `CACHE_ID` 替换为已保存的缓存标识，沿用原缓存根目录。

```sh
python -B skill/scripts/reader.py --status CACHE_ID --cache-root "/path/to/cache"
```

`--status` 需要 Token，最多发一次 GET，记录查询结果并保留本地处理状态。`state=queried` 表示查询成功，远端状态及观察时间见 `current_remote_state` 和 `last_successful_query_at`。查询失败时，`last_known_remote_state` 仅表示历史状态。远端已完成时，用 `--resume CACHE_ID` 下载结果。

</details>

<details>
<summary>凭据问题解决后，首次提交已保存的 PDF 快照</summary>

只有在凭据错误或明确的 API 鉴权拒绝导致 `state=prepared`、确认尚未创建批次且已获上传授权时，才使用下方命令。它**会创建批次并上传 PDF**。沿用原 `--cache-root`、项目、标题和登记选项。若提交状态不明且没有批次 ID，先在服务端人工核对。

```sh
python -B skill/scripts/reader.py --submit-prepared CACHE_ID --project PROJECT --title "Paper title"
```

脚本会核对清单、解析参数和 `source.pdf` 哈希，复用原语言和 OCR 设置。已有批次、可能已提交、有上传记录或快照损坏时都会停止。`--submit-prepared` 不可与来源、`--language`、`--ocr`、`--resume`、`--recover` 或重试选项混用。

</details>

<details>
<summary>原文件被移动或修改，如何离线找回解析时的版本</summary>

解析期间保留原文快照。完成后，只有结果 ZIP 内 PDF 与输入的 SHA-256 完全一致，才清理重复副本。

| 输入 | 保留方式 |
|---|---|
| 本地 PDF | 用户原文件保持不变。记录路径和哈希，保留 ZIP 备份并清理缓存中相同的独立副本。如果完成时原文件已移动或改变，则保留一份已核验的解压原文。 |
| 网络 PDF | 保留一份经核验的解压原文，删除外层 `source.pdf` 及多余相同副本 |
| ZIP 没有匹配的 PDF | 保留 `source.pdf`。不能仅凭 `origin.pdf` 文件名判断原件是否相同。 |

如果原文件已移动、改变或丢失，可以从已完成且通过完整性校验的缓存中找回原件。

```sh
python -B skill/scripts/reader.py --original CACHE_ID --cache-root "/path/to/cache"
```

命令返回 `original_pdf` 路径，必要时从已核验的 ZIP 恢复原文。整个过程离线完成，无需读取 Token，也不会覆盖用户当前的文件。已完成的历史缓存不会批量清理。真实样例中曾有 ZIP 内的 PDF 与上传文件字节不同，因此无法保证每次都能去重。

</details>

<details>
<summary>排查凭据与下载错误，归档失败任务并重试</summary>

命令输出和清单文件中的 `diagnostic_log` 指向本次日志。日志通常位于 `<cache-root>/logs/<cache_id>/<run_id>.jsonl`，识别输入前位于 `logs/unassigned/`。清单还保留 `last_error`、`remote_error` 和历次日志的位置。

日志记录 UTC 时间、耗时、阶段、状态变化、缓存和批次 ID、尝试 ID、可用的 HTTP 状态和错误字段，以及输出清单。API 未返回错误码时记录 `null`。日志按字段筛选并脱敏，不保存 Token、解密输出、请求头、签名 URL 或完整 API 响应。日志和清单中仍可能包含文件名、本机路径和用户标识，分享前请检查。

先看 `error.category`。若返回 `error.recovery_action` 和 `error.retry_mode`，先解决对应问题，再按提示选择命令。脚本不会自动切换账户或重提任务。详见[诊断与恢复](skill/references/diagnostics.md)。

| 错误类别 | 处理方式 |
|---|---|
| `LOCAL_CREDENTIAL_CONTEXT` | 识别到专用沙箱账户，已在读取凭据和调用 MinerU 前停止。在获批的凭据所属用户环境中运行完整命令。若审批未通过，保留缓存并停止。 |
| `LOCAL_TOKEN_MISSING` | 当前环境没有可用的配置。先确认用户和配置目录，确实缺少凭据时再配置。 |
| `LOCAL_CREDENTIAL_ACCESS`、`LOCAL_CREDENTIAL_DECRYPTION` | 依据 `credential_step` 区分文件权限、助手启动、超时和解密失败。不要单独运行 `read-token.ps1`。本机失败无法证明 Token 过期。 |
| `API_AUTH_REJECTED` | MinerU API 返回 HTTP 401/403 或 `A0202`、`A0211`。按 `credential_source` 检查实际使用的 Token 和权限。来源网站或存储链接的 401/403 单独归类。 |
| `SOURCE_NOT_FOUND`、`SOURCE_ACCESS_DENIED`、`SOURCE_INVALID`、`SOURCE_TOO_LARGE` | 检查本地路径、权限、PDF 格式和大小。 |
| `SOURCE_TRANSPORT`、`SOURCE_DOWNLOAD_FAILED` | 检查来源网络或 HTTP 状态。来源返回 503、520 时，优先使用已有的可靠快照或批次。 |
| `LOCAL_CACHE_ACCESS` | 检查缓存、锁和日志目录权限。日志无法写入时保留命令输出。 |

- **遇到限流、服务端错误或任务失败**时，保存观察到的状态和错误消息。重试成功也无法确定原始故障的原因。
- **提交或上传状态不明**时，保留现有任务。有批次 ID 时用 `--resume CACHE_ID` 续查，避免重复 POST 或 PUT。没有批次 ID 时需人工核对。
- **结果包下载或解压失败**时，保留部分下载和旧 ZIP。需要重新获取尚未解压的结果时，用 `--resume CACHE_ID --redownload-result`。脚本把旧 ZIP 移至 `artifacts/`，遇到已解压的输出冲突会停止。`--redownload-result` 要求有匹配批次，不会发起新上传或刷新已完成的缓存。

如果只有 `--status` 显示远端任务失败，先用 `--resume CACHE_ID` 让脚本记录本地失败状态。确认本地状态为 `failed` 后，先离线归档旧尝试，再显式关联重试。用归档命令返回的 `retry_from` 值替换 `ARCHIVE_NAME`。下例假定原任务使用默认语言和 OCR 设置。

```sh
python -B skill/scripts/reader.py --archive-failed CACHE_ID --cache-root "/path/to/cache"
python -B skill/scripts/reader.py "/path/to/paper.pdf" --cache-root "/path/to/cache" --retry-from ARCHIVE_NAME
```

重试时沿用同一 PDF 和解析参数，包括原命令使用的 `--language` 和 `--ocr`。归档会保留失败缓存、清单和日志。新尝试记录旧批次及清单哈希。详细操作见 [诊断与恢复说明](skill/references/diagnostics.md)。

</details>

</details>

## 适用范围与验证

本技能可用于普通 Codex 对话、PDF 技能和 ARS 工作流中由 Codex 控制的阅读步骤。远端插件可能使用自己的解析器。如需默认启用，可在自己的指令中要求 Codex 在科研 PDF 需要解析时优先使用本技能，并保留后续的来源与引用核查。仅查元数据、创建 PDF 或已有可靠文本时可跳过解析。

离线测试覆盖上传与恢复、缓存完整性、项目入库、检索与续读、版本证据、多格式定位和迁移校验。在仓库根目录运行测试。

```sh
python -m unittest discover -s skill/scripts -p "test_*.py"
```

真实接口测试使用单页合成 PDF，观察到 `waiting-file → pending → running → done`。另一次 Windows 测试从 `--submit-prepared` 开始，用 `--resume` 续查至 `done`，并核对了 Markdown、JSON 和文件哈希。两次测试各创建一个批次、上传一次。

这些测试未评估页码映射或科研内容的准确性。普通对话、官方 PDF 技能和 ARS 的端到端验证尚未全部完成。DPAPI 凭据配置仅适用于 Windows，其他系统的端到端支持尚待确认。

本仓库不包含私人聊天、论文缓存、本机配置或凭据。
