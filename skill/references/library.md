# Project library

Use `python -B scripts/library.py --project PROJECT [--cache-root CACHE] COMMAND` in this skill directory. Use `--help` after a command for its options. Projects must already exist. The project defaults to the working directory. The reader and the library share the cache settings in [operations](operations.md). No command here submits work to MinerU.

## Choosing an action

- For an existing paper use `lookup "title or alias"` or `lookup CACHE_ID`. Check all candidates, roles and revisions. Project Markdown takes priority. Legacy entries and missing copies can return a separate verified cache path. A fallback is a candidate, never proof of the original reading location. For a gap check local paths and hashes first. Ask before uploading anything outside established authorization.
- `plan` reads schema 1 of `literature/index.json`, resolves project-relative `local_directory` or the shared cache, validates every listed hash and reports gaps. It writes no library files. Both slash styles are supported. Only exact cache IDs in notes link automatically. This does not certify a scientific relationship. Nonzero exit status 2 with a gaps list means some materials require attention.
- On an explicit request to build or update the library, use `import` after reviewing the preview. Both commands accept repeated `--only CACHE_ID` to limit scope or identify an unlisted cache. A batch preserves good items when one item fails. Repeat after resolving gaps. Inspect the returned `items`, `catalog`, `gaps` and any navigation warning.
- New PDF results with `reader.py --project PROJECT` automatically register a reading copy. A failed registration returns `library_error` alongside a completed parse. Diagnose with `plan --only CACHE_ID` and retry the local import without submitting again. For explicit grouping, use `reader.py --reference-only --project PROJECT` to write just the legacy index, then assign that cache in a single import.
- `refresh` updates backlinks to existing notes and rebuilds navigation. It never replaces a page whose generated body has been changed. If README is occupied, use the returned CATALOG path. If both are occupied, consult the JSON catalog. Notes stay under `literature/notes/` and maintained topics under `literature/docs/`. The optional search index is managed separately by `reindex`.

## Selection and identity

```sh
python -B scripts/library.py --project PROJECT plan --only CACHE_ID
python -B scripts/library.py --project PROJECT import --only CACHE_ID --work robust --version accepted --role main
python -B scripts/library.py --project PROJECT describe robust --title "Example title" --citation-key Example2026
python -B scripts/library.py --project PROJECT add supplement.xml --work robust --role supplement
python -B scripts/library.py --project PROJECT add method.py --work robust --role code --commit abcde12 --code-path src/method.py
python -B scripts/library.py --project PROJECT alias robust "Short name"
python -B scripts/library.py --project PROJECT lookup robust
```

`--work`, `--role` and `--version` are stable ASCII slugs (letters, digits, dash, underscore). Titles and aliases may use Unicode. Provide a different role for each separately referenced attachment or book chapter, and a distinct version for each edition. Changing the payload, projection mode or page map creates a separate entry. No merging on title similarity. Use `describe WORK --doi DOI` with a confirmed bare DOI. For code, optional `--repository` stores a public identifier alongside `--commit` and `--code-path`. Verify commit and working-tree status separately. A recorded hash covers the actual submitted file. Never include credentials or signed URLs.

For a segmented document, set `--pdf-start 14 --print-start 1` on a single PDF import to map its first parsed page to the corresponding original physical and printed pages. Only use constant offsets within a verified continuous range. Keep exceptions with the evidence. A projected page number is not an original-page verification.

## Storage modes and integrity

Both `import` and native `add` take `--mode`.

- `reference` stores metadata only. No saved content is available for full-text search.
- `reading` is the default. PDF data includes full Markdown, the recognized content list and referenced local images. The reader expects one `full.md` and one `*_content_list.json` in the same result tree. Missing local links or an unsupported structure need inspection. Existing chapter materials in the project can be registered in place. Native formats keep the submitted original, text projection and native locators. Source code and active markup retain their exact bytes under `original.bin`, with the extension recorded in the catalog. Never execute stored originals.
- `archive` for PDFs adds the hash-matched original and available images and structural JSON. The original must be a verified cache file or a matching ZIP member. An unavailable original remains a gap. Native material already retains its source in reading mode.

`library.json` under `literature/` is authoritative for works, entries, collections and evidence. Its paths are relative. Source snapshots are stored under `works/WORK/ROLE/VERSION/`. They describe registration, while later reading history and backlinks live in the catalog. Keep the catalog and its material directories together. Writes use a project lock, staged material directories and atomic catalog replacement. A failure before publication may leave a verified directory that an identical import can reuse. Never modify raw payloads or delete the shared cache as part of project cleanup. Correct OCR in a separate note and cite the original locator. A hash mismatch is a reason to inspect the source, never a reason to reupload automatically.

A work ID groups material. An entry ID pins one specific reading revision. See [discovery](discovery.md), [evidence](evidence.md), [native readers](formats.md) and [portable exports](portability.md). Protect project files, SQLite indexes and backups as private research data. Do not change Git tracking or share material without authorization.
