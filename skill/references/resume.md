# Recover a saved MinerU task

Use the cache ID from the failed or pending run, the same cache root and the same project options. Read the current error's `recovery_action` and `retry_mode` before choosing a command. On Windows, use the [approved user context](credentials.md) for remote operations.

## Before the first upload

When a local credential failure or an explicit API authentication rejection leaves `state=prepared` without a batch ID, resolve the credential problem first. For an authorized first upload, run the following command once.

```text
python scripts/reader.py --cache-root CACHE_ROOT --submit-prepared CACHE_ID --project PROJECT_ROOT --title "Paper title"
```

This command can create a batch and upload a PDF. It checks the manifest, ID, saved parsing parameters and cached `source.pdf` under the cache lock. It reuses the original language and OCR choices. It never fetches the source URL or opens the original external file. Omit source, language, OCR and recovery flags. Keep `--reference-only` if originally selected.

Missing, damaged or contradictory records stop locally. If an earlier POST may have succeeded (`submission_unknown` with no batch ID), reconcile it through the service account. Never edit a manifest to enable submission. If a batch already exists, use the commands below. If the result is already complete, reuse it offline.

## With a saved batch

```text
python scripts/reader.py --cache-root CACHE_ROOT --resume CACHE_ID [--wait SECONDS]
python scripts/reader.py --cache-root CACHE_ROOT --resume CACHE_ID --redownload-result
python scripts/reader.py --cache-root CACHE_ROOT --status CACHE_ID
```

`--resume` uses the parameters and batch ID recorded in the local manifest. It checks the cached PDF snapshot for an unfinished run, queries the saved batch and downloads the ZIP when needed. It never contacts the original source URL, opens the original input path, creates a batch or repeats an upload. A completed cache can be reused offline. If its original was previously available only at the external path with a verified copy in the ZIP, resume restores a local copy from the ZIP. `--status` performs one status query without downloading the result. `--wait 0` performs one poll for an unfinished run.

Neither `--resume` nor `--recover` can upload. For an intact, unsubmitted snapshot they report `PREPARED_NOT_SUBMITTED`. An absent cache, invalid identity, uncertain submission or previously failed attempt requires inspection. If a batch returns `pending`, continue with `--resume CACHE_ID`. See [diagnostics](diagnostics.md) for upload reconciliation and linked retries.

Use `--redownload-result` when a saved task has a damaged result ZIP and extraction has yet to succeed. The existing ZIP is retained in `artifacts/` before fetching a replacement. The legacy form `reader.py SOURCE --redownload-result` still reads the source to identify the cache by PDF bytes and parsing parameters. If it finds no matching batch, it stops without submitting. Existing verified completed results are reused.

## Project registration

```text
python scripts/reader.py --cache-root CACHE_ROOT --resume CACHE_ID --project PROJECT_ROOT --title "Paper title"
```

When the CLI returns `done` with `--project`, it writes the compatible `literature/index.json` entry and registers the completed cache in the project library. A successful registration appears in `library`. On registration failure, the CLI still returns `done` with `library_error`. Repeat the command to retry registration from the verified completed cache. Add `--reference-only` to update only the legacy index. Direct Python calls to `ingest(args)` retain their existing project-index behavior.
