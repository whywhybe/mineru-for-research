# Offline extraction for non-PDF sources

The project library uses the Python 3.10+ standard-library entry point
**formats.extract(path: Path) -> dict**. Pass one local source file. The result
has its lower-case extension without a dot (**format**), a searchable Markdown
projection (**markdown**), ordered **blocks** with string **text** and
**locator** fields, and optional format-specific **metadata**. A failed or
unsupported extraction raises **ValueError**. The caller stores the original
and records its digest. This module creates no files, executes no source code
or formulas, and makes no requests.

The Markdown wraps source text in a fenced block so HTML, links, and images
from the material stay inert in the projection. Use the original to compare
layout, styles, symbols, tables, images, and calculations.

| Inputs | Native positions and extraction scope |
| --- | --- |
| Markdown, TXT, TeX, BibTeX, and source code such as Python, R, shell, Julia, JavaScript, or C++ | One-based physical lines. Markdown ATX headings, simple TeX section commands, and BibTeX entry keys provide additional context. Notebooks use JSON Pointers. TeX imports and macros are not evaluated. |
| HTML and HTM | One-based source line and column of a text block, with an enclosing element ID when available. Script, style, template, and noscript contents are skipped. |
| XML, JATS, NXML | Indexed element paths using local names, with the element ID when available. JATS paragraphs, titles, and table cells include their inline text. Paths are source-navigation labels. |
| CSV and TSV | One-based logical record, field, and physical line span. A quoted multiline field remains together. Rows include the header if present. Empty fields are represented as two quotation marks. |
| JSON, JSONL | JSON Pointer to each leaf or empty container. The empty pointer denotes the root. In JSONL, the pointer is relative to its record and includes the physical line. Duplicate keys and non-finite numbers are rejected. |
| XLSX | Actual sheet name, A1 cell address, and sheet state, including hidden and very hidden sheets. Stored values are read without applying Excel display formats. Formulas include their stored expression or shared/array references and report when a cached value is missing. Formula values are never recomputed. Workbook metadata lists sheets in workbook order. |
| DOCX | Body paragraph order, title and subtitle paragraph styles, heading level from outline or paragraph style when available, and ordinal tables, rows, cells, and paragraphs. Table cells refer to stored XML cells, including in merged tables. Original page numbers, other parts such as comments and headers, and full revision reconstruction are outside this projection. |
| PPTX | Presentation-order slide number, package part, shape order and shape ID when available, text paragraph or table cell. Speaker notes have their own locations. Masters, drawing geometry, and media pixels are outside this projection. |
| EPUB | Spine order, content part, source line/column, and HTML IDs. Unsupported spine media types are listed in metadata. Encrypted or DRM-protected content cannot be read. |
| PNG, JPEG, GIF, WebP, BMP, classic TIFF, and SVG | Metadata from the original image header, such as dimensions or SVG viewport. No OCR, rendering, pixel validation, or visual inspection is performed. TIFF describes the first image directory. |

Plain-text inputs use UTF-8, UTF-8 with BOM, or UTF-16 with BOM.
XML rejects internal DTD subsets and entity declarations. There are two
DOCTYPE forms that the extractor discards before XML parsing. Both require
UTF-8 (a BOM is allowed), a single declaration in the prolog, and a matching
root element.

- JATS article XML may declare an NLM PUBLIC identifier for the JATS
  archiving, publishing, or authoring DTD, including common OASIS Tables and
  MathML variants. The system identifier must be a recognized DTD filename
  alone or an HTTP(S) URL on jats.nlm.nih.gov or dtd.nlm.nih.gov with a safe
  path. An example is the PMC basename JATS-archive-oasis-article1-3-mathml3.dtd.
- An EPUB XHTML spine document may use the literal `<!DOCTYPE html>` with
  XML whitespace. The EPUB manifest, container, and other XML parts do not
  accept this declaration.

External DTDs are never read or fetched. A document that depends on entities
defined only in an external DTD still fails extraction.

Archives stay in memory and use limits on
source size (64 MiB), member count (4,096), expanded member size (24 MiB),
total expanded/read size (96 MiB), expansion ratio (250:1 above 1 MiB), and
extracted text/blocks. Unsafe member names, duplicate members, symbolic links,
and encrypted ZIP members are rejected. ZIP packages may use stored or deflate compression. External relationships are never
followed. Python's CSV field-size limit also applies.

Run the offline format tests from the repository root with
**python -B skill/scripts/test_formats.py**.
