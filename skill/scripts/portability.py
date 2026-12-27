"""Offline export, migration verification, and Zotero bibliographic linking."""

import hashlib
import json
import os
import re
import shutil
from html import unescape
from pathlib import Path, PurePosixPath
from urllib.parse import unquote

_SLUG = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*")
_ENTRY = re.compile(r"e-[0-9a-f]{24}")
_HASH = re.compile(r"[0-9a-f]{64}")
_CACHE_ID = re.compile(r"[0-9a-f]{64}-[0-9a-f]{16}")
_COMMIT = re.compile(r"[a-fA-F0-9]{7,64}")
_FORMAT = re.compile(r"[a-z0-9]{1,16}")
_EVIDENCE_ID = re.compile(r"ev-[0-9a-f]{24}")
_EVIDENCE_REFERENCE = re.compile(r"(?<![\w-])(?:e|ev)-[0-9a-f]{24}(?![\w-])")
_EVIDENCE_SOURCE = ("work", "role", "version", "revision", "format", "sha256", "cache_id")
_EVIDENCE_PAYLOAD = (
    "entry", "source", "question", "finding", "kind", "scope", "anchors", "original",
    "pending", "next", "checks", "note", "collection", "supersedes",
)
_EVIDENCE_FIELDS = frozenset((*_EVIDENCE_PAYLOAD, "id", "created_at", "known_entries"))
_ABSOLUTE = re.compile(r"(?<![^\s<\x22\x27\x60\x28\x5b=])/(?!\s)[/\w.~]")
_CREDENTIAL = re.compile(
    r"(?i)(?:-----BEGIN [\w ]*PRIVATE KEY-----|\b(?:gh[pousr]_|github_pat_|glpat-|"
    r"xox[baprs]-|sk-(?:proj-)?)[a-z0-9_-]{8,}|\b(?:access[_ -]?key|client[_ -]?secret|"
    r"token|authorization|credentials?|passwd)\s*[\x22']?\s*[:=]\s*\S)"
)
_KEY = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,159}")
_DOI = re.compile(r"10\.[0-9]{4,9}/[^\s?#\\]+", re.I)
_PRIVATE = re.compile(
    r"(?i)(?:file:/{1,3}|(?<![\w])[a-z]:[\\/]|~[\\/]|\\\\[^\\ ]+\\|(?:/|\\/)"
    r"(?:home|users|private|tmp|var|mnt|volumes|documents and settings)(?:/|\\/)"
    r"|https?://[^\s/]+:[^\s/]+@"
    r"|(?:[?&]|&amp;)(?:x-amz-[\w-]+|x-goog-[\w-]+|signature|sig|access_token|"
    r"token|api_?key|key|credential|policy|expires|auth|authorization|code|"
    r"awsaccesskeyid|security-token|se|sp|sr|sv)=[^\s&]+"
    r"|(?:api[_ -]?key|access[_ -]?token|password|secret)\s*[:=]\s*[^\s]+"
    r"|\bbearer\s+[A-Za-z0-9._~-]{12,})"
)
_DOS = re.compile(r"(?i)(?:con|prn|aux|nul|com[1-9¹²³]|lpt[1-9¹²³])(?:\.|$)")
_IMAGE_MD = re.compile(r"!\[[^\]\n]*\]\(\s*(?:<([^>\n]+)>|([^\s)\n]+))")
_IMAGE_REF = re.compile(r"!\[([^\]\n]+)\](?:\[([^\]\n]*)\])?(?![\[(])")
_REFERENCE = re.compile(r"(?m)^ {0,3}\[([^\]\n]+)\]:[ \t]*(?:<([^>\n]+)>|([^\s]+))")
_IMAGE_HTML = re.compile(r"<(?:img|source)\b[^>]*>", re.I | re.S)
_IMAGE_ATTR = re.compile(r"\s(src|srcset)\s*=\s*(?:\"([^\"]*)\"|'([^']*)'|([^\s>]+))", re.I)
_IMAGE_SUFFIXES = frozenset({".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tif", ".tiff", ".avif"})
_ORIGINAL_SUFFIXES = frozenset(
    {".pdf", ".md", ".markdown", ".txt", ".xml", ".jats", ".nxml", ".csv", ".tsv",
     ".xlsx", ".pptx", ".docx", ".json", ".jsonl", ".rst", ".tex", ".xls",
     ".ods", ".odp", ".odt", ".bib", ".epub"} | _IMAGE_SUFFIXES
)
_BIB_FIELDS = (
    "title", "type", "itemType", "publicationTitle", "container-title", "shortTitle",
    "journalAbbreviation", "bookTitle", "publisher", "publisher-place", "place",
    "date", "volume", "issue", "page", "pages", "edition", "ISBN", "ISSN", "language",
)
_CREATOR_FIELDS = ("family", "given", "literal", "firstName", "lastName", "name", "creatorType")
_MODES = {"reference", "reading", "archive"}


def _json(path):
    try:
        with path.open(encoding="utf-8-sig") as stream:
            return json.load(stream)
    except (OSError, ValueError) as exc:
        raise ValueError("Cannot read migration or bibliographic JSON") from exc


def _write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, ensure_ascii=False, sort_keys=True, indent=2)
        stream.write("\n")


def _digest(path):
    result = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            result.update(chunk)
    return result.hexdigest()


def _is_private(value):
    expanded = unquote(value).replace("\\/", "/")
    return bool(_PRIVATE.search(value) or _PRIVATE.search(expanded))


def _public(value):
    if isinstance(value, str) and not _is_private(value):
        return value
    return None


def _doi(value):
    if not isinstance(value, str):
        return None
    value = re.sub(r"^(?:doi:\s*|https?://(?:dx\.)?doi\.org/)", "", value.strip(), flags=re.I)
    if _DOI.fullmatch(value) and not _is_private(value):
        return value.lower()
    return None


def _relative(value):
    if not isinstance(value, str) or _is_private(value):
        raise ValueError("Invalid relative path in migration data")
    parts = value.split("/")
    if any(
        part in {"", ".", ".."} or part.endswith((" ", "."))
        or _DOS.match(part) or re.search(r'[<>:"\\|?*#%\x00-\x1f]', part)
        for part in parts
    ):
        raise ValueError("Invalid relative path in migration data")
    return value


def _image_target(value, parent):
    value = unquote(unescape(value), errors="strict")
    rel = _relative((parent / _relative(value)).as_posix())
    if PurePosixPath(rel).suffix.lower() not in _IMAGE_SUFFIXES:
        raise ValueError("Image link does not refer to a supported raster image")
    return rel


def _image_links(path, rel):
    try:
        content = path.read_text(encoding="utf-8-sig")
    except UnicodeError as exc:
        raise ValueError("Invalid UTF-8 Markdown") from exc
    if _is_private(content):
        raise ValueError("Markdown contains local paths or sensitive URLs")
    parent = PurePosixPath(rel).parent
    links = [first or second for first, second in _IMAGE_MD.findall(content)]
    references = {" ".join(key.lower().split()): first or second
                  for key, first, second in _REFERENCE.findall(content)}
    without_inline = _IMAGE_MD.sub("", content)
    for alt, key in _IMAGE_REF.findall(without_inline):
        label = " ".join((key or alt).lower().split())
        if label in references:
            links.append(references[label])
    for tag in _IMAGE_HTML.findall(content):
        for name, quoted, single, plain in _IMAGE_ATTR.findall(tag):
            value = quoted or single or plain
            if name.lower() == "srcset":
                links.extend(item.split()[0] for item in value.split(",") if item.strip())
            else:
                links.append(value)
    return {_image_target(link, parent) for link in links}


def _block_links(path, rel):
    blocks = _json(path)
    if not isinstance(blocks, list):
        raise ValueError("Expected a MinerU content list")
    parent = PurePosixPath(rel).parent
    links = set()
    pending = [blocks]
    while pending:
        value = pending.pop()
        if isinstance(value, list):
            pending.extend(value)
        elif isinstance(value, dict):
            for key, child in value.items():
                if key in {"img_path", "image_path"} and isinstance(child, str) and child:
                    links.add(_image_target(child, parent))
                if _is_private(key):
                    raise ValueError("Content list contains local paths or sensitive URLs")
                pending.append(child)
        elif isinstance(value, str) and _is_private(value):
            raise ValueError("Content list contains local paths or sensitive URLs")
    return links


def _copy(lib, entry, source_rel, root, destination_rel):
    from library import checked

    _relative(source_rel)
    _relative(destination_rel)
    expected = entry["files"].get(source_rel)
    if not isinstance(expected, str) or not _HASH.fullmatch(expected):
        raise ValueError("File has no valid catalog hash")
    source = checked(lib, entry, source_rel)
    destination = root / destination_rel
    destination.parent.mkdir(parents=True, exist_ok=True)
    with source.open("rb") as incoming, destination.open("xb") as outgoing:
        shutil.copyfileobj(incoming, outgoing)
    if _digest(destination) != expected:
        raise ValueError("Copied file does not match its catalog hash")
    return expected


def _reading(lib, entry, root):
    payload = {}
    links = set()
    for key, suffixes, inspect in (
        ("markdown", {".md", ".markdown"}, _image_links), ("blocks", {".json"}, _block_links),
    ):
        rel = entry.get(key)
        if rel:
            if PurePosixPath(_relative(rel)).suffix.lower() not in suffixes:
                raise ValueError("Reading file has an unsupported extension")
            payload[rel] = _copy(lib, entry, rel, root, rel)
            links.update(inspect(root / rel, rel))
    used = {rel.casefold() for rel in payload} | {"source.json"}
    for rel in sorted(links):
        if rel.casefold() in used:
            raise ValueError("Image path overlaps another migration file")
        used.add(rel.casefold())
        payload[rel] = _copy(lib, entry, rel, root, rel)
    if not payload:
        raise ValueError("Entry has no reading files")
    return payload


def _attachment_keys(value):
    if not isinstance(value, list):
        return []
    return sorted({key for key in value if isinstance(key, str) and _KEY.fullmatch(key)
                   and not _is_private(key)})


def _bibliography(data):
    output = {}
    for field in _BIB_FIELDS:
        value = data.get(field)
        if _public(value) is not None or type(value) is int:
            output[field] = value
    doi = _doi(data.get("DOI") or data.get("doi"))
    if doi:
        output["DOI"] = doi
    for field in ("author", "editor", "creators"):
        creators = data.get(field)
        if isinstance(creators, list):
            clean = [
                {key: value[key] for key in _CREATOR_FIELDS if _public(value.get(key)) is not None}
                for value in creators if isinstance(value, dict)
            ]
            if any(clean):
                output[field] = [value for value in clean if value]
    issued = data.get("issued")
    if isinstance(issued, dict):
        parts = issued.get("date-parts")
        if isinstance(parts, list) and all(
            isinstance(part, list) and part and all(type(value) is int for value in part)
            for part in parts
        ):
            output["issued"] = {"date-parts": parts}
    return output


def _public_work(work):
    result = {
        "title": _public(work["title"]) or "Untitled",
        "aliases": [alias for alias in work["aliases"] if _public(alias) is not None],
        "entries": [],
    }
    doi = _doi(work.get("doi") or work.get("DOI"))
    if doi:
        result["doi"] = doi
    zotero = work.get("zotero")
    if isinstance(zotero, dict):
        result["zotero"] = {
            key: {
                "bibliography": _bibliography(value.get("bibliography") or {}),
                "attachments": _attachment_keys(value.get("attachments")),
            }
            for key, value in zotero.items()
            if (_attachment_keys([key]) or (key.startswith("doi:") and _doi(key)))
            and isinstance(value, dict)
            and isinstance(value.get("bibliography"), dict)
        }
    return result


def _safe_code(entry):
    code = entry.get("code")
    if not isinstance(code, dict):
        return None
    commit = code.get("commit")
    if not isinstance(commit, str) or not _COMMIT.fullmatch(commit):
        return None
    if code.get("sha256") != entry["sha256"] or type(code.get("commit_verified")) is not bool:
        return None
    try:
        path = _relative(code.get("path"))
    except ValueError:
        return None
    if _CREDENTIAL.search(unquote(unescape(path))):
        return None
    return {"commit": commit, "path": path, "sha256": code["sha256"],
            "commit_verified": code["commit_verified"]}


def _original_format(entry):
    rel = entry.get("original")
    if not isinstance(rel, str):
        return None
    suffix = PurePosixPath(rel).suffix.lower().removeprefix(".")
    fmt = entry.get("original_format", entry.get("format")) if suffix == "bin" else suffix
    return fmt if isinstance(fmt, str) and _FORMAT.fullmatch(fmt) else "bin"


def _public_entry(entry_id, work_id, entry, *, portable, evidence_source):
    revision = entry["revision"]
    sha = entry["sha256"]
    if type(revision) is not int or revision < 1 or not isinstance(sha, str) or not _HASH.fullmatch(sha):
        raise ValueError("Invalid revision or source hash in catalog")
    result = {
        "work": work_id, "revision": revision, "mode": "reference",
        "dir": f"works/{work_id}/portable/{entry_id}/r{revision}",
        "files": {}, "markdown": None, "blocks": None, "cache_id": None, "sha256": sha,
    }
    for key in ("role", "version"):
        result[key] = _public(entry[key]) or "unknown"
    fmt = entry["format"]
    result["format"] = fmt if isinstance(fmt, str) and _FORMAT.fullmatch(fmt) else "unknown"
    if portable:
        original_format = _original_format(entry)
        if original_format is not None:
            result["original_format"] = original_format
        code = _safe_code(entry)
        if code is not None:
            result["code"] = code
    if evidence_source and entry.get("cache_id") is not None:
        cache_id = entry["cache_id"]
        if (not isinstance(cache_id, str) or not _CACHE_ID.fullmatch(cache_id)
                or not cache_id.startswith(f"{sha}-")):
            raise ValueError("Evidence source has an invalid cache identifier")
        result["cache_id"] = cache_id
    mapping = entry.get("page_map")
    if isinstance(mapping, dict) and all(type(mapping.get(key)) is int for key in ("pdf_start", "print_start")):
        result["page_map"] = {key: mapping[key] for key in ("pdf_start", "print_start")}
    return result


def _record_missing(missing, entry_id, part, status):
    missing.append({"entry": entry_id, "material": part, "status": status})


def _transfer_entry(lib, entry_id, entry, target, root, args, missing):
    if args.portable:
        try:
            if not (entry.get("markdown") or entry.get("blocks")):
                _record_missing(missing, entry_id, "reading", "unavailable")
            else:
                target["files"] = _reading(lib, entry, root)
                target.update(mode="reading", markdown=entry.get("markdown"), blocks=entry.get("blocks"))
        except (ValueError, OSError, KeyError):
            if root.exists():
                shutil.rmtree(root)
            _record_missing(missing, entry_id, "reading", "unavailable-or-unsafe")
    else:
        _record_missing(missing, entry_id, "reading", "not-selected")

    original = entry.get("original")
    if args.originals and original:
        path = None
        try:
            original = _relative(original)
            suffix = PurePosixPath(original).suffix.lower()
            if suffix not in _ORIGINAL_SUFFIXES or entry.get("code") is not None:
                suffix = ".bin"
            name = f"original{suffix}"
            if entry["files"].get(original) != target["sha256"]:
                raise ValueError("Original hash differs from source hash")
            if name.casefold() in {file.casefold() for file in target["files"]}:
                raise ValueError("Original path overlaps reading material")
            path = root / name
            target["files"][name] = _copy(lib, entry, original, root, name)
        except (ValueError, OSError, KeyError):
            if path is not None and path.is_file():
                path.unlink()
            _record_missing(missing, entry_id, "original", "unavailable-or-unsafe")
        else:
            target.update(mode="archive", original=name, original_format=_original_format(entry))
    else:
        status = "unavailable" if args.originals else "not-selected"
        _record_missing(missing, entry_id, "original", status)
    _write(root / "source.json", target)


def _identity_hash(value):
    data = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def _select_evidence(db, selected):
    included, excluded = [], []
    for record in db["evidence"]:
        if not isinstance(record, dict) or not isinstance(record.get("source"), dict):
            raise ValueError("Catalog contains an invalid evidence record")
        current = db["entries"].get(record.get("entry"), {})
        records = included if (
            record["source"].get("work") in selected or current.get("work") in selected
        ) else excluded
        records.append(record)
    record_ids = {record.get("id") for record in included}
    if any(record.get("id") in record_ids or record.get("supersedes") in record_ids
           for record in excluded):
        raise ValueError("Evidence history crosses the selected work scope")
    return included


def _evidence_text(record, entries, records, fail):
    pending = [record]
    while pending:
        value = pending.pop()
        if isinstance(value, dict):
            pending.extend(value.keys())
            pending.extend(value.values())
        elif isinstance(value, list):
            pending.extend(value)
        elif isinstance(value, str):
            decoded = unquote(unescape(value))
            if _is_private(decoded) or _ABSOLUTE.search(decoded) or _CREDENTIAL.search(decoded):
                fail("contains a sensitive path, credential, or link")
            for ref in _EVIDENCE_REFERENCE.findall(value):
                if ref not in entries and ref not in records:
                    fail("references an entry or record outside the selected works")


def _validate_evidence(records, catalog):
    entries = catalog["entries"]
    ids = {record.get("id"): record for record in records}
    if len(ids) != len(records):
        raise ValueError("Duplicate evidence ID in migration")
    prior_questions = {}
    superseded = set()
    for record in records:
        record_id = record.get("id")
        if not isinstance(record_id, str) or not _EVIDENCE_ID.fullmatch(record_id):
            raise ValueError("Invalid evidence ID in migration")

        def fail(reason):
            raise ValueError(f"Cannot migrate evidence {record_id}: {reason}")

        if set(record) != _EVIDENCE_FIELDS:
            fail("record schema is unsupported")
        _evidence_text(record, entries, ids, fail)
        if record["note"] is not None:
            fail("linked notes have no recorded material hash")
        entry = entries.get(record["entry"])
        if entry is None or {key: entry[key] for key in _EVIDENCE_SOURCE} != record["source"]:
            fail("entry identity does not match the original record")
        if not (entry["markdown"] or entry["blocks"]):
            fail("checked reading material is unavailable")
        if not isinstance(record["known_entries"], list) or any(
            eid not in entries for eid in record["known_entries"]
        ):
            fail("known entries extend beyond the selected works")
        snapshot = record["collection"]
        if snapshot is not None:
            if not isinstance(snapshot, dict) or set(snapshot) != {"name", "members", "sha256"}:
                fail("collection snapshot is invalid")
            members = snapshot["members"]
            if (
                not isinstance(members, list) or entry["work"] not in members
                or any(member not in catalog["works"] for member in members)
            ):
                fail("collection snapshot extends beyond the selected works")
            if _identity_hash({"name": snapshot["name"], "members": members}) != snapshot["sha256"]:
                fail("collection snapshot hash mismatch")
        anchors = record["anchors"]
        if not isinstance(anchors, dict) or set(anchors) - {"lines", "blocks"}:
            fail("unsupported evidence locator")
        for anchor in anchors.values():
            if not isinstance(anchor, dict) or not anchor.get("file") or not anchor.get("sha256"):
                fail("invalid evidence locator")
            if entry["files"].get(_relative(anchor["file"])) != anchor["sha256"]:
                fail("locator file or its original hash is unavailable in the export")
        original = record["original"]
        if not isinstance(original, dict) or (
            original.get("verified") is not None and original["verified"] is not True
        ):
            fail("invalid original verification")
        if original.get("verified") is True:
            original_file = original.get("file")
            if not original_file or entry.get("original") != original_file:
                fail("verified original is absent at its recorded path; check --originals")
            if original.get("sha256") != entry["sha256"] or entry["files"].get(original_file) != original["sha256"]:
                fail("verified original hash mismatch")
        elif "file" in original or "sha256" in original:
            fail("unverified original has an unsupported file reference")
        question = " ".join(record["question"].split()).casefold()
        identity = {field: record[field] for field in _EVIDENCE_PAYLOAD}
        identity["question"] = question
        if f"ev-{_identity_hash(identity)[:24]}" != record_id:
            fail("record identity hash mismatch")
        supersedes = record["supersedes"]
        if supersedes is not None:
            if prior_questions.get(supersedes) != question or supersedes in superseded:
                fail("superseded evidence is missing or inconsistent")
            superseded.add(supersedes)
        prior_questions[record_id] = question


def export(args):
    from library import load_db

    if args.with_evidence and not args.portable:
        raise ValueError("--with-evidence requires --portable")
    lib = args.project / "literature"
    db = load_db(lib)
    selected = sorted(set(args.work) if args.work else db["works"])
    if any(not _SLUG.fullmatch(work) or work not in db["works"] for work in selected):
        raise ValueError("Unknown or invalid work ID for export")
    dest = args.destination.absolute()
    try:
        if dest.exists() or dest.is_symlink():
            raise ValueError("Export destination already exists")
        if not dest.parent.is_dir():
            raise ValueError("Export destination parent must exist")
        if dest.resolve().is_relative_to(lib.resolve()):
            raise ValueError("Export destination must be outside the source literature directory")
        selected_ids = set(selected)
        records = _select_evidence(db, selected_ids) if args.with_evidence else []
        cited = {record["entry"] for record in records}
        result = {"schema": 1, "works": {}, "entries": {}, "collections": {}, "evidence": records}
        missing = []
        dest = dest.parent.resolve() / dest.name
        dest.mkdir()
        created = dest.stat()
        staged = dest / "literature"
        try:
            for work_id in selected:
                current = db["works"][work_id]
                work = result["works"][work_id] = _public_work(current)
                for entry_id in current["entries"]:
                    if not _ENTRY.fullmatch(entry_id) or entry_id in result["entries"]:
                        raise ValueError("Invalid or duplicate entry ID in catalog")
                    entry = db["entries"].get(entry_id)
                    if entry is None or entry.get("work") != work_id:
                        raise ValueError("Work and entry disagree in catalog")
                    target = result["entries"][entry_id] = _public_entry(
                        entry_id, work_id, entry, portable=args.portable, evidence_source=entry_id in cited,
                    )
                    work["entries"].append(entry_id)
                    _transfer_entry(lib, entry_id, entry, target, staged / target["dir"], args, missing)
            for name, members in db["collections"].items():
                retained = [work for work in members if work in selected_ids]
                if retained and _public(name) is not None:
                    result["collections"][name] = retained
            _validate_evidence(records, result)
            catalog = staged / "library.json"
            _write(catalog, result)
            _write(staged / "migration.json", {
                "schema": 1, "catalog_sha256": _digest(catalog), "missing": missing,
            })
            _verify(staged, result)
        except Exception:
            if dest.resolve() == dest and os.path.samestat(created, dest.stat()):
                shutil.rmtree(dest)
            raise
    except (OSError, KeyError, TypeError) as exc:
        raise ValueError("Cannot create migration export") from exc
    return {"works": len(selected), "entries": len(result["entries"]),
            "evidence": len(records), "missing": missing}


def _verify(lib, db):
    from library import checked, safe

    manifest = _json(safe(lib, "migration.json"))
    if not isinstance(manifest, dict) or manifest.get("schema") != 1 or not isinstance(manifest.get("missing"), list):
        raise ValueError("Invalid migration manifest")
    if _digest(safe(lib, "library.json")) != manifest.get("catalog_sha256"):
        raise ValueError("Migration catalog hash mismatch")
    expected = {"library.json", "migration.json"}
    file_count = 0
    for entry_id, entry in db["entries"].items():
        directory = _relative(entry["dir"])
        if not _ENTRY.fullmatch(entry_id) or entry["mode"] not in _MODES or entry.get("in_place") is not None:
            raise ValueError("Invalid portable entry")
        source_rel = f"{directory}/source.json"
        if source_rel in expected or _json(safe(lib, source_rel)) != entry:
            raise ValueError("Portable source metadata differs from catalog")
        expected.add(source_rel)
        files = entry["files"]
        paths = {}
        for rel in files:
            portable_rel = f"{directory}/{_relative(rel)}"
            if portable_rel in expected:
                raise ValueError("Portable payload overlaps another file")
            expected.add(portable_rel)
            paths[rel] = checked(lib, entry, rel)
        payload = set()
        for key, inspect in (("markdown", _image_links), ("blocks", _block_links)):
            rel = entry.get(key)
            if rel is not None:
                if rel not in paths:
                    raise ValueError("Reading file is absent from portable payload")
                payload.add(rel)
                payload.update(inspect(paths[rel], rel))
        original = entry.get("original")
        if original is not None:
            if original in payload or files.get(original) != entry["sha256"]:
                raise ValueError("Portable original hash does not match source")
            payload.add(original)
        mode = "archive" if original else "reading" if payload else "reference"
        if payload != set(files) or entry["mode"] != mode:
            raise ValueError("Portable payload is incomplete, contains unexpected files, or has an incorrect mode")
        file_count += len(files)
    found = set()
    for root, folders, files in os.walk(lib, followlinks=False):
        for name in folders + files:
            path = Path(root) / name
            if path.is_symlink() or getattr(path.lstat(), "st_file_attributes", 0) & 0x400:
                raise ValueError("Migration directory contains a symbolic link or junction")
            if name in files:
                found.add(path.relative_to(lib).as_posix())
    if found != expected:
        raise ValueError("Files on disk do not match the migration catalog")
    _validate_evidence(db["evidence"], db)
    return {"verified": True, "entries": len(db["entries"]), "files": file_count,
            "evidence": len(db["evidence"]), "missing": manifest["missing"]}


def verify(args):
    from library import load_db

    lib = args.project / "literature"
    try:
        if lib.is_symlink() or getattr(lib.lstat(), "st_file_attributes", 0) & 0x400:
            raise ValueError("Migration literature directory must be local to the project")
        return _verify(lib, load_db(lib))
    except (OSError, KeyError, TypeError) as exc:
        raise ValueError("Invalid or incomplete migration project") from exc


def _record_key(record):
    for candidate in (record.get("key"), record.get("id"), record.get("itemKey")):
        if isinstance(candidate, (str, int)) and type(candidate) is not bool:
            key = str(candidate)
            if _attachment_keys([key]):
                return key
    return None


def _zotero_records(path):
    if path.suffix.lower() != ".json" or path.is_symlink():
        raise ValueError("Provide a local Zotero export JSON file")
    data = _json(path)
    if isinstance(data, dict):
        data = data.get("items")
    if not isinstance(data, list) or any(not isinstance(record, dict) for record in data):
        raise ValueError("Expected a CSL JSON array or Zotero JSON items export")
    items = []
    attachment_keys = {}
    for record in data:
        inner = record.get("data", record)
        if not isinstance(inner, dict):
            raise ValueError("Invalid Zotero item")
        key = _record_key(inner) or _record_key(record)
        if inner.get("itemType") == "attachment":
            parent = inner.get("parentItem")
            if isinstance(parent, str) and key:
                attachment_keys.setdefault(parent, []).append(key)
            continue
        if inner.get("itemType") in {"note", "annotation"}:
            continue
        nested = inner.get("attachments", [])
        if not isinstance(nested, list):
            raise ValueError("Invalid Zotero attachment list")
        keys = []
        for value in nested:
            if isinstance(value, dict):
                inner_attachment = value.get("data")
                key_value = _record_key(value)
                if not key_value and isinstance(inner_attachment, dict):
                    key_value = _record_key(inner_attachment)
                keys.append(key_value)
            else:
                keys.append(value)
        items.append((key, _bibliography(inner), keys))
    return [(key, bibliography, _attachment_keys(attachments + attachment_keys.get(key, [])))
            for key, bibliography, attachments in items]


def _work_dois(work):
    values = [work.get("DOI"), work.get("doi"), *work.get("aliases", [])]
    zotero = work.get("zotero")
    if isinstance(zotero, dict):
        for link in zotero.values():
            if isinstance(link, dict) and isinstance(link.get("bibliography"), dict):
                values.append(link["bibliography"].get("DOI"))
    return {doi for value in values if (doi := _doi(value))}


def zotero(args):
    from library import mutate

    records = _zotero_records(args.input)
    selected_doi = _doi(args.doi)
    if args.doi and not selected_doi:
        raise ValueError("Invalid DOI selector")
    if args.key and not _attachment_keys([args.key]):
        raise ValueError("Invalid Zotero key selector")
    matches = [
        (key, bibliography, attachments) for key, bibliography, attachments in records
        if (key == args.key if args.key else bibliography.get("DOI") == selected_doi)
    ]
    if len(matches) != 1:
        raise ValueError("Zotero selector must match exactly one bibliographic record")
    key, bibliography, attachments = matches[0]
    doi = bibliography.get("DOI")
    if key and sum(other_key == key for other_key, _, _ in records) != 1:
        raise ValueError("The selected Zotero key occurs in multiple records")
    link_key = key or f"doi:{doi}"

    def save(_lib, db):
        works = db["works"]
        doi_matches = [work_id for work_id, work in works.items() if doi and doi in _work_dois(work)]
        if args.work:
            if args.work not in works:
                raise ValueError("Unknown work ID for Zotero link")
            work_id = args.work
            known = _work_dois(works[work_id])
            if doi and known and doi not in known:
                raise ValueError("Zotero DOI conflicts with the selected work")
        elif args.key:
            raise ValueError("A Zotero key selector requires --work")
        elif len(doi_matches) == 1:
            work_id = doi_matches[0]
        else:
            raise ValueError("DOI must match exactly one catalog work, or specify --work")
        if set(doi_matches) - {work_id}:
            raise ValueError("Zotero DOI also matches another catalog work")
        if any(isinstance(work.get("zotero"), dict) and link_key in work["zotero"]
               for other, work in works.items() if other != work_id):
            raise ValueError("Zotero key is already linked to another work")
        links = works[work_id].setdefault("zotero", {})
        if not isinstance(links, dict):
            raise ValueError("Existing Zotero metadata has an incompatible structure")
        link = links.setdefault(link_key, {"bibliography": {}, "attachments": []})
        if (
            not isinstance(link, dict) or not isinstance(link.get("bibliography"), dict)
            or not isinstance(link.get("attachments"), list)
        ):
            raise ValueError("Existing Zotero link has an incompatible structure")
        previous_doi = _doi(link["bibliography"].get("DOI"))
        if doi and previous_doi and doi != previous_doi:
            raise ValueError("Zotero key has an existing, different DOI")
        for field, value in bibliography.items():
            link["bibliography"].setdefault(field, value)
        for attachment in attachments:
            if attachment not in link["attachments"]:
                link["attachments"].append(attachment)
        return {"work": work_id, "key": key, "doi": doi, "attachments": attachments}

    return mutate(args.project, save)


def add_commands(subparsers):
    p = subparsers.add_parser("export", help="Create an offline project migration directory")
    p.add_argument("destination", type=Path)
    p.add_argument("--work", action="append", default=[], help="Exact work ID; repeat to select multiple")
    p.add_argument("--portable", action="store_true", help="Include verified reading material and images")
    p.add_argument("--originals", action="store_true", help="Include verified archive originals")
    p.add_argument("--with-evidence", action="store_true",
                   help="Include matching evidence with all its checked references; requires --portable")
    p.set_defaults(handler=export)

    p = subparsers.add_parser("verify", help="Verify an exported migration project offline")
    p.set_defaults(handler=verify)

    p = subparsers.add_parser("zotero", help="Link one bibliographic item from an offline Zotero export")
    p.add_argument("input", type=Path)
    p.add_argument("--work", help="Exact catalog work ID")
    selectors = p.add_mutually_exclusive_group(required=True)
    selectors.add_argument("--key", help="Exact Zotero item key or CSL id")
    selectors.add_argument("--doi", help="Exact DOI (case-insensitive)")
    p.set_defaults(handler=zotero)
