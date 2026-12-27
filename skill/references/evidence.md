# Reading records and evidence

These project library commands use the local catalog. Place the global
`--project` and `--cache-root` options before the subcommand. Command handlers
return JSON objects. Use an exact entry ID to cite one material, including its
role, version and revision. Use a work selector for grouping and work history.

## Aliases and collections

- `alias WORK ALIAS [--remove]` adds or removes an alias. Use an exact work ID
  or an unambiguous title or alias. Title and alias matching ignores case and
  whitespace differences. An exact work ID takes precedence. Ambiguous names
  return candidate work IDs.
- `collection list` lists the project's named collections.
- `collection show NAME` returns the current ordered work IDs.
- `collection set NAME WORK [WORK ...]` creates or replaces an ordered
  selection. Repeated work IDs are collapsed at their first occurrence.
- `collection remove NAME` removes the live collection. Earlier reading
  records keep their snapshots.

## Record a reading or a finding

Use `record ENTRY --question QUESTION --finding FINDING` for a short record.
An entry ID has the form `e-` plus 24 lowercase hexadecimal digits. Supply
`--scope TEXT` to describe what was actually read. Supply repeatable
`--pending TEXT` and optional `--next TEXT` for follow-up. A pending-only
record can omit the finding. The scope stays unknown when omitted. An entry's
presence in the catalog or at a locator does not establish reading.

For detailed evidence, add whichever fields apply.

| Option | Meaning |
| --- | --- |
| `--kind KIND` | `reading` (default), `author-claim`, `derivation`, `counterexample`, `implementation`, or `experiment`. Use separate records for distinct findings or sources. |
| `--line START[:END]` | Repeatable inclusive, 1-based line ranges in the entry's registered Markdown. `--line-file REL` selects a different registered UTF-8 file. |
| `--block INDEX0` | Repeatable raw MinerU content-list indices, starting at zero. Any stored `parse_page_idx0` also starts at zero and refers to the parse. |
| `--original-location TEXT` | A section, formula, table, or other original-source locator. This can be recorded while the original is unavailable. |
| `--verify-original` | The caller attests to having checked the specified original location. The command requires an explicit location and verifies the catalog's registered original against the recorded source SHA-256. It does not inspect page content. |
| `--original-page PAGE1`, `--printed-page LABEL` | Repeatable physical pages (positive, 1-based) or printed labels as seen in the original. Both require `--verify-original`. The command does not infer pages from MinerU or a page map, or check the original's physical page count. |
| `--proof-rechecked`, `--experiment-reproduced`, `--user-read` | Independent, explicit attestations. Omitted attestations are unknown. |
| `--note notes/FILE` | Link to an existing handwritten note under the project's `literature/notes/`. Recording does not create or edit the note. |
| `--collection NAME` | Save the ordered work IDs from this collection at the time of recording. The cited entry must belong to one of those works. The SHA-256 covers the collection name and work IDs as UTF-8 JSON with sorted keys, compact separators and unescaped Unicode. The cited material and each selected artifact have separate hashes. |
| `--supersedes EVIDENCE_ID` | Replace one current record for the same question. Questions match after whitespace normalization and case folding. The prior record and its original snapshot remain available. |

Locator files must be registered for the exact entry and match their catalog
hashes. Equivalent record submissions return the existing record with
`created: false`. The result is `{"record": ..., "created": ...}`.

## Find evidence and resume reading

Use `history --question QUESTION`, `history --work WORK`, or
`history --entry ENTRY`. When combined, filters intersect. Question matching
is exact after whitespace normalization and case folding. Results show the
newest current records first. Add `--all` to include superseded records, or
`--pending` to show only records with explicit open items or warnings. A
removed entry can still be used as a history filter.

Each result contains the saved record, any replacing record ID, and live
warnings. `resume` is the newest visible current record with a next location,
open item, or warning, and includes its saved scope. If it is absent,
`resume` is null.

History checks the availability and integrity of anchored files and previously
verified originals. A later parse revision of the same role, format and
version triggers a warning. An additional version in that role and format
triggers a separate warning if it was absent when the record was made, without
ranking edition names. Main and supplement entries are tracked separately.
An earlier attestation is historical. It stays in the record if the original
later becomes unavailable, alongside the availability warning. Resolve an
invalid locator on the appropriate edition and make a replacement record for
the same question. History does not retarget old locations or read other
sources to fill gaps.

## Offline test

From the repository root, run
`python -B -m unittest discover -s skill/scripts -p test_evidence.py -v`.
The tests use temporary catalogs and a module substitute.
