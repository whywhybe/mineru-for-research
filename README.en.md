# ![MinerU for Research — Document Parsing · Close Reading · Project Libraries](assets/mineru-for-research.png)

<p align="center">
  <strong>English</strong> &nbsp;·&nbsp; <a href="README.md">简体中文</a>
</p>

**MinerU for Research** is a **Codex Skill** for reading papers, searching project libraries, linking supplementary materials and tracing findings to their sources and versions.

The skill uses MinerU’s official Precision API v4 in `vlm` mode to save Markdown, structured JSON, and figures locally. Formula and table recognition are enabled by default. If parsing fails, the skill reports the error without switching to the lightweight Agent API or plain-text extraction.

## Features

- Read a local PDF or supply a direct HTTPS link to a PDF. For a title, DOI, or publication page, Codex first looks for a PDF you’re authorized to access and checks its title, authors, and version.
- Reuse parsed results across projects when the PDF bytes and parsing settings match.
- Track each batch, check its status, resume polling, and verify downloaded files.
- Keep each project’s index and reading notes separate from the original parsing results.
- Recover the exact PDF used for parsing offline, even if the local file has changed, provided the verified cache is intact.
- Diagnose failures with redacted logs that record processing stages, HTTP status codes, and errors reported by MinerU.

**Before uploading a paper**, make sure you have permission to send it to MinerU. New parsing jobs upload the PDF to the service. Respect confidentiality and local-only requirements.

## Installation

[Download v0.1.0](https://github.com/whywhybe/mineru-for-research/releases/download/v0.1.0/mineru-for-research-v0.1.0.zip) · [Changes and checksum](CHANGELOG.md)

For the packaged installation, extract the ZIP and place the `mineru-for-research` folder in your Codex skills directory. Before upgrading, back up the old folder and retain your local `config.json`. You can also install from source using the commands below.

Use Python 3.10 or later. Install `requests` in the Python environment that will run the reader.

```sh
git clone https://github.com/whywhybe/mineru-for-research.git
cd mineru-for-research
python -m pip install -r requirements.txt
```

Copy the entire `skill/` folder into your Codex skills directory and rename the copy to `mineru-for-research`. Back up an existing installation first. If `CODEX_HOME` is set, install the copy at `$CODEX_HOME/skills/mineru-for-research`. The installed directory should contain `SKILL.md`, `scripts/`, and `references/` directly.

Set up a MinerU Precision API token locally. Never paste it into chat, put it in a command argument, or commit it.

- **Windows** users can run `scripts/configure-token.ps1` from the installed skill directory in their own PowerShell session. The script prompts for the token and encrypts it with DPAPI for the current user.
- **All platforms** can supply `MINERU_API_TOKEN` through the local environment or a secret manager. A nonempty value takes precedence over the Windows credential.

To rotate a token, rerun `scripts/configure-token.ps1` under the same Windows account. If the process already has `MINERU_API_TOKEN`, update its source or remove the override to use the encrypted credential. Keep the secret out of Codex chat.

## Usage

Try asking Codex to investigate a specific question.

> Use `$mineru-for-research` to read `paper.pdf`. What assumptions does Theorem 1 need? Check its proof in the appendix and record which sections you examined.

You can also run the parser from the cloned repository root. For an installed copy, replace `skill/scripts/reader.py` with the path to its `scripts/reader.py`.

```sh
python skill/scripts/reader.py "/path/to/paper.pdf" --project "/path/to/research-project" --title "Paper title"
```

The reader defaults to English (`en`). Add `--language ch` for Chinese papers and `--ocr` for scans that need OCR. The script accepts a PDF file or a direct HTTPS PDF URL, up to 200 MiB.

When `state=done`, use `markdown` for the text, `structured_json` for tables and formulas, and `original_pdf` to verify citations. Save the returned `cache_id` for future lookups.

With `--project`, the reader updates `literature/index.json` and creates a reading copy and `literature/library.json`. Add `--reference-only` for the index alone. Check `library_error` separately after a successful parse and retry registration from cache if needed. Keep manual notes in `literature/notes/`. Omit the project option to use only the global cache.

The default cache is `~/Documents/Codex/MinerU-Library`. In descending order of priority, the reader uses `--cache-root`, `MINERU_CACHE_ROOT`, the `cache_root` entry in `config.json` next to `SKILL.md`, then the default. Keep this local configuration out of version control.

## Project literature libraries

Start with `lookup` for an existing paper. Use `plan` to preview a legacy index without writing. After reviewing any gaps, use `import` for the selected materials. Replace `PROJECT`, `CACHE_ID` and `ENTRY` with the project root, cache identifier and returned entry identifier. The following examples run from the repository root.

```sh
python -B skill/scripts/library.py --project PROJECT lookup "Paper title"
python -B skill/scripts/library.py --project PROJECT plan
python -B skill/scripts/library.py --project PROJECT import --only CACHE_ID
python -B skill/scripts/library.py --project PROJECT search "Theorem 1" --limit 5
python -B skill/scripts/library.py --project PROJECT read ENTRY --page 4
python -B skill/scripts/library.py --project PROJECT record ENTRY --question "Assumptions" --finding "See Theorem 1" --pending "Verify appendix"
```

- [Project setup](skill/references/library.md) covers `reference`, `reading` and `archive`. The default `reading` copy retains the PDF text, content list and referenced images. Keep the shared cache for recovery. Review the project’s Git and backup rules before sharing.
- [Discovery](skill/references/discovery.md) supports precise line, block and parsed-page locations. Use `reindex` for optional local SQLite FTS5 indexing, `--also` to include named projects and `--semantic` for local term co-occurrence. No model downloads or background services are required.
- [Reading history](skill/references/evidence.md) covers `alias`, `collection`, `record` and `history`. Separate versions, findings, unresolved questions and actual verification. Parsed pages still require checking against the original.
- [Local formats](skill/references/formats.md) describes `add` for Markdown, LaTeX, BibTeX, XML, HTML, code, spreadsheets, Word, PowerPoint, EPUB and images. Native readers preserve source locations. Images provide metadata and the original for inspection, without automatic OCR.
- [Migration](skill/references/portability.md) covers `zotero` for offline JSON matching, `export` for selected materials and `verify` for the relocated copy. The default export omits private text and reading history. Review attachments and permissions before sharing anything.

Library queries work offline. You can continue a saved parsing job with `python skill/scripts/reader.py --resume CACHE_ID` without fetching the source again. An unfinished remote job still needs network access and a Token. See [batch recovery](skill/references/resume.md).

When using DPAPI in a Windows Codex sandbox, use the normal approval flow to run the entire `reader.py` command under the account that saved the credential, starting with the first remote parse or batch query. Keep the same context and cache root for later queries. The reader never elevates itself. Library lookups, completed local results and `--original` need no credentials. See [credentials](skill/references/credentials.md).

## Uploads, polling, and resuming a batch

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

**Before batch creation**, a local credential error or explicit API authentication rejection can leave the cache in `prepared`. Use the `cache_id` in the error to submit the saved original. Keep the original `--cache-root`, project, title and registration options. The following command **creates a batch and uploads the PDF** without fetching the source URL again.

```sh
python skill/scripts/reader.py --submit-prepared CACHE_ID --cache-root "/path/to/cache"
```

Under the cache lock, the reader checks the manifest, parsing parameters and `source.pdf` hash. It reuses the saved language and OCR settings. An existing batch, uncertain submission, upload history or damaged snapshot blocks submission. Do not combine `--submit-prepared` with a source, `--language`, `--ocr`, `--resume`, `--recover` or retry options. For an existing batch prefer `--resume CACHE_ID`, which never uploads again.

For a status check without fetching the source or results, replace `CACHE_ID` with the saved ID and use the original cache root.

```sh
python skill/scripts/reader.py --status CACHE_ID --cache-root "/path/to/cache"
```

`--status` needs a token, makes at most one GET, and records the observation without changing local processing state. On success, `state=queried` means the query succeeded. Check `current_remote_state` and `last_successful_query_at` for the result. After a query failure, `last_known_remote_state` is historical. When the remote job is done, use `--resume CACHE_ID` to download the result.

## Keeping and recovering the original PDF

The reader keeps a snapshot during parsing. It removes redundant copies only if a PDF in the result ZIP matches the input SHA-256 hash.

| Input | What the reader keeps |
|---|---|
| Local PDF | The user’s file stays untouched. The reader records its path and hash, keeps the ZIP as a backup, and removes identical standalone cache copies. If the file changed or moved before completion, it keeps a verified extracted copy. |
| PDF from a URL | The reader keeps one verified extracted copy and removes the outer `source.pdf` and redundant identical copies. |
| No matching PDF in the ZIP | The reader keeps `source.pdf`. The filename `origin.pdf` alone cannot establish a match. |

If the original moved, changed, or disappeared, use a completed cache that passes integrity checks.

```sh
python skill/scripts/reader.py --original CACHE_ID --cache-root "/path/to/cache"
```

The command returns the `original_pdf` path and restores the parsed version from the verified ZIP if needed. It works offline without reading a token or overwriting your current file. The reader leaves older completed caches in place. Some real ZIPs contained a PDF with different bytes, so deduplication is not always possible.

## Diagnosing failures and retrying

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
python skill/scripts/reader.py --archive-failed CACHE_ID --cache-root "/path/to/cache"
python skill/scripts/reader.py "/path/to/paper.pdf" --cache-root "/path/to/cache" --retry-from ARCHIVE_NAME
```

Keep the original PDF and parsing settings, including the same `--language` and `--ocr` flags. The archive retains the failed cache, manifest, and logs. The new attempt references the old batch and manifest hash. See [Diagnostics and recovery](skill/references/diagnostics.md).

## Workflow scope

The skill handles the PDF reading step that Codex controls in regular chats, PDF skills, and ARS workflows. Remote plugins may use their own parsers. Preserve downstream source checks and verify cited page numbers against the original PDF. A completed parse only tells you that files are ready. Record what you actually read and check formulas, tables, and conclusions separately.

To make this the default, add a rule to your own instructions asking Codex to use the skill when research requires parsing a PDF and to report failures without silently switching methods. Metadata lookups, PDF creation, and reliable existing Markdown or LaTeX can skip parsing. Installation leaves your global instructions unchanged.

## Tokens and reminders

The reader makes no scheduled or preflight API calls to check expiry. Only an actual API authentication rejection prompts token replacement. You can still read completed local results without a token.

On Windows, the configuration script can prepare a one-time reminder request for 09:00 Asia/Shanghai on the day before expiry. Scheduling requires your authorization and a supported scheduling tool. The request stays pending until a tool schedules it. See [Setup and operations](skill/references/operations.md).

## Verification and limitations

```sh
python -m unittest discover -s skill/scripts -p "test_*.py"
```

Offline tests cover upload and recovery, cache integrity, project registration, search and reading, evidence revisions, native locations and migration verification.

A live test with a one-page synthetic PDF observed `waiting-file → pending → running → done` with one batch and one upload. After a change to the short-wait cutoff, offline checks used a simulated clock, the observed sequence, and the returned ZIP.

A separate live Windows test used a one-page synthetic document. After the sandbox saved the PDF, the credential owner used `--submit-prepared` to submit it and `--resume` to continue to `done`. Logs showed a single POST and a single PUT. We checked the returned Markdown, JSON and cached file hashes.

End-to-end testing is incomplete across regular chat, the official PDF skill, and ARS. Page mapping and scientific accuracy remain unverified. DPAPI setup is Windows-only. End-to-end support on other operating systems is unconfirmed.

See [SKILL.md](skill/SKILL.md) for the full workflow. The repository excludes private conversations, cached papers, local configuration, and credentials.
