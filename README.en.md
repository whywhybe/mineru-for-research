# ![MinerU for Research — Document Parsing · Close Reading · Project Libraries](assets/mineru-for-research.png)

<p align="center">
  <strong>English</strong> &nbsp;·&nbsp; <a href="README.md">简体中文</a>
</p>

**MinerU for Research** is a **Codex Skill** for close reading, literature reviews, and academic writing. It uses MinerU’s official Precision API to extract text, formulas, tables, and figures from PDFs and builds a **local library you can search offline** for each research project.

- **Read a paper closely.** Ask Codex to check a proof step by step against the main text and appendix and show where each assumption comes into play.
- **Compare papers.** Search papers and notes for a research question. Compare assumptions, experimental setups, and conclusions, with a supporting passage for each point.
- **Link papers to code and data.** Check reported results against LaTeX appendices, source files, and Excel workbooks, down to individual lines of code or spreadsheet cells.
- **Check citations as you write.** Trace each claim in your draft to the exact version and passage you cited. Flag statements that lack support or go beyond what the authors concluded.

Projects can **reuse parsed results** when the PDF and parsing settings match. Each project keeps its own notes and reading history. The local library has **near-zero dependencies**. It uses only the Python standard library, with no model downloads or background services.

[Download v0.1.0](https://github.com/whywhybe/mineru-for-research/releases/download/v0.1.0/mineru-for-research-v0.1.0.zip) · [Changes and checksum](CHANGELOG.md) · [View the workflow](skill/SKILL.md)

## Features

| Research task | What you can do |
| --- | --- |
| [Parse papers](skill/references/operations.md) | For PDFs you have permission to upload, use MinerU’s official Precision API v4. Save Markdown, structured JSON, and images locally to check formulas, tables, and figures. |
| [Build a project library](skill/references/library.md) | Group preprints, published versions, appendices, and code under one work. Each item keeps its own version and entry ID. Look up papers by alias or organize them into collections. |
| [Search and resume reading](skill/references/discovery.md) | Search papers, notes, and reading records. Return to a line, parsed page, or content block. Include selected projects in a literature search. |
| [Trace findings](skill/references/evidence.md) | Tie findings to specific versions and passages. Distinguish authors’ claims, your own derivations, and replication results. Review the history for version changes and missing source files. |
| [Check supplements](skill/references/formats.md) | Check a reported result against a line of code, a spreadsheet cell, or a slide’s speaker notes. Import LaTeX, Word, Excel, PowerPoint, EPUB, and other formats locally. |
| [Link and migrate libraries](skill/references/portability.md) | Match records against a Zotero JSON export offline. Export selected works, verify the files after migration, and review omissions. |

## Try it in Codex

**Read a proof closely**

> Use `$mineru-for-research` to read Theorem 1 in `paper.pdf`. Show where the appendix proof uses each assumption, cite the relevant passages, and record any steps you haven’t verified.

**Write a literature review**

> Use `$mineru-for-research` to search this project’s library. Which papers assume independent and identically distributed data, and which relax that assumption? Cite the passages for each version and list your own inferences separately.

**Revise a paper’s introduction**

> Use `$mineru-for-research` to check the claims in `introduction.tex` about the limitations of existing methods against the project library. Show the passage supporting each claim in the cited paper and rewrite any overstatements. Flag unsupported claims without inventing citations.

## Installation

Use Python 3.10 or later. Extract the [release ZIP](https://github.com/whywhybe/mineru-for-research/releases/download/v0.1.0/mineru-for-research-v0.1.0.zip) and place the `mineru-for-research` folder in your Codex skills directory. Before upgrading, back up the old folder and keep your local `config.json`.

If you set `CODEX_HOME`, install to `$CODEX_HOME/skills/mineru-for-research`. You should see `SKILL.md`, `scripts/`, and `references/` directly inside that folder. Installation leaves your global instructions unchanged.

**Local library work** requires no extra Python packages or MinerU token. To run the PDF script `reader.py`, install `requests` in the same Python environment.

```sh
python -m pip install requests
```

<details>
<summary>Install from source</summary>

```sh
git clone https://github.com/whywhybe/mineru-for-research.git
cd mineru-for-research
python -m pip install -r requirements.txt
```

Copy the entire `skill/` folder from the repository into your Codex skills directory and rename the copy to `mineru-for-research`.

</details>

### Set up cloud PDF parsing

**A new parsing job uploads the PDF to MinerU.** Only upload material you have permission to share with the service. For confidential or local-only work, use existing reliable Markdown, LaTeX, or local parsing results.

- **On any platform**, set `MINERU_API_TOKEN` through your local environment or secret manager. A nonempty value takes precedence over the Windows credential.
- **On Windows**, you can also open your own PowerShell session in the installed skill directory and run `.\scripts\configure-token.ps1`. Enter the token at the prompt. The script encrypts it with DPAPI for the current user.

Keep tokens out of chat, command arguments, and the repository. Reading completed local results requires no token.

<details>
<summary>Windows credentials, token rotation, and expiry reminders</summary>

When using DPAPI in a Windows Codex sandbox, get approval to run the full `reader.py` command under the account that saved the credential, from the first remote call through subsequent queries. Use the same cache root throughout. The script never elevates itself. See [Credentials](skill/references/credentials.md).

To rotate a token, update the source of `MINERU_API_TOKEN` or remove the override and rerun `.\scripts\configure-token.ps1` under the original Windows account. The script makes no extra API calls to check expiry.

The Windows setup script can prepare a one-time reminder request for 09:00 Asia/Shanghai on the day before expiry. Scheduling requires your authorization and an available scheduling tool. See [Setup and operations](skill/references/operations.md).

</details>

## Command-line guide (optional)

You can use the prompts above directly in Codex. To run the commands yourself, start in the cloned repository root. For a packaged installation, start in the installed folder and replace `skill/scripts/` with `scripts/`. Replace `PROJECT` with an existing project root and quote paths that contain spaces.

### Parse and register a paper

```sh
python -B skill/scripts/reader.py "paper.pdf" --project PROJECT --title "Paper title"
```

The script accepts a local PDF or a direct HTTPS PDF link, up to 200 MiB. If you only have a title, DOI, or publication page, ask Codex to find a PDF you’re authorized to access and check the title, authors, and version.

The reader uses `vlm` mode with formula and table recognition enabled. The default language is English (`en`). Add `--language ch` for Chinese papers and `--ocr` for scans that need OCR. Parsing failures are reported without silently switching to the lightweight Agent API or plain-text extraction.

- **Inspect the result.** `state=done` means the parsed files are ready. Read the text in `markdown`, inspect the structure in `structured_json`, and check formulas, tables, and page numbers against the images and `original_pdf`. Save the returned `cache_id`.
- **Check registration.** `--project` updates `literature/index.json` and by default creates a reading copy and registers it in `literature/library.json`. Check `library` and `library_error`. If registration fails, import from the cache without uploading again.
- **For initial screening, you can save just the index entry.** Combine `--project` with `--reference-only` to update just the legacy index. Omit the project option to use only the global cache.

### Search, read, and record

Find the paper with `lookup`. Copy `work` and `entry` from the matching PDF version and substitute them for `WORK` and `ENTRY`, respectively. This example links a local appendix, finds a theorem, reads a parsed page, and saves an open question. Adjust the filenames, page number, and scope to match what you actually read.

```sh
python -B skill/scripts/library.py --project PROJECT lookup "Paper title"
python -B skill/scripts/library.py --project PROJECT add appendix.tex --work WORK --role supplement
python -B skill/scripts/library.py --project PROJECT search "Theorem 1" --limit 5
python -B skill/scripts/library.py --project PROJECT read ENTRY --page 4
python -B skill/scripts/library.py --project PROJECT record ENTRY --question "Where is bounded variance used?" --scope "Theorem 1" --pending "Check appendix"
python -B skill/scripts/library.py --project PROJECT history --work WORK --pending
```

All of these library operations work offline. `--page` refers to a MinerU parsed page. Check page citations against the original PDF of the same version. Track parsing, actual reading, proof checks, and experimental replication separately.

### Import a legacy index, choose a storage mode, and manage the cache

Use `plan` for a read-only preview of the old index and any gaps. After review, replace `CACHE_ID` with the selected paper’s `cache_id` to import only that material. If registration failed, use `plan --only CACHE_ID` to inspect that item.

```sh
python -B skill/scripts/library.py --project PROJECT plan
python -B skill/scripts/library.py --project PROJECT import --only CACHE_ID
```

| Storage mode | PDF material kept in the project |
| --- | --- |
| `reference` | Metadata only. Full text is unavailable for search. |
| `reading` (default) | Full Markdown, the content list, and referenced images. |
| `archive` | The reading copy plus the hash-verified original PDF and available images and structured JSON. |

Select a mode with `--mode` on import. Keep handwritten notes in `literature/notes/` and retain the raw parsing files and global cache. Review the project’s Git tracking rules before sharing or backing up.

The default cache is `~/Documents/Codex/MinerU-Library`. In order of precedence, the reader uses `--cache-root`, `MINERU_CACHE_ROOT`, `cache_root` in the `config.json` next to `SKILL.md`, then the default. Keep local configuration out of version control.

### Cross-project search, version history, and local file formats

- **Search and resume.** By default, `search` stays within the current project. Add other projects with `--also` or expand queries through local term co-occurrence with `--semantic`. Use `reindex` to update an optional SQLite FTS5 full-text index incrementally. Use `read` to select lines, blocks, or native locations. Continue with `read --resume TOKEN`, replacing `TOKEN` with the returned reading cursor.
- **Versions and evidence.** Give a paper an `alias` and group papers by topic with `collection`. Use `record` to save findings, line references, content blocks, and a snapshot of a collection. Revise a record with `--supersedes` and review past findings and version warnings with `history --all`.
- **Local materials.** Use `add` for Markdown, LaTeX, BibTeX, HTML, XML, JATS, code, CSV, JSON, XLSX, DOCX, PPTX, EPUB, images, and more. Look up source lines and spreadsheet cells without running code or recalculating formulas. Standalone images retain their originals and metadata without automatic OCR.
- **Link and export.** Use `zotero` to match a local export by item key or DOI. By default, `export` includes only catalog metadata and related lists. Use `--portable` for supported reading files and `--originals` for registered, hash-verified originals. Include reading evidence with `--portable --with-evidence`. If a record says you checked the original, also add `--originals` and keep that file available. Run `verify` after migration, review omissions, and check content and permissions before sharing.

### Recover a task or an original PDF

For an existing batch, keep the original cache root and project options. Replace `CACHE_ID` with the saved identifier. Use `--resume` to continue polling and download the result when ready without uploading the PDF again. Checking an unfinished remote job requires network access and a token. See [Batch recovery](skill/references/resume.md).

```sh
python -B skill/scripts/reader.py --resume CACHE_ID --project PROJECT --title "Paper title"
```

#### Check upload status and set the polling time

MinerU may briefly report `waiting-file` after HTTP 200, 201, or 204 confirms the upload. During a **15-second grace period** from that confirmation, the reader checks the saved batch, normally every 5 seconds. Repeating the command does not restart the grace period. Normal polling continues for `pending`, `running`, or `converting`.

`--wait` sets the polling budget for this invocation. It defaults to 45 seconds and includes the grace period. Network requests have separate timeouts. Use `--wait 0` for one poll without sleeping.

| Result | Next step |
|---|---|
| `state=pending` | Keep the cache root and continue with `--resume CACHE_ID`. If the wait ended early, `current_remote_state` may still be `waiting-file`. |
| `UPLOAD_RECONCILIATION_REQUIRED` | The grace period ended or upload confirmation is missing. Keep the batch, check the upload and continue with `--resume CACHE_ID`. |
| `RECOVERY_BATCH_MISSING` | No matching cache record was found. Check the PDF, language, OCR settings, and cache root. If the URL changed, use a local copy with the original SHA-256 hash. |
| `AMBIGUOUS_SUBMISSION` | Use `--resume CACHE_ID` if a batch ID exists. Otherwise reconcile the task through the service account to avoid a duplicate submission. |
| `PREPARED_NOT_SUBMITTED` | The reader saved the PDF before creating a batch. Resolve the credential issue and confirm upload authorization before submitting the snapshot as described below. |

`--recover` reads the local PDF or fetches the source URL again to identify the cache entry. It can retrieve a ready result but never submits a new batch or uploads the PDF.

For a status check without fetching the source or results, replace `CACHE_ID` with the saved ID and use the original cache root.

```sh
python -B skill/scripts/reader.py --status CACHE_ID --cache-root "/path/to/cache"
```

`--status` needs a token, makes at most one GET, and records the observation without changing local processing state. On success, `state=queried` means the query succeeded. Check `current_remote_state` and `last_successful_query_at` for the result. After a query failure, `last_known_remote_state` is historical. When the remote job is done, use `--resume CACHE_ID` to download the result.

#### Submit a saved PDF for the first time

Use the following command only if a credential failure or explicit API authentication rejection left `state=prepared`, you confirmed no batch exists, and you have permission to upload. It **creates a batch and uploads the PDF**. Keep the original `--cache-root`, project, title, and registration options. If submission is uncertain and you have no batch ID, reconcile the task through the service account first.

```sh
python -B skill/scripts/reader.py --submit-prepared CACHE_ID --project PROJECT --title "Paper title"
```

The reader checks the manifest, parsing parameters, and `source.pdf` hash, then reuses the original language and OCR settings. An existing batch, uncertain submission, upload history, or damaged snapshot blocks submission. Do not combine `--submit-prepared` with a source, `--language`, `--ocr`, `--resume`, `--recover`, or retry options.

#### Recover the original PDF offline

The reader keeps a snapshot during parsing. It removes redundant copies only if a PDF in the result ZIP matches the input SHA-256 hash.

| Input | What the reader keeps |
|---|---|
| Local PDF | The user’s file stays untouched. The reader records its path and hash, keeps the ZIP as a backup, and removes identical standalone cache copies. If the file changed or moved before completion, it keeps a verified extracted copy. |
| PDF from a URL | The reader keeps one verified extracted copy and removes the outer `source.pdf` and redundant identical copies. |
| No matching PDF in the ZIP | The reader keeps `source.pdf`. The filename `origin.pdf` alone cannot establish a match. |

If the original moved, changed, or disappeared, use a completed cache that passes integrity checks.

```sh
python -B skill/scripts/reader.py --original CACHE_ID --cache-root "/path/to/cache"
```

The command returns the `original_pdf` path and restores the parsed version from the verified ZIP if needed. It works offline without reading a token or overwriting your current file. The reader leaves older completed caches in place. Some real ZIPs contained a PDF with different bytes, so deduplication is not always possible.

#### Diagnose errors, archive a failed task, and retry

Find the log via `diagnostic_log` in the command output or manifest. Logs live at `<cache-root>/logs/<cache_id>/<run_id>.jsonl`, or under `logs/unassigned/` before the input is identified. The manifest keeps `last_error`, `remote_error`, and references to previous logs.

Logs include timing in UTC, processing stages, state changes, cache, batch and attempt IDs, available HTTP status and error fields, and a list of output files. Missing API error codes appear as `null`. The logger filters fields and redacts secrets. It excludes tokens, decrypted credentials, request headers, signed URLs, and full API responses. Review logs and manifests before sharing them. They can still contain filenames, local paths, and user identifiers.

Check `error.category` first. When present, `error.recovery_action` and `error.retry_mode` suggest how to correct the problem and which command to use afterwards. The reader never switches accounts or resubmits automatically. See [diagnostics and recovery](skill/references/diagnostics.md).

| Error category | What to do |
|---|---|
| `LOCAL_CREDENTIAL_CONTEXT` | The reader recognized a dedicated sandbox account and stopped before reading the credential or contacting MinerU. Run the full command under the approved credential owner’s account. If approval is denied, keep the cache and stop. |
| `LOCAL_TOKEN_MISSING` | No credential is configured in this environment. Check the account and profile directory before configuring a missing credential. |
| `LOCAL_CREDENTIAL_ACCESS`, `LOCAL_CREDENTIAL_DECRYPTION` | Use `credential_step` to distinguish file permissions, helper startup, timeouts and decryption. Never invoke `read-token.ps1` directly. Local failures cannot establish token expiry. |
| `API_AUTH_REJECTED` | The MinerU API returned HTTP 401/403 or `A0202`, `A0211`. Check the active token and permissions using `credential_source`. Source and storage URL 401/403 responses have separate categories. |
| `SOURCE_NOT_FOUND`, `SOURCE_ACCESS_DENIED`, `SOURCE_INVALID`, `SOURCE_TOO_LARGE` | Check the local path, permissions, PDF format and size. |
| `SOURCE_TRANSPORT`, `SOURCE_DOWNLOAD_FAILED` | Check source connectivity or HTTP status. For a source 503 or 520, prefer an existing verified snapshot or batch. |
| `LOCAL_CACHE_ACCESS` | Check permissions for the cache, lock and log directories. Keep the CLI output if logging fails. |

- For **rate limits, server errors, or failed tasks**, record the observed state and error. A successful retry cannot establish the original cause.
- If **submission or upload is uncertain**, preserve the task. Use `--resume CACHE_ID` with a saved batch ID to avoid repeating a POST or PUT. Reconcile the task manually if the ID is missing.
- If **downloading or extracting a result fails**, keep partial downloads and the old ZIP. To fetch a result again before extraction has succeeded, use `--resume CACHE_ID --redownload-result`. The reader preserves the old ZIP under `artifacts/` and stops if extracted output conflicts. The `--redownload-result` flag requires a matching saved batch. It never creates a new upload or refreshes a completed cache.

If only `--status` reported remote failure, use `--resume CACHE_ID` to record it locally. Once the local state is `failed`, archive the attempt offline before starting a new one. Replace `ARCHIVE_NAME` with the returned `retry_from` value. The example assumes the original job used the default language and OCR settings.

```sh
python -B skill/scripts/reader.py --archive-failed CACHE_ID --cache-root "/path/to/cache"
python -B skill/scripts/reader.py "/path/to/paper.pdf" --cache-root "/path/to/cache" --retry-from ARCHIVE_NAME
```

Keep the original PDF and parsing settings, including the same `--language` and `--ocr` flags. The archive retains the failed cache, manifest, and logs. The new attempt references the old batch and manifest hash. See [Diagnostics and recovery](skill/references/diagnostics.md).

## Scope and verification

The skill handles reading steps that Codex controls in regular chats, PDF skills, and ARS workflows. Remote plugins may use their own parsers. To use the skill by default, add a rule to your own instructions asking Codex to prioritize it when research PDFs need parsing and to keep downstream source and citation checks in place. You can skip parsing for metadata lookups, PDF creation, or reliable existing text.

Offline tests cover upload and recovery, cache integrity, project registration, search and reading, evidence history, source locations across formats, and migration checks. Run the suite from the repository root.

```sh
python -m unittest discover -s skill/scripts -p "test_*.py"
```

A live test with a one-page synthetic PDF observed `waiting-file → pending → running → done`. A separate Windows test used `--submit-prepared` followed by `--resume` to reach `done` and checked Markdown, JSON, and file hashes. Each test created one batch and uploaded the PDF once.

These tests did not assess page mapping or scientific accuracy. End-to-end testing is incomplete across regular chats, the official PDF skill, and ARS. DPAPI credential setup is Windows-only. End-to-end support on other systems remains unconfirmed.

The repository excludes private conversations, cached papers, local configuration, and credentials.
