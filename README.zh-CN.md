# ![MinerU for Research — Document Parsing · Close Reading · Project Libraries](assets/mineru-for-research.png)

<p align="center">
  <a href="README.en.md">English</a> &nbsp;·&nbsp; <strong>简体中文</strong>
</p>

**MinerU for Research** 是一个面向科研阅读的 **Codex Skill**。用它精读论文、检索项目文献、关联补充材料，并追溯结论的出处与版本。

它通过 MinerU 官方精准解析 API v4 的 `vlm` 模式将 PDF 转为本地 Markdown、结构化 JSON 和图片。默认启用公式和表格识别，解析失败时会报告错误，不会改用 Agent 轻量接口或纯文本提取。

## 功能

- 接收本地 PDF 或直接指向 PDF 的 HTTPS 链接。如果提供标题、DOI 或论文介绍页，Codex 会先寻找有权访问的 PDF，核对标题、作者和版本。
- 不同项目可以复用同一份解析结果，前提是 PDF 内容和解析参数一致。
- 保存批次信息，支持单次状态查询、原批次续查和下载文件的完整性校验。
- 为每个项目分别维护文献索引和阅读笔记，原始解析结果保持不变。
- 只要已核验的缓存完整，即使本地文件发生变化，也能离线找回解析时的原版 PDF。
- 解析器运行时生成脱敏日志，记录处理阶段、HTTP 状态和 MinerU 返回的错误信息。

**上传前请确认你有权将论文发送给 MinerU。** 新建解析任务会上传 PDF，请遵守保密要求和仅限本地处理的约定。

## 安装

[下载 v0.1.0 安装包](https://github.com/whywhybe/mineru-for-research/releases/download/v0.1.0/mineru-for-research-v0.1.0.zip) · [更新记录与校验值](CHANGELOG.md)

使用安装包时，解压后将 `mineru-for-research` 文件夹放入 Codex 技能目录。升级前备份旧目录并保留本机 `config.json`。也可按下方命令从源码安装。

需要 Python 3.10 或更高版本。请在运行脚本的 Python 环境中安装 `requests`。

```sh
git clone https://github.com/whywhybe/mineru-for-research.git
cd mineru-for-research
python -m pip install -r requirements.txt
```

将仓库中的 `skill/` 整个文件夹复制到 Codex 的技能目录，并将副本重命名为 `mineru-for-research`。更新已有安装前先备份。如果配置了 `CODEX_HOME`，安装目标为 `$CODEX_HOME/skills/mineru-for-research`。该目录下应直接包含 `SKILL.md`、`scripts/` 和 `references/`。

在本机配置 MinerU 精准解析 API 的 Token。不要把 Token 发到聊天、写入命令参数或提交到仓库。

- **Windows 用户**可以在自己的 PowerShell 窗口中，从安装后的技能目录运行 `scripts/configure-token.ps1`。按提示输入 Token，脚本会用 DPAPI 为当前用户加密保存。
- **所有平台**都可以通过本机环境或秘密管理工具提供 `MINERU_API_TOKEN`。非空环境变量优先于 Windows 加密凭据。

更换 Token 时，在同一 Windows 账户下重新运行 `scripts/configure-token.ps1`。如果进程已经设置 `MINERU_API_TOKEN`，请更新该变量的来源，或取消覆盖后再使用加密凭据。无需把密钥交给 Codex。

## 使用

可以直接在 Codex 中提出具体的阅读问题。

> 用 `$mineru-for-research` 阅读 `paper.pdf`。定理 1 需要哪些假设？请核对附录中的证明，并记录实际读过的章节。

也可以从克隆仓库的根目录运行解析脚本。若使用已安装的副本，将 `skill/scripts/reader.py` 替换为安装目录下 `scripts/reader.py` 的路径。

```sh
python skill/scripts/reader.py "/path/to/paper.pdf" --project "/path/to/research-project" --title "Paper title"
```

默认语言为英文（`en`）。中文文献加 `--language ch`，扫描件需要 OCR 时加 `--ocr`。脚本接收本地 PDF 或 HTTPS PDF 直链，文件上限为 200 MiB。

返回 `state=done` 后，可通过 `markdown` 阅读正文，通过 `structured_json` 查看表格和公式结构，通过 `original_pdf` 核对引用。请保留返回的 `cache_id`，方便后续查找。

传入 `--project` 时，脚本会更新 `literature/index.json` 并生成项目阅读副本和 `literature/library.json`。仅登记索引可加 `--reference-only`。解析完成后另查 `library_error`，登记失败可从缓存重新导入。手写笔记保留在 `literature/notes/`。省略项目参数时只处理全局缓存。

默认缓存目录为 `~/Documents/Codex/MinerU-Library`。路径优先级从高到低依次为 `--cache-root`、`MINERU_CACHE_ROOT`、`SKILL.md` 同目录下 `config.json` 中的 `cache_root`、默认目录。本机配置不纳入版本控制。

## 项目文献库

查找已读文献先用 `lookup`。旧库可以先用 `plan` 只读预览，检查缺口后再用 `import` 导入选定材料。将 `PROJECT`、`CACHE_ID` 和 `ENTRY` 分别替换为项目根目录、缓存标识和返回的条目标识。以下示例在仓库根目录运行。

```sh
python -B skill/scripts/library.py --project PROJECT lookup "Paper title"
python -B skill/scripts/library.py --project PROJECT plan
python -B skill/scripts/library.py --project PROJECT import --only CACHE_ID
python -B skill/scripts/library.py --project PROJECT search "Theorem 1" --limit 5
python -B skill/scripts/library.py --project PROJECT read ENTRY --page 4
python -B skill/scripts/library.py --project PROJECT record ENTRY --question "Assumptions" --finding "See Theorem 1" --pending "Verify appendix"
```

- [项目设置](skill/references/library.md)介绍 `reference`、`reading` 和 `archive`。默认的 `reading` 副本保存 PDF 正文、内容列表和引用图片。保留全局缓存以便恢复原件，分享前检查项目的 Git 跟踪与备份规则。
- [检索与续读](skill/references/discovery.md)支持定位行段、内容块和解析页。按需运行 `reindex` 建立本机 SQLite FTS5 索引。用 `--also` 指定其他项目，用 `--semantic` 根据本地词语共现扩展查询。无需下载模型或运行后台服务。
- [阅读历史](skill/references/evidence.md)介绍 `alias`、`collection`、`record` 和 `history`。分别记录版本、发现、待核问题和实际核验范围。引用解析页前仍须对照原件。
- [本地格式](skill/references/formats.md)介绍如何用 `add` 加入 Markdown、LaTeX、BibTeX、XML、HTML、代码、表格、Word、PowerPoint、EPUB 和图片。读取时保留原生位置。图片提供元数据和供查看的原件，不自动做 OCR。
- [迁移与关联](skill/references/portability.md)介绍如何用 `zotero` 离线匹配导出的 JSON，用 `export` 导出选定材料，用 `verify` 复验迁移副本。默认导出不含私有正文和阅读历史，分享前请审查附件与权限。

查库可完全离线。续查已有解析任务可以用 `python skill/scripts/reader.py --resume CACHE_ID`，无需重新获取来源文件。未结束的远端任务仍需网络和 Token。详见[批次恢复](skill/references/resume.md)。

在 Windows 的 Codex 沙箱中使用 DPAPI 时，从首次需要联网解析或查询批次开始，就通过正常审批在保存凭据的用户环境中运行完整的 `reader.py` 命令。后续查询沿用同一环境和缓存根目录。脚本不会自行提权。查库、读取已完成的本地结果和 `--original` 无需凭据。详见[凭据说明](skill/references/credentials.md)。

## 上传、轮询与续查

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

**尚未创建批次时**，若凭据错误或明确的 API 鉴权拒绝让缓存停在 `prepared`，可使用错误里的 `cache_id` 提交已保存的原文。沿用原来的 `--cache-root`、项目、标题和登记选项。以下命令**会创建批次并上传 PDF**，无需重新下载来源网址。

```sh
python skill/scripts/reader.py --submit-prepared CACHE_ID --cache-root "/path/to/cache"
```

脚本会在锁内核对清单、解析参数和 `source.pdf` 哈希，复用原语言和 OCR 设置。已有批次、可能已提交、出现上传记录或快照损坏时都会停止。`--submit-prepared` 不可与来源、`--language`、`--ocr`、`--resume`、`--recover` 或重试选项混用。已有批次时始终优先用 `--resume CACHE_ID`，该命令不会再次上传。

如果只想查看状态，无需获取原文或解析结果，可将下方的 `CACHE_ID` 替换为已保存的缓存标识，沿用原缓存根目录。

```sh
python skill/scripts/reader.py --status CACHE_ID --cache-root "/path/to/cache"
```

`--status` 需要 Token，最多发一次 GET，记录查询结果并保留本地处理状态。`state=queried` 表示查询成功，远端状态及观察时间见 `current_remote_state` 和 `last_successful_query_at`。查询失败时，`last_known_remote_state` 仅表示历史状态。远端已完成时，用 `--resume CACHE_ID` 下载结果。

## 原文保留与离线恢复

解析期间保留原文快照。完成后，只有结果 ZIP 内 PDF 与输入的 SHA-256 完全一致，才清理重复副本。

| 输入 | 保留方式 |
|---|---|
| 本地 PDF | 用户原文件保持不变。记录路径和哈希，保留 ZIP 备份并清理缓存中相同的独立副本。如果完成时原文件已移动或改变，则保留一份已核验的解压原文。 |
| 网络 PDF | 保留一份经核验的解压原文，删除外层 `source.pdf` 及多余相同副本 |
| ZIP 没有匹配的 PDF | 保留 `source.pdf`。不能仅凭 `origin.pdf` 文件名判断原件是否相同。 |

如果原文件已移动、改变或丢失，可以从已完成且通过完整性校验的缓存中找回原件。

```sh
python skill/scripts/reader.py --original CACHE_ID --cache-root "/path/to/cache"
```

命令返回 `original_pdf` 路径，必要时从已核验的 ZIP 恢复原文。整个过程离线完成，无需读取 Token，也不会覆盖用户当前的文件。已完成的历史缓存不会批量清理。真实样例中曾有 ZIP 内的 PDF 与上传文件字节不同，因此无法保证每次都能去重。

## 失败诊断与恢复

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
python skill/scripts/reader.py --archive-failed CACHE_ID --cache-root "/path/to/cache"
python skill/scripts/reader.py "/path/to/paper.pdf" --cache-root "/path/to/cache" --retry-from ARCHIVE_NAME
```

重试时沿用同一 PDF 和解析参数，包括原命令使用的 `--language` 和 `--ocr`。归档会保留失败缓存、清单和日志。新尝试记录旧批次及清单哈希。详细操作见 [诊断与恢复说明](skill/references/diagnostics.md)。

## 工作流范围

本技能负责普通对话、PDF 技能及 ARS 工作流中由 Codex 控制的 PDF 阅读步骤。远端插件可能使用自己的解析器。后续工作流仍须核对来源，引用具体页码前应对照原 PDF。解析完成只表示文件已就绪，需另行记录实际阅读范围并核查公式、表格和结论。

如需默认启用，可在自己的工作规则中明确要求 Codex 在实质阅读科研 PDF 且需要解析时优先使用本技能，失败时报告原因，不静默切换解析方式。仅查询元数据、创建 PDF 或已有可靠 Markdown、LaTeX 时可以跳过解析。安装本仓库不会改写全局规则。

## Token 与提醒

脚本不会定期或在调用前额外请求 API 来检查 Token 是否过期。只有 API 实际拒绝鉴权时才会提示更换 Token。读取已完成的本地解析结果无需 Token。

Windows 配置脚本可准备到期前一天 09:00（Asia/Shanghai）的单次提醒请求，但不会实际创建定时任务。提醒需用户授权及可用的调度工具；没有工具时保持待创建状态。详见 [操作说明](skill/references/operations.md)。

## 验证与已知边界

```sh
python -m unittest discover -s skill/scripts -p "test_*.py"
```

离线测试覆盖上传与恢复、缓存完整性、项目入库、检索与续读、版本证据、格式定位和迁移校验。

一次真实接口测试使用单页合成文档，依次观察到 `waiting-file → pending → running → done`，全程只创建一个批次、上传一次。随后调整了短等待截止时的查询逻辑，并用模拟时钟及这次测试的状态序列和结果 ZIP 完成离线验证。

另一次 Windows 实测使用单页合成文档。沙箱保留原文后，凭据所属账户用 `--submit-prepared` 提交，随后用 `--resume` 续查至 `done`。日志确认全程只有一次 POST、一次 PUT，并核对了返回的 Markdown、JSON 和缓存文件哈希。

普通对话、官方 PDF 技能和 ARS 的三条路径尚未全部完成端到端验证。页码映射和科学内容准确率未验证。DPAPI 凭据设置仅适用于 Windows。其他操作系统上的端到端支持尚未得到确认。

源码及操作约定见 [SKILL.md](skill/SKILL.md)。本仓库不包含私人聊天、论文缓存、本机配置或凭据。
