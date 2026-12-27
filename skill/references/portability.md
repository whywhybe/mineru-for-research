# Offline project migration and Zotero links

Run these subcommands through the project library CLI. Put global options before
the subcommand. `--project` points to a directory containing `literature/`.

```text
--project SOURCE export DESTINATION [--work ID ...] [--portable] [--originals] [--with-evidence]
--project DESTINATION verify
--project PROJECT zotero EXPORT.json --key KEY --work ID
--project PROJECT zotero EXPORT.json --doi DOI [--work ID]
```

## Export and verify

`export` creates a new local directory whose parent already exists. An existing
destination or a destination inside the source `literature/` is an error. Repeat
`--work` to select exact work IDs. Omitting it selects every work.

- The default exports an allowlisted catalog, filtered collections, and a
  missing-material list. The catalog contains reference entries with a fresh
  `source.json` for each entry.
- `--portable` adds hash-checked Markdown, MinerU content-list JSON, and their
  referenced raster images. It accepts ordinary Markdown image links, Markdown
  reference images, HTML `img`/`source` image attributes, and MinerU
  `img_path`/`image_path` fields. The image paths must stay inside the entry
  directory and have compatible relative names. Each reading set is included
  as a unit so an exported reading entry can be opened without its source
  cache. It also preserves a validated repository-relative code path, commit
  identifier, source hash, and the catalog's stated commit verification status.
  The exporter performs no Git verification.
- `--originals` adds cataloged archive originals whose bytes match both the
  file hash and the entry's source hash. This option can be combined with
  `--portable`. The original filename is replaced with a generic filename.

`literature/migration.json` records omissions by entry and material. A
`not-selected` status reflects the export flags. `unavailable` means the
material is absent from the entry. `unavailable-or-unsafe` means the expected
files could not be checked or copied, or reading text or image paths failed
the portability checks. The result includes the omission list. An entry can
retain an original when its reading set fails verification.

Move or copy the new directory, then run `verify` against its new location.
Verification checks the catalog SHA-256, regenerated entry source metadata,
payload hashes, and the supported relative image references. It also checks
for unlisted files, symbolic links, and Windows junctions in `literature/`.
A valid export can have omissions, which the verification result reports.
Verify before editing the migrated library. The manifest is a local integrity
record and carries no signature or external authenticity guarantee.

The exporter reads project catalog records and their checked material paths.
It omits project evidence, notes, diagnostics, credentials, cache settings,
attachment paths, and source URLs from generated metadata. Ordinary exports
omit cache IDs. Local
paths and common credential or signed-link patterns found in the selected
Markdown and block JSON cause the affected reading set to be omitted. This text
filter has limited coverage. Opt-in originals and images keep their byte
identity, including any embedded metadata or links. Review the selected file
contents and retained bibliographic fields before sharing them. Select only
materials you have permission to copy. An exported `page_map` records a
manually supplied mapping.

## Include evidence explicitly

Combine `--with-evidence` with `--portable` to include the selected works'
recorded evidence along with checked reading files. Add `--originals` when a
record attests to checking an original. The export preserves evidence records
and their IDs verbatim, including line and block hashes, collection snapshots,
pending items, and the order and links of replacement history. A hash-shaped
MinerU cache ID is retained for a cited PDF when needed to preserve the
evidence's source identity.

An export fails if a matching record cannot migrate intact. Examples include
a sensitive path, credential, or signed link, a missing or changed reading
file, a referenced record or collection member outside the selected works,
a linked note without a recorded hash, or an original verification whose
file cannot be exported at the recorded relative path. A legacy locator
pointing to `original.py` or `original.html` cannot survive migration because
that original is exported as `original.bin`. The check preserves the legacy
record as written. Ordinary exports omit all project evidence records.

Verification checks the preserved evidence ID and collection snapshot hashes,
along with the source identity, links in the history, and the presence and
hashes of located files. This checks recorded evidence integrity. Review
research text and selected material contents before sharing the export.

## Link Zotero bibliography

Pass a local CSL JSON item array or Zotero JSON items export. Use `--key` with
an exact Zotero key or simple CSL ID and an explicit work ID. Use `--doi` for a
case-insensitive DOI match, including `doi:` and DOI URL prefixes. A DOI
selector alone requires exactly one matching work with a stored DOI or DOI
alias. Duplicate export matches, ambiguous catalog links, and conflicting
DOIs are errors. Title similarity plays no part in matching.

The command adds an allowlisted bibliography and attachment keys to the
selected work's catalog record. It preserves existing bibliographic fields
and attachment keys and adds newly available ones. It accepts attachment keys
from nested attachments and from Zotero attachment items whose `parentItem`
matches the selected item key. Paths, attachment contents, links, notes, and
account or library identifiers are excluded. The command reads the supplied
export file and writes only the project catalog through its normal lock. It
does not query a Zotero profile, use a Zotero API, or write to Zotero.

The module uses Python 3.10+ and the standard library. Run its offline tests
from the repository root with `python -B skill/scripts/test_portability.py -v`.
