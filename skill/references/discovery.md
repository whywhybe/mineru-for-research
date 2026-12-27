# Local discovery and bounded reading

Pass the project root before the subcommand. Each project has its own
`literature/` directory. `search` and `read` work offline and leave the
catalog, files, SQLite index, and logs untouched. Each additional search
root must be selected explicitly. These commands do not use the global
cache.

## Find material

- `search "model consensus"` matches phrases in work labels and individual
  passages. Results include the project, source kind, reason, matching
  text, and available position. Hits for versions, notes, and evidence
  can be grouped with the associated work.
- `search "BRDL" --exact` prioritizes exact titles, aliases, collection
  names, IDs, citation identifiers, filenames, and complete passages.
  Notes can link back to a work via a recorded evidence pointer or an
  exact known material ID. Search also checks project topics and returns
  both current and superseded evidence when matched.
- `search "哪些算法满足模型共识" --question --limit 10` also matches
  individual terms or adjacent Chinese character pairs.
- `search "resilience" --also ../related-project --also ../archive`
  includes two selected projects. Across projects, a shared cataloged
  source digest or DOI connects matching work groups.
- `search "robustness" --semantic` optionally expands terms through
  co-occurrence in local passages. For example, if local text connects
  `robustness` with `resilience`, a passage about `resilience` may match
  through that link. This uses local corpus statistics with no model or
  network access. The output reports expansion terms and labels these
  results. It considers up to 50,000 nonempty passages per project.
- Search returns at most 20 groups by default with a maximum of 100.
  Each group contains up to eight representative hits. Unavailable or
  changed source files are reported in `issues`.

## Maintain the optional index

Run `reindex` to create or update `literature/.discovery.sqlite3`. Run
`reindex --rebuild` to recreate it from the current project. The index
contains normalized searchable text and can be recreated at any time.
Treat it as part of the project's local research material.

SQLite FTS5 with its trigram tokenizer accelerates queries that can use
the index. The scanner handles unavailable or damaged indexes, short terms,
and sources whose file metadata or catalog digest has changed.
Before using a material excerpt, discovery checks the file against its
registered SHA-256. Indexed searches can skip reading unchanged files
outside the candidate set. Legacy notes have no catalog digest, so their
index freshness uses file metadata. Reindexing identifies and updates
new, changed, and removed sources and publishes the SQLite file atomically.
When source fingerprints match and the existing index passes read-only
integrity checks, reindexing skips copying or writing the SQLite file.
Search and read can still run on a read-only project copy.

## Read a known location

Use an entry ID, a work slug with a single readable entry, or an old
note path relative to `literature/` such as `notes/20261223.md`.
Old notes in `notes/`, `docs/`, `topics/`, and `synthesis/` can be read
by physical text line. Choose at most one selector.

- `read ENTRY --lines 97:111` reads a 1-based inclusive line range.
- `read ENTRY --page 4:6` reads blocks on 1-based MinerU **parsed pages**.
  A supplied catalog page mapping is labeled as manual and unverified.
- `read ENTRY --block 57:59` reads 0-based inclusive structure indices.
- `read ENTRY --locator "sheet Data!B7"` selects an exact stored native
  locator string and returns the saved text with its original whitespace.
  A JSON object selects matching fields in a structured
  locator. PDF structural anchors can also be given as
  `{"content_list_index0":57}` or `{"page_idx0":3}`.
- `read --resume TOKEN` continues a previous bounded read from the same
  source bytes. Use the `resume` value in the response. A changed source
  invalidates the token.

Each read defaults to 40 items and 12,000 text characters. Use `--limit`
and `--max-chars` to adjust the bounds up to 200 items and 40,000 text
characters. A continuation can resume within a long line or block.
Discovery handles individual UTF-8 sources up to 32 MiB. Use the
material's checked structure or original source for deeper verification.
