"""Project-local reading records, evidence and collection history."""

import hashlib
import json
import re
from datetime import datetime, timezone

from library import checked, load_db, mutate, safe


_KINDS = ("reading", "author-claim", "derivation", "counterexample",
          "implementation", "experiment")
_ENTRY_ID = re.compile(r"e-[0-9a-f]{24}")


def _text(value, label):
    value = value.strip()
    if not value:
        raise ValueError(f"{label} must not be blank")
    return value


def _key(value):
    return " ".join(value.split()).casefold()


def _hash(value):
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True,
                         separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _work_id(db, selector):
    selector = _text(selector, "work")
    if selector in db["works"]:
        return selector
    query = _key(selector)
    matches = sorted(
        work_id for work_id, work in db["works"].items()
        if any(_key(name) == query
               for name in (work_id, work["title"], *work["aliases"]))
    )
    if len(matches) == 1:
        return matches[0]
    if matches:
        raise ValueError(f"Ambiguous work {selector!r}: {', '.join(matches)}")
    raise ValueError(f"Unknown work: {selector!r}")


def _entry(db, entry_id):
    if not _ENTRY_ID.fullmatch(entry_id) or entry_id not in db["entries"]:
        raise ValueError(f"Unknown entry: {entry_id!r}")
    return db["entries"][entry_id]


def _alias(args):
    alias = _text(args.alias, "alias")

    def update(lib, db):
        work_id = _work_id(db, args.work)
        aliases = db["works"][work_id]["aliases"]
        matches = [name for name in aliases if _key(name) == _key(alias)]
        if args.remove:
            aliases[:] = [name for name in aliases if name not in matches]
            changed = bool(matches)
        else:
            changed = not matches
            if changed:
                aliases.append(alias)
        return {"work": work_id, "aliases": aliases, "changed": changed}

    return mutate(args.project, update)


def _members(db, name):
    if name not in db["collections"]:
        raise ValueError(f"Unknown collection: {name!r}")
    return db["collections"][name]


def _collection(args):
    action = args.collection_action
    if action in ("list", "show"):
        db = load_db(args.project / "literature")
        if action == "list":
            return {"collections": db["collections"]}
        name = _text(args.name, "collection name")
        return {"name": name, "members": _members(db, name)}
    name = _text(args.name, "collection name")

    def update(lib, db):
        if action == "remove":
            members = _members(db, name)
            del db["collections"][name]
            return {"name": name, "removed_members": members}
        members = list(dict.fromkeys(_work_id(db, work) for work in args.works))
        db["collections"][name] = members
        return {"name": name, "members": members}

    return mutate(args.project, update)


def _checked_file(lib, entry, rel):
    if not rel or rel not in entry["files"]:
        raise ValueError(f"Material file is unavailable or unregistered: {rel!r}")
    try:
        return checked(lib, entry, rel)
    except OSError as exc:
        raise ValueError(f"Could not verify registered file: {rel!r}") from exc


def _lines_window(value):
    if not re.fullmatch(r"[0-9]+(?::[0-9]+)?", value):
        raise ValueError(f"Expected a 1-based line or START:END: {value!r}")
    start, _, end = value.partition(":")
    first, last = int(start), int(end or start)
    if first < 1 or last < first:
        raise ValueError(f"Invalid inclusive line range: {value!r}")
    return [first, last]


def _anchors(args, lib, entry):
    anchors = {}
    if args.line_file and not args.line:
        raise ValueError("--line-file requires --line")
    if args.line:
        ranges = sorted({tuple(_lines_window(value)) for value in args.line})
        rel = args.line_file or entry["markdown"]
        path = _checked_file(lib, entry, rel)
        try:
            with path.open(encoding="utf-8-sig") as source:
                count = sum(1 for _ in source)
        except (OSError, UnicodeError) as exc:
            raise ValueError(f"Cannot read UTF-8 lines from {rel!r}") from exc
        if max(last for _, last in ranges) > count:
            raise ValueError(f"Line location exceeds {count} lines in {rel!r}")
        anchors["lines"] = {"file": rel, "sha256": entry["files"][rel],
                            "ranges_1based_inclusive": [list(pair) for pair in ranges]}
    if args.block:
        rel = entry["blocks"]
        path = _checked_file(lib, entry, rel)
        try:
            blocks = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as exc:
            raise ValueError(f"Cannot read MinerU block list: {rel!r}") from exc
        if not isinstance(blocks, list):
            raise ValueError("Expected a MinerU content list")
        locations = []
        for index in sorted(set(args.block)):
            if index < 0 or index >= len(blocks) or not isinstance(blocks[index], dict):
                raise ValueError(f"Invalid 0-based block index: {index}")
            page = blocks[index].get("page_idx")
            if page is not None and (type(page) is not int or page < 0):
                raise ValueError(f"Invalid MinerU page_idx at block {index}")
            locations.append({"index0": index, "parse_page_idx0": page})
        anchors["blocks"] = {"file": rel, "sha256": entry["files"][rel],
                             "items": locations}
    return anchors


def _original(args, lib, entry):
    location = None
    if args.original_location is not None:
        location = _text(args.original_location, "original location")
    pages = sorted(set(args.original_page))
    print_pages = list(dict.fromkeys(_text(page, "printed page") for page in args.printed_page))
    if (pages or print_pages) and not args.verify_original:
        raise ValueError("Original page numbers require --verify-original")
    if pages and min(pages) < 1:
        raise ValueError("Original physical pages are 1-based")
    original = {"location": location, "verified": None}
    if args.verify_original:
        if not (location or pages or print_pages):
            raise ValueError("Original verification requires an explicit original location")
        rel = entry.get("original")
        _checked_file(lib, entry, rel)
        if entry["files"][rel] != entry["sha256"]:
            raise ValueError("The registered original does not match the source SHA-256")
        original.update(verified=True, file=rel, sha256=entry["sha256"],
                        physical_pages_1based=pages, printed_pages=print_pages)
    return original


def _source(entry):
    return {field: entry[field] for field in
            ("work", "role", "version", "revision", "format", "sha256", "cache_id")}


def _siblings(db, entry):
    return {
        entry_id: other for entry_id, other in db["entries"].items()
        if (other["work"], other["role"], other["format"]) ==
        (entry["work"], entry["role"], entry["format"])
    }


def _note(lib, relative):
    parts = relative.split("/")
    if (parts[0] != "notes" or len(parts) < 2 or
            any(part in ("", ".", "..") for part in parts) or "\\" in relative):
        raise ValueError("--note must be a project literature path under notes/")
    if not safe(lib, relative).is_file():
        raise ValueError(f"Note does not exist: {relative!r}")
    return relative


def _record(args):
    question = _text(args.question, "question")
    finding = _text(args.finding, "finding") if args.finding is not None else ""
    pending = list(dict.fromkeys(_text(item, "pending item") for item in args.pending))
    if not (finding or pending):
        raise ValueError("Provide a finding or at least one pending item")

    def update(lib, db):
        entry = _entry(db, args.entry)
        snapshot = None
        if args.collection is not None:
            name = _text(args.collection, "collection name")
            snapshot = {"name": name, "members": list(_members(db, name))}
            if entry["work"] not in snapshot["members"]:
                raise ValueError("The cited work is outside the selected collection")
            snapshot["sha256"] = _hash(snapshot)
        payload = {
            "entry": args.entry,
            "source": _source(entry),
            "question": question,
            "finding": finding,
            "kind": args.kind,
            "scope": _text(args.scope, "scope") if args.scope is not None else None,
            "anchors": _anchors(args, lib, entry),
            "original": _original(args, lib, entry),
            "pending": pending,
            "next": _text(args.next_location, "next location") if args.next_location is not None else None,
            "checks": {
                "proof_rechecked": args.proof_rechecked or None,
                "experiment_reproduced": args.experiment_reproduced or None,
                "user_read": args.user_read or None,
            },
            "note": _note(lib, args.note) if args.note is not None else None,
            "collection": snapshot,
            "supersedes": args.supersedes,
        }
        identity = {**payload, "question": _key(question)}
        record_id = "ev-" + _hash(identity)[:24]
        records = db["evidence"]
        for previous in records:
            if previous["id"] == record_id:
                saved_identity = {field: previous.get(field) for field in payload}
                saved_identity["question"] = _key(previous["question"])
                if saved_identity != identity:
                    raise ValueError(f"Evidence ID collision: {record_id}")
                return {"record": previous, "created": False}
        if args.supersedes:
            target = next((item for item in records if item["id"] == args.supersedes), None)
            if target is None or _key(target["question"]) != identity["question"]:
                raise ValueError("--supersedes must identify evidence for the same question")
            if any(item.get("supersedes") == args.supersedes for item in records):
                raise ValueError("The selected evidence has already been superseded")
        record = {
            **payload,
            "id": record_id,
            "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "known_entries": sorted(_siblings(db, entry)),
        }
        records.append(record)
        return {"record": record, "created": True}

    return mutate(args.project, update)


def _warnings(lib, db, record, file_status):
    entry = db["entries"].get(record["entry"])
    if entry is None:
        return [{"type": "entry-unavailable"}]
    if _source(entry) != record["source"]:
        return [{"type": "entry-identity-changed"}]
    warnings = []
    for item in (*record["anchors"].values(), record["original"]):
        if "file" not in item:
            continue
        rel = item["file"]
        if entry["files"].get(rel) != item["sha256"]:
            warnings.append({"type": "catalog-file-hash-changed", "file": rel})
            continue
        key = (record["entry"], rel)
        if key not in file_status:
            try:
                _checked_file(lib, entry, rel)
            except ValueError:
                file_status[key] = False
            else:
                file_status[key] = True
        if not file_status[key]:
            warnings.append({"type": "file-unavailable-or-invalid", "file": rel})
    for entry_id, other in sorted(_siblings(db, entry).items()):
        if other["version"] == entry["version"] and other["revision"] > entry["revision"]:
            warnings.append({"type": "newer-revision", "entry": entry_id,
                             "revision": other["revision"]})
        elif other["version"] != entry["version"] and entry_id not in record["known_entries"]:
            warnings.append({"type": "additional-version", "entry": entry_id,
                             "version": other["version"]})
    return warnings


def _history(args):
    if all(value is None for value in (args.question, args.work, args.entry)):
        raise ValueError("Select at least one question, work or entry")
    lib = args.project / "literature"
    db = load_db(lib)
    question = _key(_text(args.question, "question")) if args.question is not None else None
    work_id = _work_id(db, args.work) if args.work is not None else None
    if args.entry is not None and not _ENTRY_ID.fullmatch(args.entry):
        raise ValueError("Expected an exact entry ID")
    records = db["evidence"]
    replacements = {item["supersedes"]: item["id"] for item in records if item.get("supersedes")}
    results = []
    file_status = {}
    for item in reversed(records):
        if ((question is not None and _key(item["question"]) != question) or
                (work_id is not None and item["source"]["work"] != work_id) or
                (args.entry is not None and item["entry"] != args.entry)):
            continue
        replaced_by = replacements.get(item["id"])
        if replaced_by and not args.all:
            continue
        warnings = _warnings(lib, db, item, file_status)
        if args.pending and not (item["pending"] or warnings):
            continue
        results.append({"record": item, "superseded_by": replaced_by, "warnings": warnings})
    resume = None
    for item in results:
        record = item["record"]
        if not item["superseded_by"] and (record["next"] or record["pending"] or item["warnings"]):
            resume = {"id": record["id"], "entry": record["entry"], "question": record["question"],
                      "scope": record["scope"], "next": record["next"],
                      "pending": record["pending"], "warnings": item["warnings"]}
            break
    return {"results": results, "resume": resume}


def add_commands(subparsers):
    """Register the local project evidence commands with an existing parser."""
    alias = subparsers.add_parser("alias", help="Add or remove a work alias")
    alias.add_argument("work")
    alias.add_argument("alias")
    alias.add_argument("--remove", action="store_true")
    alias.set_defaults(handler=_alias)

    collection = subparsers.add_parser("collection", help="Manage named work collections")
    actions = collection.add_subparsers(dest="collection_action", required=True)
    actions.add_parser("list")
    actions.add_parser("show").add_argument("name")
    actions.add_parser("remove").add_argument("name")
    setting = actions.add_parser("set")
    setting.add_argument("name")
    setting.add_argument("works", nargs="+")
    collection.set_defaults(handler=_collection)

    record = subparsers.add_parser("record", help="Save a reading note or evidence")
    record.add_argument("entry")
    record.add_argument("--question", required=True)
    record.add_argument("--finding")
    record.add_argument("--kind", choices=_KINDS, default="reading")
    record.add_argument("--scope", help="Actual reading scope, if known")
    record.add_argument("--line", action="append", default=[], metavar="START[:END]")
    record.add_argument("--line-file", help="Registered UTF-8 file relative to the entry")
    record.add_argument("--block", type=int, action="append", default=[], metavar="INDEX0")
    record.add_argument("--original-location", help="Section, theorem, table or other original locator")
    record.add_argument("--original-page", type=int, action="append", default=[], metavar="PAGE1")
    record.add_argument("--printed-page", action="append", default=[])
    record.add_argument("--verify-original", action="store_true", help="Attest to checking the original locator")
    record.add_argument("--proof-rechecked", action="store_true")
    record.add_argument("--experiment-reproduced", action="store_true")
    record.add_argument("--user-read", action="store_true")
    record.add_argument("--pending", action="append", default=[])
    record.add_argument("--next", dest="next_location")
    record.add_argument("--note", help="Existing project note path under notes/")
    record.add_argument("--collection")
    record.add_argument("--supersedes")
    record.set_defaults(handler=_record)

    history = subparsers.add_parser("history", help="Look up project evidence and open items")
    history.add_argument("--question")
    history.add_argument("--work")
    history.add_argument("--entry")
    history.add_argument("--pending", action="store_true", help="Only open items and records with warnings")
    history.add_argument("--all", action="store_true", help="Include superseded records")
    history.set_defaults(handler=_history)
