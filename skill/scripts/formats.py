"""Bounded, offline extraction of local research supplements."""

from __future__ import annotations

import csv
import io
import json
import math
import posixpath
import re
import stat
import struct
import xml.etree.ElementTree as ET
import zipfile
import zlib
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit


MAX_FILE = 64 * 1024**2
MAX_MEMBER = 24 * 1024**2
MAX_EXPANDED = 96 * 1024**2
MAX_MEMBERS = 4096
MAX_BLOCKS = 100_000
MAX_DEPTH = 128

CODE = frozenset("""
py r rmd qmd ipynb jl sh bash ps1 bat cmd c h cc cpp cxx hpp java js jsx ts tsx
m matlab rs go rb php scala swift kt sql stan sas sps do f f90 cs lua pl
toml yaml yml ini cfg cmake make mk css scss
""".split())
TEXT = CODE | {"md", "markdown", "txt", "tex", "bib"}
IMAGES = {"png", "jpg", "jpeg", "gif", "webp", "bmp", "tif", "tiff", "svg"}
PACKAGES = {"xlsx", "docx", "pptx", "epub"}


class _Output:
    def __init__(self, extension: str):
        self.extension = extension
        self.blocks: list[dict] = []
        self.metadata: dict = {}
        self.text_size = 0

    def add(self, text: str, locator: str) -> None:
        if not text:
            return
        self.text_size += len(text) + len(locator)
        if len(self.blocks) >= MAX_BLOCKS or self.text_size > MAX_FILE:
            raise ValueError("Extraction exceeds the block or text limit")
        self.blocks.append({"text": text, "locator": locator})

    def result(self) -> dict:
        # Fences keep source markup, links, and script examples inert in Markdown.
        body = "\n\n".join(f"{b['locator']}\n{b['text']}" for b in self.blocks)
        fence = "~" * max(3, 1 + max((len(m[0]) for m in re.finditer(r"~{3,}", body)), default=0))
        result = {"format": self.extension, "markdown": f"{fence}\n{body}\n{fence}\n",
                  "blocks": self.blocks}
        if self.metadata:
            result["metadata"] = self.metadata
        return result


def _text(data: bytes) -> str:
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16")
    return data.decode("utf-8-sig")


def _lines(out: _Output, source: str) -> None:
    heading = ""
    for number, line in enumerate(io.StringIO(source, newline=None), 1):
        line = line.rstrip("\n")
        if out.extension in {"md", "markdown"}:
            match = re.match(r"^ {0,3}#{1,6}\s+(.+?)\s*#*\s*$", line)
        elif out.extension == "tex":
            match = re.match(r"^\s*\\(?:part|chapter|(?:sub)*section)\*?\s*\{([^{}]+)\}", line)
        elif out.extension == "bib":
            match = re.match(r"^\s*@\w+\s*[{(]\s*([^,\s]+)\s*,", line)
        else:
            match = None
        if match:
            heading = match[1]
        locator = f"line {number}"
        if heading:
            locator += f" ({heading})"
        out.add(line, locator)


def _pairs(pairs: list[tuple[str, object]]) -> dict:
    result: dict = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate JSON key: {key!r}")
        result[key] = value
    return result


def _finite(value: str) -> float:
    result = float(value)
    if not math.isfinite(result):
        raise ValueError("Non-finite JSON number")
    return result


def _json_values(out: _Output, value: object, prefix: str, pointer: str = "",
                 depth: int = 0) -> None:
    if depth > MAX_DEPTH:
        raise ValueError("JSON nesting exceeds the depth limit")
    if isinstance(value, dict) and value:
        for key, item in value.items():
            escaped = key.replace("~", "~0").replace("/", "~1")
            _json_values(out, item, prefix, f"{pointer}/{escaped}", depth + 1)
    elif isinstance(value, list) and value:
        for index, item in enumerate(value):
            _json_values(out, item, prefix, f"{pointer}/{index}", depth + 1)
    else:
        text = json.dumps(value, ensure_ascii=False)
        out.add(text.encode("utf-8", "backslashreplace").decode("utf-8"), f"{prefix} {pointer!r}")


def _json(out: _Output, source: str) -> None:
    def visit(document: str, prefix: str) -> None:
        value = json.loads(document, object_pairs_hook=_pairs, parse_float=_finite,
                           parse_constant=_finite)
        _json_values(out, value, prefix)

    if out.extension != "jsonl":
        visit(source, "JSON Pointer")
        return
    for number, line in enumerate(io.StringIO(source, newline=None), 1):
        if line.strip():
            try:
                visit(line, f"line {number} JSON Pointer")
            except ValueError as exc:
                raise ValueError(f"JSONL line {number}: {exc}") from exc


def _csv(out: _Output, source: str) -> None:
    rows = csv.reader(io.StringIO(source, newline=""),
                      delimiter="\t" if out.extension == "tsv" else ",", strict=True)
    last_line = 0
    for index, row in enumerate(rows, 1):
        first_line, last_line = last_line + 1, rows.line_num
        lines = str(first_line) if first_line == last_line else f"{first_line}-{last_line}"
        for field, value in enumerate(row, 1):
            out.add(value or '""', f"record {index}, field {field}, physical lines {lines}")


_XML_SPACE = re.compile(rb"[ \t\r\n]*")
_XML_DECLARATION = re.compile(rb"<!\s*(?:DOCTYPE|ENTITY)\b", re.I)
_EPUB_DOCTYPE = re.compile(rb"<!DOCTYPE[ \t\r\n]+html[ \t\r\n]*>")
_JATS_DOCTYPE = re.compile(
    rb"""<!DOCTYPE[ \t\r\n]+article[ \t\r\n]+PUBLIC[ \t\r\n]+"""
    rb"""(["'])([^"'<>&]+)\1[ \t\r\n]+(["'])([^"'<>&]+)\3[ \t\r\n]*>"""
)
_JATS_PUBLIC_ID = re.compile(
    rb"-//NLM//DTD (?:JATS \(Z39\.96\) )?(?:Journal )?"
    rb"(?:Archiving and Interchange|Publishing|Article Authoring|Authoring) DTD"
    rb"(?: with (?:OASIS Tables|MathML[23])){0,2} v[0-9]+\.[0-9]+ [0-9]{8}//EN"
)
_JATS_SYSTEM_ID = re.compile(
    rb"(?:https?://(?:jats|dtd)\.nlm\.nih\.gov/(?:[A-Za-z0-9_-][A-Za-z0-9_.-]*/)*)?"
    rb"(?:JATS-(?:archive(?:-oasis-)?article|(?:journal)?publishing(?:-oasis-article)?"
    rb"|articleauthoring)[0-9]+-[0-9]+(?:-mathml[23])?"
    rb"|(?:archivearticle|journalpublishing|articleauthoring)(?:[23])?)"
    rb"\.dtd"
)
_XML_ENCODING = re.compile(rb"""[ \t\r\n]encoding[ \t\r\n]*=[ \t\r\n]*(["'])([^"']+)\1""")


def _xml_prolog(data: bytes, end: int) -> bool:
    """Check that the declaration follows only XML prolog whitespace and markup."""
    position = 3 if data.startswith(b"\xef\xbb\xbf") else 0
    while position < end:
        position = _XML_SPACE.match(data, position, end).end()
        if position == end:
            return True
        if data.startswith(b"<!--", position):
            closing = b"-->"
        elif data.startswith(b"<?", position):
            closing = b"?>"
        else:
            return False
        close = data.find(closing, position + 2, end)
        if close == -1:
            return False
        position = close + len(closing)
    return position == end


def _strip_doctype(data: bytes, declaration: re.Match, profile: str) -> bytes:
    start = declaration.start()
    limit = start + 4096
    if profile == "epub":
        allowed = _EPUB_DOCTYPE.match(data, start, limit)
    elif profile == "jats":
        allowed = _JATS_DOCTYPE.match(data, start, limit)
        if allowed:
            public = re.sub(rb"[ \r\n]+", b" ", allowed[2]).strip(b" ")
            if not _JATS_PUBLIC_ID.fullmatch(public) or not _JATS_SYSTEM_ID.fullmatch(allowed[4]):
                allowed = None
    else:
        allowed = None
    if (not allowed or start > 64 * 1024 or not _xml_prolog(data, start)
            or _XML_DECLARATION.search(data, allowed.end())):
        raise ValueError("Unsafe XML declaration or unsupported DOCTYPE")
    beginning = 3 if data.startswith(b"\xef\xbb\xbf") else 0
    if data.startswith(b"<?xml", beginning) and data[beginning + 5] in b" \t\r\n":
        end = data.find(b"?>", beginning, start)
        encoding = _XML_ENCODING.search(data, beginning, end) if end != -1 else None
        if encoding and encoding[2].lower() != b"utf-8":
            raise ValueError("XML with an allowed DOCTYPE must use UTF-8")
    # Never pass even a permitted declaration into the XML parser. Preserve
    # offsets and line breaks when masking it.
    masked = re.sub(rb"[^\r\n]", b" ", allowed[0])
    return data[:start] + masked + data[allowed.end():]


def _xml(data: bytes, *, doctype: str = "") -> ET.Element:
    # Normalize UTF-16 for screening. A different encoding must be ASCII
    # compatible so markup can't hide the declaration tests.
    if data.startswith((b"\xff\xfe\x00\x00", b"\x00\x00\xfe\xff")):
        raise ValueError("UTF-32 XML is unsupported")
    encoding = None
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        encoding = "utf-16"
    elif data.startswith((b"\x00<", b"<\x00")):
        encoding = "utf-16-be" if data.startswith(b"\x00") else "utf-16-le"
    screened = data.decode(encoding).encode("utf-8") if encoding else data
    if b"\0" in screened:
        raise ValueError("Unsafe XML declaration or encoding")
    declaration = _XML_DECLARATION.search(screened)
    if declaration:
        if encoding:
            raise ValueError("Unsafe XML declaration or encoding: DOCTYPE requires UTF-8")
        data = _strip_doctype(data, declaration, doctype)


    # Check limits during parsing and avoid relying on platform Expat defaults.
    root = None
    nodes = depth = 0
    for event, element in ET.iterparse(io.BytesIO(data), events=("start", "end")):
        if event == "start":
            if root is None:
                root = element
            depth += 1
            nodes += 1
            if depth > MAX_DEPTH or nodes > 4 * MAX_BLOCKS:
                raise ValueError("XML exceeds the node or depth limit")
        else:
            depth -= 1
    if root is None:
        raise ValueError("Empty XML document")
    if declaration and _local(root.tag) != {"jats": "article", "epub": "html"}[doctype]:
        raise ValueError("XML root does not match the permitted DOCTYPE")
    return root


def _local(name: str) -> str:
    return name.rsplit("}", 1)[-1]


def _children(element: ET.Element, name: str):
    return (child for child in element if _local(child.tag) == name)


def _child(element: ET.Element, name: str) -> ET.Element | None:
    return next(_children(element, name), None)


def _text_at(element: ET.Element) -> str:
    return "".join(element.itertext()).strip()


def _xml_blocks(out: _Output, root: ET.Element) -> None:
    def visit(element: ET.Element, path: str, is_jats: bool) -> None:
        name = _local(element.tag)
        identifier = element.get("id") or element.get("{http://www.w3.org/XML/1998/namespace}id")
        label = f"{path} id={identifier!r}" if identifier else path
        if is_jats and name in {"p", "title", "article-title", "td", "th", "tex-math"}:
            out.add(_text_at(element), label)
            return
        direct = " ".join(part.strip() for part in
                          (element.text or "", *(child.tail or "" for child in element))
                          if part.strip())
        out.add(direct, label)
        siblings: Counter = Counter()
        for child in element:
            child_name = _local(child.tag)
            siblings[child_name] += 1
            visit(child, f"{path}/{child_name}[{siblings[child_name]}]", is_jats)

    name = _local(root.tag)
    visit(root, f"/{name}[1]", name in {"article", "article-set", "book", "book-part"})


class _HTML(HTMLParser):
    _breaks = frozenset("""
      p div section article aside header footer main nav h1 h2 h3 h4 h5 h6
      li dt dd blockquote pre title td th table tr caption figure figcaption br hr
    """.split())
    _hidden = {"script", "style", "template", "noscript"}
    _void = set("area base br col embed hr img input link meta param source track wbr".split())

    def __init__(self, out: _Output, member: str):
        super().__init__(convert_charrefs=True)
        self.out = out
        self.member = member
        self.stack: list[tuple[str, str]] = []
        self.hidden = 0
        self.start: tuple[int, int] | None = None
        self.fragments: list[str] = []

    def flush(self) -> None:
        if self.start is not None:
            line, column = self.start
            locator = f"{self.member}line {line}, column {column + 1}"
            anchor = next((anchor for _, anchor in reversed(self.stack) if anchor), "")
            if anchor:
                locator += f" #{anchor}"
            self.out.add("".join(self.fragments).strip(), locator)
        self.start = None
        self.fragments.clear()

    def handle_starttag(self, tag, attrs):
        if tag in self._hidden:
            self.hidden += 1
        if self.hidden:
            return
        anchor = dict(attrs).get("id") or ""
        if tag in self._breaks or anchor:
            self.flush()
        # HTML allows several block tags to close implicitly.
        if self.stack and tag in {"p", "li", "dt", "dd", "td", "th", "tr"}:
            if self.stack[-1][0] == tag:
                self.stack.pop()
        if tag not in self._void:
            if len(self.stack) >= MAX_DEPTH:
                raise ValueError("HTML nesting exceeds the depth limit")
            self.stack.append((tag, anchor))

    def handle_endtag(self, tag):
        if tag in self._hidden and self.hidden:
            self.hidden -= 1
            return
        if self.hidden:
            return
        for index in range(len(self.stack) - 1, -1, -1):
            if self.stack[index][0] == tag:
                if tag in self._breaks or any(anchor for _, anchor in self.stack[index:]):
                    self.flush()
                del self.stack[index:]
                return

    def handle_data(self, data):
        if self.hidden:
            return
        if self.start is None:
            if not data.strip():
                return
            self.start = self.getpos()
        self.fragments.append(data)


def _html(out: _Output, source: str, member: str = "") -> None:
    parser = _HTML(out, member)
    try:
        parser.feed(source.replace("\r\n", "\n").replace("\r", "\n"))
        parser.close()
    except AssertionError as exc:
        raise ValueError(f"Invalid HTML declaration: {exc}") from exc
    parser.flush()


def _member_name(name: str) -> str:
    if (not name or "\\" in name or any(ord(char) < 32 for char in name)
            or any(part in {"", ".", ".."} or ":" in part for part in name.split("/"))):
        raise ValueError(f"Unsafe ZIP member name: {name!r}")
    return name


class _Package:
    def __init__(self, archive: zipfile.ZipFile):
        self.archive = archive
        self.members: dict[str, zipfile.ZipInfo] = {}
        seen = set()
        entries = archive.infolist()
        if len(entries) > MAX_MEMBERS or sum(item.file_size for item in entries) > MAX_EXPANDED:
            raise ValueError("ZIP exceeds its entry or expanded-size limit")
        for item in entries:
            name = _member_name(item.orig_filename[:-1] if item.is_dir() else item.orig_filename)
            if name in seen or stat.S_ISLNK(item.external_attr >> 16) or item.flag_bits & 1:
                raise ValueError(f"Duplicate, symlink, or encrypted ZIP member: {name!r}")
            seen.add(name)
            if item.compress_type not in {zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED}:
                raise ValueError(f"Unsupported ZIP compression for {name!r}")
            if (item.file_size > MAX_MEMBER or
                    item.file_size > max(1024**2, item.compress_size * 250)):
                raise ValueError(f"ZIP member exceeds expansion limits: {name!r}")
            if not item.is_dir():
                self.members[name] = item
        self.bytes_read = 0

    def read(self, name: str) -> bytes:
        if name not in self.members:
            raise ValueError(f"Missing package part: {name}")
        item = self.members[name]
        self.bytes_read += item.file_size
        if self.bytes_read > MAX_EXPANDED:
            raise ValueError("ZIP exceeds the cumulative read limit")
        with self.archive.open(item) as stream:
            data = stream.read(item.file_size + 1)
        if len(data) != item.file_size:
            raise ValueError(f"ZIP part size mismatch: {name}")
        return data

    def xml(self, name: str) -> ET.Element:
        return _xml(self.read(name))

    def relationships(self, part: str) -> dict[str, tuple[str, str, bool]]:
        folder, filename = posixpath.split(part)
        name = posixpath.join(folder, "_rels", filename + ".rels")
        if name not in self.members:
            return {}
        result = {}
        for relation in _children(self.xml(name), "Relationship"):
            key, kind, target = (relation.get(attr, "") for attr in ("Id", "Type", "Target"))
            if not key or not kind or not target or key in result:
                raise ValueError(f"Invalid or duplicate relationship in {name}")
            result[key] = (kind.rsplit("/", 1)[-1], target,
                           relation.get("TargetMode", "").lower() == "external")
        return result


def _resolve(part: str, target: str) -> str:
    if any(ord(char) < 32 for char in target):
        raise ValueError("Control character in package target")
    uri = urlsplit(target)
    if uri.scheme or uri.netloc or uri.query or uri.fragment:
        raise ValueError(f"Unsafe package target: {target!r}")
    path = unquote(uri.path, errors="strict")
    if not path or "\\" in path:
        raise ValueError(f"Unsafe package target: {target!r}")
    base = "" if path.startswith("/") else posixpath.dirname(part)
    return _member_name(posixpath.normpath(posixpath.join(base, path.lstrip("/"))))


def _relation(part: str, relations: dict, *, kind: str, key: str | None = None) -> str | None:
    matches = ([relations[key]] if key in relations else []) if key is not None else [
        relation for relation in relations.values() if relation[0] == kind
    ]
    if not matches:
        return None
    if len(matches) != 1 or matches[0][0] != kind or matches[0][2]:
        raise ValueError(f"Invalid, ambiguous, or external {kind} relationship in {part or 'package root'}")
    return _resolve(part, matches[0][1])


def _required(value: str | None, label: str) -> str:
    if not value:
        raise ValueError(f"Missing {label}")
    return value


def _attr(element: ET.Element, name: str, default: str = "") -> str:
    return next((value for key, value in element.attrib.items() if _local(key) == name), default)


def _rid(element: ET.Element) -> str:
    return _required(next((value for key, value in element.attrib.items()
                           if key.endswith("/relationships}id")), None), "relationship ID")



def _runs(element: ET.Element) -> str:
    fragments = []
    for child in element.iter():
        name = _local(child.tag)
        if name == "t":
            fragments.append(child.text or "")
        elif name == "tab":
            fragments.append("\t")
        elif name in {"br", "cr"}:
            fragments.append("\n")
    return "".join(fragments)


def _spreadsheet_string(element: ET.Element) -> str:
    fragments = []
    for child in element:
        name = _local(child.tag)
        if name == "t":
            fragments.append(child.text or "")
        elif name == "r":
            text = _child(child, "t")
            if text is not None:
                fragments.append(text.text or "")
    return "".join(fragments)


def _xlsx(out: _Output, package: _Package, part: str, root: ET.Element) -> None:
    relations = package.relationships(part)
    shared_part = _relation(part, relations, kind="sharedStrings")
    shared = ([_spreadsheet_string(item) for item in _children(package.xml(shared_part), "si")]
              if shared_part else [])
    sheets = _child(root, "sheets")
    if sheets is None:
        raise ValueError("Missing workbook sheets")
    out.metadata["sheets"] = []
    for sheet in _children(sheets, "sheet"):
        name = _required(sheet.get("name"), "worksheet name")
        state = sheet.get("state", "visible")
        if state not in {"visible", "hidden", "veryHidden"}:
            raise ValueError(f"Invalid worksheet visibility: {state!r}")
        key = _rid(sheet)
        relation = relations.get(key)
        kind = relation[0] if relation else "worksheet"
        sheet_part = _required(_relation(part, relations, kind=kind, key=key), "worksheet part")
        info = {"name": name, "visibility": state, "part": sheet_part}
        out.metadata["sheets"].append(info)
        if kind != "worksheet":
            info["type"] = kind
            continue
        data = _child(package.xml(sheet_part), "sheetData")
        if data is None:
            continue
        seen = set()
        row_number = 0
        for row in _children(data, "row"):
            row_number = int(row.attrib.get("r", str(row_number + 1)))
            if not 1 <= row_number <= 1_048_576:
                raise ValueError(f"Invalid worksheet row: {row_number}")
            column = 0
            for cell in _children(row, "c"):
                coordinate = cell.get("r")
                if coordinate is not None:
                    match = re.fullmatch(r"([A-Z]{1,3})([1-9]\d{0,6})", coordinate)
                    if not match:
                        raise ValueError(f"Invalid worksheet cell: {coordinate!r}")
                    if "r" not in row.attrib and column == 0:
                        row_number = int(match[2])
                    if int(match[2]) != row_number:
                        raise ValueError(f"Inconsistent worksheet row: {coordinate!r}")
                    column = 0
                    for letter in match[1]:
                        column = 26 * column + ord(letter) - ord("A") + 1
                else:
                    column += 1
                    letters, index = "", column
                    while index:
                        index, remainder = divmod(index - 1, 26)
                        letters = chr(ord("A") + remainder) + letters
                    coordinate = f"{letters}{row_number}"
                if column > 16384 or not 1 <= row_number <= 1_048_576 or coordinate in seen:
                    raise ValueError(f"Invalid or duplicate worksheet cell: {coordinate}")
                seen.add(coordinate)
                locator = f"sheet {name!r}!{coordinate} ({state})"
                formula, value, inline = (_child(cell, tag) for tag in ("f", "v", "is"))
                cell_type = cell.get("t", "n")
                stored = value.text if value is not None else None
                if value is not None and cell_type == "str" and stored is None:
                    stored = ""
                if cell_type == "s" and stored is not None:
                    index = int(stored)
                    if not 0 <= index < len(shared):
                        raise ValueError(f"Invalid shared-string index at {locator}")
                    stored = shared[index]
                if inline is not None:
                    stored = _spreadsheet_string(inline)
                if formula is not None:
                    expression = f"={formula.text}" if formula.text else "[formula expression omitted]"
                    attributes = ", ".join(f"{key}={value}" for key, value in formula.attrib.items())
                    if attributes:
                        expression += f" ({attributes})"
                    cached = "cache missing" if stored is None else f"cached value [{cell_type}]: {stored!r}"
                    out.add(f"{expression}\n{cached}", locator)
                elif stored is not None:
                    out.add(stored or '""', locator)


def _word_styles(package: _Package, part: str) -> dict[str, tuple[str, str, str]]:
    styles_part = _relation(part, package.relationships(part), kind="styles")
    if not styles_part:
        return {}
    result = {}
    for style in _children(package.xml(styles_part), "style"):
        if _attr(style, "type") != "paragraph":
            continue
        props = _child(style, "pPr")
        outline = _child(props, "outlineLvl") if props is not None else None
        name, base = _child(style, "name"), _child(style, "basedOn")
        result[_attr(style, "styleId")] = (
            _attr(name, "val") if name is not None else "",
            _attr(base, "val") if base is not None else "",
            _attr(outline, "val") if outline is not None else "",
        )
    return result


def _heading(paragraph: ET.Element, styles: dict) -> str | None:
    props = _child(paragraph, "pPr")
    if props is None:
        return None
    outline, style = _child(props, "outlineLvl"), _child(props, "pStyle")
    if outline is not None:
        level = _attr(outline, "val")
        return f"heading {int(level) + 1}" if level in "012345678" and len(level) == 1 else None
    key = _attr(style, "val") if style is not None else ""
    seen = set()
    while key and key not in seen:
        seen.add(key)
        name, base, level = styles.get(key, ("", "", ""))
        if level:
            return f"heading {int(level) + 1}" if level in "012345678" and len(level) == 1 else None
        match = (re.fullmatch(r"heading\s*([1-9])", key, re.I)
                 or re.fullmatch(r"heading\s*([1-9])", name, re.I))
        if match:
            return f"heading {match[1]}"
        for value in (key, name):
            if value.casefold() in {"title", "subtitle"}:
                return value.casefold()
        key = base
    return None


def _docx(out: _Output, package: _Package, part: str, root: ET.Element) -> None:
    body = _child(root, "body")
    if body is None:
        raise ValueError("Missing Word document body")
    styles = _word_styles(package, part)

    def visit(container: ET.Element, scope: str) -> None:
        counts: Counter = Counter()
        for item in container:
            name = _local(item.tag)
            counts[name] += 1
            index = counts[name]
            if name == "p":
                heading = _heading(item, styles)
                label = f"{scope}paragraph {index}"
                if heading is not None:
                    label += f" ({heading})"
                out.add(_runs(item), label)
            elif name == "tbl":
                for row, tr in enumerate(_children(item, "tr"), 1):
                    for column, cell in enumerate(_children(tr, "tc"), 1):
                        visit(cell, f"{scope}table {index}, row {row}, cell {column}, ")
            elif name == "sdt":
                content = _child(item, "sdtContent")
                if content is not None:
                    visit(content, f"{scope}content control {index}, ")

    visit(body, "")


def _slide_shapes(out: _Output, tree: ET.Element, scope: str, notes: bool = False) -> None:
    shapes = {"sp", "pic", "graphicFrame", "cxnSp", "grpSp"}
    for index, shape in enumerate((node for node in tree if _local(node.tag) in shapes), 1):
        properties = next((node for node in shape if _local(node.tag).startswith("nv")), None)
        descriptor = _child(properties, "cNvPr") if properties is not None else None
        shape_id = descriptor.get("id") if descriptor is not None else None
        if notes and properties is not None:
            placeholder = next((node for node in properties.iter() if _local(node.tag) == "ph"), None)
            if placeholder is not None and placeholder.get("type") != "body":
                continue
        label = f"{scope}, shape {index}"
        if shape_id:
            label += f" (id {shape_id})"
        if _local(shape.tag) == "grpSp":
            _slide_shapes(out, shape, label, notes)
            continue
        body = _child(shape, "txBody")
        if body is not None:
            for number, paragraph in enumerate(_children(body, "p"), 1):
                out.add(_runs(paragraph), f"{label}, paragraph {number}")
        for table in (node for node in shape.iter() if _local(node.tag) == "tbl"):
            for row, tr in enumerate(_children(table, "tr"), 1):
                for column, cell in enumerate(_children(tr, "tc"), 1):
                    body = _child(cell, "txBody")
                    if body is None:
                        continue
                    for number, paragraph in enumerate(_children(body, "p"), 1):
                        out.add(_runs(paragraph), f"{label}, table row {row}, cell {column}, paragraph {number}")


def _pptx(out: _Output, package: _Package, part: str, root: ET.Element) -> None:
    slides = _child(root, "sldIdLst")
    if slides is None:
        return
    relations = package.relationships(part)
    for number, slide in enumerate(_children(slides, "sldId"), 1):
        slide_part = _required(_relation(part, relations, kind="slide", key=_rid(slide)),
                               "presentation slide part")
        slide_notes = _relation(slide_part, package.relationships(slide_part), kind="notesSlide")
        for kind, member in (("slide", slide_part), ("notes", slide_notes)):
            if member is None:
                continue
            common = _child(package.xml(member), "cSld")
            tree = _child(common, "spTree") if common is not None else None
            if tree is not None:
                _slide_shapes(out, tree, f"slide {number} {kind} [{member}]", notes=kind == "notes")


def _epub(out: _Output, package: _Package) -> None:
    container = package.xml("META-INF/container.xml")
    roots = _child(container, "rootfiles")
    if roots is None:
        raise ValueError("Missing EPUB rootfiles")
    rootfile = next(_children(roots, "rootfile"), None)
    if rootfile is None:
        raise ValueError("Missing EPUB package document")
    part = _member_name(_required(rootfile.get("full-path"), "EPUB package path"))
    root = package.xml(part)
    manifest, spine = _child(root, "manifest"), _child(root, "spine")
    if manifest is None or spine is None:
        raise ValueError("Missing EPUB manifest or spine")
    items = {}
    for item in _children(manifest, "item"):
        key = _required(item.get("id"), "EPUB manifest ID")
        if key in items:
            raise ValueError(f"Duplicate EPUB manifest ID: {key}")
        items[key] = (item.get("href"), item.get("media-type"))
    out.metadata["skipped_spine_items"] = []
    for index, item in enumerate(_children(spine, "itemref"), 1):
        key = _required(item.get("idref"), "EPUB spine reference")
        if key not in items:
            raise ValueError(f"Unknown EPUB spine reference: {key}")
        href, media_type = items[key]
        if media_type not in {"application/xhtml+xml", "text/html"}:
            out.metadata["skipped_spine_items"].append({"index": index, "id": key, "type": media_type})
            continue
        name = _resolve(part, _required(href, "EPUB content path"))
        data = package.read(name)
        if media_type == "application/xhtml+xml":
            _xml(data, doctype="epub")
        _html(out, _text(data), f"spine {index} [{name}], ")


def _package(out: _Output, data: bytes) -> None:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        package = _Package(archive)
        if out.extension == "epub":
            _epub(out, package)
            return
        reader, default, root_name = {
            "docx": (_docx, "word/document.xml", "document"),
            "pptx": (_pptx, "ppt/presentation.xml", "presentation"),
            "xlsx": (_xlsx, "xl/workbook.xml", "workbook"),
        }[out.extension]
        relationships = package.relationships("")
        part = _relation("", relationships, kind="officeDocument") if relationships else default
        part = _required(part, "Office document relationship")
        root = package.xml(part)
        if _local(root.tag) != root_name:
            raise ValueError(f"Unexpected Office document root in {part}")
        reader(out, package, part, root)


def _jpeg_size(data: bytes) -> tuple[int, int]:
    offset = 2
    while offset < len(data) and data[offset] == 0xff:
        while offset < len(data) and data[offset] == 0xff:
            offset += 1
        if offset >= len(data):
            break
        marker = data[offset]
        offset += 1
        if marker in {0xd9, 0xda}:
            break
        if marker == 0x01 or 0xd0 <= marker <= 0xd7:
            continue
        length = struct.unpack_from(">H", data, offset)[0]
        if length < 2 or offset + length > len(data):
            break
        if marker in {0xc0, 0xc1, 0xc2, 0xc3, 0xc5, 0xc6, 0xc7,
                      0xc9, 0xca, 0xcb, 0xcd, 0xce, 0xcf} and length >= 8:
            height, width = struct.unpack_from(">HH", data, offset + 3)
            return width, height
        offset += length
    raise ValueError("JPEG has no supported frame header")


def _webp_size(data: bytes) -> tuple[int, int]:
    kind, size = struct.unpack_from("<4sI", data, 12)
    if size > len(data) - 20:
        raise ValueError("Truncated WebP image chunk")
    if kind == b"VP8X" and size >= 10:
        return 1 + int.from_bytes(data[24:27], "little"), 1 + int.from_bytes(data[27:30], "little")
    if kind == b"VP8L" and size >= 5 and data[20] == 0x2f:
        bits = struct.unpack_from("<I", data, 21)[0]
        return 1 + (bits & 0x3fff), 1 + ((bits >> 14) & 0x3fff)
    if kind == b"VP8 " and size >= 10 and data[23:26] == b"\x9d\x01\x2a":
        width, height = struct.unpack_from("<HH", data, 26)
        return width & 0x3fff, height & 0x3fff
    raise ValueError("WebP has no supported image header")


def _tiff_size(data: bytes) -> tuple[int, int]:
    order = "<" if data.startswith(b"II") else ">"
    version, offset = struct.unpack_from(order + "HI", data, 2)
    if version != 42:
        raise ValueError("Only classic TIFF is supported")
    count = struct.unpack_from(order + "H", data, offset)[0]
    if count > 4096 or offset + 2 + count * 12 > len(data):
        raise ValueError("Invalid TIFF image directory")
    dimensions = {}
    for index in range(count):
        entry = offset + 2 + 12 * index
        tag, kind, values = struct.unpack_from(order + "HHI", data, entry)
        if tag in {256, 257} and values == 1 and kind in {3, 4}:
            dimensions[tag] = struct.unpack_from(order + ("H" if kind == 3 else "I"),
                                                 data, entry + 8)[0]
    return dimensions.get(256, 0), dimensions.get(257, 0)


def _image(out: _Output, data: bytes) -> None:
    extension = out.extension
    properties: dict = {"extraction": "image metadata only", "ocr": False}
    if extension == "svg":
        root = _xml(data)
        if _local(root.tag) != "svg":
            raise ValueError("Missing SVG root element")
        for key in ("width", "height", "viewBox"):
            if key in root.attrib:
                properties[key] = root.attrib[key]
    else:
        if extension == "png" and data.startswith(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"):
            width, height = struct.unpack_from(">II", data, 16)
        elif extension in {"jpg", "jpeg"} and data.startswith(b"\xff\xd8"):
            width, height = _jpeg_size(data)
        elif extension == "gif" and data.startswith((b"GIF87a", b"GIF89a")):
            width, height = struct.unpack_from("<HH", data, 6)
        elif extension == "webp" and data.startswith(b"RIFF") and data[8:12] == b"WEBP":
            width, height = _webp_size(data)
        elif extension == "bmp" and data.startswith(b"BM"):
            size = struct.unpack_from("<I", data, 14)[0]
            if size == 12:
                width, height = struct.unpack_from("<HH", data, 18)
            elif size >= 40:
                width, height = struct.unpack_from("<ii", data, 18)
                height = abs(height)
            else:
                raise ValueError("Unsupported BMP header")
        elif extension in {"tif", "tiff"} and data.startswith((b"II", b"MM")):
            width, height = _tiff_size(data)
        else:
            raise ValueError(f"Invalid or unsupported {extension.upper()} image signature")
        if width <= 0 or height <= 0:
            raise ValueError("Invalid or missing image dimensions")
        properties.update(width=width, height=height)
    out.metadata.update(properties)
    description = ", ".join(f"{key}={value}" for key, value in properties.items()
                            if key not in {"extraction", "ocr"})
    out.add(f"{extension.upper()} image metadata" + (f": {description}" if description else ""),
            "original image header")


def extract(path: Path) -> dict:
    """Read one local original and return format, Markdown, and located blocks."""
    extension = path.suffix.lstrip(".").lower()
    if extension not in (TEXT | IMAGES | PACKAGES | {"html", "htm", "xml", "jats", "nxml",
                                                   "json", "jsonl", "csv", "tsv"}):
        raise ValueError(f"Unsupported local format: {extension or '(no extension)'}")
    try:
        if not path.is_file():
            raise ValueError("Expected a local regular file")
        with path.open("rb") as stream:
            data = stream.read(MAX_FILE + 1)
        if len(data) > MAX_FILE:
            raise ValueError("Source exceeds the file-size limit")
        out = _Output(extension)
        if extension in PACKAGES:
            _package(out, data)
        elif extension in IMAGES:
            _image(out, data)
        elif extension in {"xml", "jats", "nxml"}:
            _xml_blocks(out, _xml(data, doctype="jats"))
        elif extension in {"html", "htm"}:
            _html(out, _text(data))
        elif extension in {"csv", "tsv"}:
            _csv(out, _text(data))
        elif extension in {"json", "jsonl", "ipynb"}:
            _json(out, _text(data))
        else:
            _lines(out, _text(data))
        return out.result()
    except (OSError, ET.ParseError, csv.Error, zipfile.BadZipFile, zipfile.LargeZipFile,
            RecursionError, RuntimeError, struct.error, OverflowError, NotImplementedError,
            LookupError, zlib.error) as exc:
        raise ValueError(f"Cannot extract {extension.upper()}: {exc}") from exc
