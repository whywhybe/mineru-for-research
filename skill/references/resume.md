# Resume a saved MinerU batch

Use the cache ID from a previous run and the same cache root.

```text
python scripts/reader.py --cache-root CACHE_ROOT --resume CACHE_ID [--wait SECONDS]
python scripts/reader.py --cache-root CACHE_ROOT --resume CACHE_ID --redownload-result
python scripts/reader.py --cache-root CACHE_ROOT --status CACHE_ID
```

`--resume` uses the parameters and batch ID recorded in the local manifest. It checks the cached PDF snapshot for an unfinished run, queries the saved batch and downloads the ZIP when needed. It never contacts the original source URL, opens the original input path, creates a batch or repeats an upload. A completed cache can be reused offline. If its original was previously available only at the external path with a verified copy in the ZIP, resume restores a local copy from the ZIP. `--status` performs one status query without downloading the result. `--wait 0` performs one poll for an unfinished run.

An absent cache, invalid identity, missing batch ID for an unfinished run or previously failed attempt requires inspection of the local records. A resumable task may still return `pending`, in which case the same command can be run again. Keep the same cache root. See [diagnostics](diagnostics.md) for upload reconciliation and linked retries.

Use `--redownload-result` when a saved task has a damaged result ZIP and extraction has yet to succeed. The existing ZIP is retained in `artifacts/` before fetching a replacement. The legacy form `reader.py SOURCE --redownload-result` still reads the source to identify the cache by PDF bytes and parsing parameters. If it finds no matching batch, it stops without submitting. Existing verified completed results are reused.

## Project registration

```text
python scripts/reader.py --cache-root CACHE_ROOT --resume CACHE_ID --project PROJECT_ROOT --title "Paper title"
```

When the CLI returns `done` with `--project`, it writes the compatible `literature/index.json` entry and registers the completed cache in the project library. A successful registration appears in `library`. On registration failure, the CLI still returns `done` with `library_error`. Repeat the command to retry registration from the verified completed cache. Add `--reference-only` to update only the legacy index. Direct Python calls to `ingest(args)` retain their existing project-index behavior.
