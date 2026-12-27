"""Project-local discovery, optional full-text acceleration, and bounded reading."""

import base64
import hashlib
import json
import os
import re
import sqlite3
import tempfile
import unicodedata
from collections import Counter, defaultdict
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from library import checked, file_for, load_db, safe


INDEX = ".discovery.sqlite3"
INDEX_VERSION = 1
MAX_SOURCE = 32 * 1024 * 1024
NOTE_DIRS = ("notes", "docs", "topics", "synthesis")
NOTE_SUFFIXES = {".md", ".txt", ".json", ".jsonl", ".csv", ".tsv", ".rst"}
CJK = re.compile(r"[\u3400-\u9fff]+")
WORDS = re.compile(r"[\u3400-\u9fff]+|[^\W_]+", re.UNICODE)
STOP = set("the and for how are what where which does with from this that into about".split())
STOP_CJK = set("什么 如何 哪些 是否 一下 请问 哪个 有关 相关".split())


@dataclass
class Source:
    key: str
    kind: str
    work: str | None = None
    entry: str | None = None
    file: str | None = None
    path: Path | None = None
    signature: str = ""
    expected_hash: str | None = None
    payload: object = None


def _norm(value):
    return " ".join(unicodedata.normalize("NFKC", str(value)).casefold().split())


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _digest(value):
    return hashlib.sha256(value).hexdigest()


def _terms(value):
    terms = set()
    for word in WORDS.findall(value):
        if CJK.fullmatch(word):
            terms.update(word[i:i + 2] for i in range(len(word) - 1))
        elif len(word) >= 2 and word not in STOP:
            terms.add(word)
    return terms - STOP_CJK


def _range(value, name, minimum):
    match = re.fullmatch(r"([0-9]{1,9})(?::([0-9]{1,9}))?", str(value))
    if not match:
        raise ValueError(f"{name} must be N or N:M")
    first = int(match[1])
    last = int(match[2] or first)
    if first < minimum or last < first:
        raise ValueError(f"invalid {name} range")
    return first, last


def _library(project):
    lib = project / "literature"
    safe(lib.parent, "literature")
    if lib.resolve() != lib or (lib.exists() and not lib.is_dir()):
        raise ValueError("literature must be a directory inside the project")
    return lib


def _note(lib, relative):
    relative = relative.replace("\\", "/")
    pieces = relative.split("/")
    if len(pieces) < 2 or pieces[0] not in NOTE_DIRS or any(
        part in ("", ".", "..") or ":" in part for part in pieces
    ):
        raise ValueError("legacy paths must be inside notes/, docs/, topics/, or synthesis/")
    path = safe(lib, relative)
    if path.resolve() != lib.joinpath(*pieces) or path.suffix.lower() not in NOTE_SUFFIXES:
        raise ValueError("unsafe or unsupported legacy file")
    if not path.is_file():
        raise ValueError("legacy file is missing")
    return path


def _bytes(path):
    with path.open("rb") as stream:
        data = stream.read(MAX_SOURCE + 1)
    if len(data) > MAX_SOURCE:
        raise ValueError("source exceeds 32 MiB")
    return data


def _file_stamp(path):
    if not path.is_file():
        raise ValueError("source is missing or is not a regular file")
    stat = path.stat()
    return f"{stat.st_dev}:{stat.st_ino}:{stat.st_mtime_ns}:{stat.st_ctime_ns}:{stat.st_size}"


def _catalog(lib):
    if not lib.exists():
        return {"works": {}, "entries": {}, "collections": {}, "evidence": []}
    return load_db(lib)


def _sources(lib, db, problems, *, metadata=True):
    if metadata:
        for ident, work in db["works"].items():
            label = {"id": ident, **{field: work[field] for field in
                     ("title", "aliases", "doi", "citation_key", "citation_keys") if field in work}}
            if work.get("entries"):
                label["entries"] = {key: {field: db["entries"][key].get(field) for field in
                                    ("role", "version", "format", "cache_id", "sha256")}
                                    for key in work["entries"] if key in db["entries"]}
            yield Source(f"work/{ident}", "work", ident, payload=label)
        for name, members in db["collections"].items():
            yield Source(f"collection/{name}", "collection", payload={"name": name, "works": members})
        replacements = {record.get("supersedes"): record.get("id") for record in db["evidence"]
                        if isinstance(record, dict) and isinstance(record.get("supersedes"), str)}
        for index, evidence in enumerate(db["evidence"]):
            if not isinstance(evidence, dict):
                continue
            entry = evidence.get("entry_id", evidence.get("entry"))
            entry = entry if isinstance(entry, str) else None
            work = evidence.get("work_id", evidence.get("work"))
            if not isinstance(work, str):
                work = db["entries"].get(entry, {}).get("work")
            if work is None and isinstance(evidence.get("source"), dict):
                work = evidence["source"].get("work")
            payload = dict(evidence)
            if isinstance(evidence.get("id"), str) and evidence["id"] in replacements:
                payload["superseded_by"] = replacements[evidence["id"]]
            yield Source(f"evidence/{index}", "evidence", work, entry, payload=payload)

    for ident, entry in db["entries"].items():
        for field in ("markdown", "blocks", "locators"):
            relative = entry.get(field)
            if not isinstance(relative, str):
                continue
            kind = {"markdown": "markdown", "blocks": "blocks", "locators": "native"}[field]
            key = f"{ident}/{field}"
            try:
                path = file_for(lib, entry, relative)
                expected = entry["files"][relative]
                if not isinstance(expected, str) or not re.fullmatch("[0-9a-f]{64}", expected):
                    raise ValueError("invalid material SHA-256")
                stamp = f"{expected}:{_file_stamp(path)}"
                yield Source(key, kind, entry["work"], ident, relative, path, stamp, expected)
            except (OSError, ValueError, KeyError) as exc:
                problems.append({"source": key, "error": str(exc)})

    for folder in NOTE_DIRS:
        root = lib / folder
        if not root.is_dir() or root.resolve() != root:
            continue
        for parent, dirs, files in os.walk(root):
            dirs[:] = sorted(name for name in dirs
                             if (Path(parent) / name).resolve() == Path(parent) / name
                             and not name.startswith("."))
            for name in sorted(files):
                if name.startswith(".") or Path(name).suffix.lower() not in NOTE_SUFFIXES:
                    continue
                relative = (Path(parent) / name).relative_to(lib).as_posix()
                try:
                    path = _note(lib, relative)
                    stamp = _file_stamp(path)
                    kind = "note" if folder == "notes" else "topic"
                    yield Source(f"legacy/{relative}", kind, file=relative, path=path, signature=stamp)
                except (OSError, ValueError) as exc:
                    problems.append({"source": relative, "error": str(exc)})


def _block_text(block):
    keys = ("text", "table_body", "table_caption", "table_footnote",
            "img_caption", "img_footnote", "image_caption", "image_footnote",
            "equation", "latex", "code", "code_body", "index", "list_items")
    return "\n".join(_text_values(block[key]) for key in keys if key in block).strip()


def _text_values(value):
    if isinstance(value, str):
        return value
    if isinstance(value, (list, tuple)):
        return " ".join(_text_values(item) for item in value)
    if isinstance(value, dict):
        return " ".join(_text_values(item) for item in value.values())
    return "" if value is None else str(value)


def _locator(block, index):
    loc = {"block": index}
    if type(block.get("page_idx")) is int and block["page_idx"] >= 0:
        loc["parsed_page"] = block["page_idx"] + 1
    if isinstance(block.get("type"), str):
        loc["type"] = block["type"]
    bbox = block.get("bbox")
    if isinstance(bbox, list) and len(bbox) == 4 and all(type(item) in (int, float) for item in bbox):
        loc["bbox"] = bbox
    return loc


def _blocks(value):
    if not isinstance(value, list) or any(not isinstance(item, dict) for item in value):
        raise ValueError("expected a MinerU content list")
    return value


def _source_text(source):
    raw = _bytes(source.path)
    if source.expected_hash is not None and _digest(raw) != source.expected_hash:
        raise ValueError("material SHA-256 mismatch")
    return raw.decode("utf-8-sig")


def _passages(source):
    if source.path is None:
        yield _json(source.payload), {}
        return
    raw = _source_text(source)
    if source.kind in ("blocks", "native"):
        yield from _structured_passages(json.loads(raw), native=source.kind == "native")
    else:
        lines = raw.splitlines()
        for index, line in enumerate(lines, 1):
            yield line, {"line": index}


def _connect_ro(path):
    return sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)


def _open_index(lib):
    conn = None
    try:
        path = safe(lib, INDEX)
        if not path.is_file():
            return None
        conn = _connect_ro(path)
        if conn.execute("PRAGMA user_version").fetchone() != (INDEX_VERSION,):
            conn.close()
            return None
        conn.execute("SELECT count(*) FROM sources").fetchone()
        conn.execute("SELECT rowid FROM corpus WHERE corpus MATCH '\"probe\"' LIMIT 1").fetchall()
        return conn
    except (OSError, ValueError, sqlite3.Error):
        if conn is not None:
            conn.close()
        return None


def _index_stamps(conn):
    if conn.execute("PRAGMA integrity_check(1)").fetchone() != ("ok",):
        raise sqlite3.DatabaseError("discovery database failed SQLite integrity check")
    sources = dict(conn.execute("SELECT key, stamp FROM sources"))
    matching = conn.execute(
        "SELECT count(*) FROM sources JOIN corpus ON sources.id = corpus.rowid"
    ).fetchone()[0]
    count = conn.execute("SELECT count(*) FROM corpus").fetchone()[0]
    if len(sources) != matching or count != matching:
        raise sqlite3.DatabaseError("discovery sources and FTS rows disagree")
    return sources


def _reset(conn):
    conn.execute("CREATE TABLE sources (id INTEGER PRIMARY KEY, key TEXT UNIQUE NOT NULL, stamp TEXT NOT NULL)")
    conn.execute("CREATE VIRTUAL TABLE corpus USING fts5(body, tokenize='trigram')")
    conn.execute(f"PRAGMA user_version = {INDEX_VERSION}")


def _write_index(conn, sources, problems):
    old = {key: (rowid, stamp) for rowid, key, stamp in
           conn.execute("SELECT id, key, stamp FROM sources")}
    added = updated = unchanged = removed = 0
    for source in sources:
        previous = old.pop(source.key, None)
        if previous and previous[1] == source.signature:
            unchanged += 1
            continue
        try:
            body = "\n".join(_norm(line) for line, _ in _passages(source))
        except (OSError, ValueError) as exc:
            problems.append({"source": source.key, "error": str(exc)})
            if previous:
                old[source.key] = previous
            continue
        if previous:
            rowid = previous[0]
            conn.execute("UPDATE sources SET stamp = ? WHERE id = ?", (source.signature, rowid))
            conn.execute("DELETE FROM corpus WHERE rowid = ?", (rowid,))
            updated += 1
        else:
            rowid = conn.execute("INSERT INTO sources (key, stamp) VALUES (?, ?)",
                                 (source.key, source.signature)).lastrowid
            added += 1
        conn.execute("INSERT INTO corpus (rowid, body) VALUES (?, ?)", (rowid, body))
    for rowid, _ in old.values():
        conn.execute("DELETE FROM corpus WHERE rowid = ?", (rowid,))
        conn.execute("DELETE FROM sources WHERE id = ?", (rowid,))
        removed += 1
    conn.execute("INSERT INTO corpus(corpus) VALUES('integrity-check')")
    return {"added": added, "updated": updated, "unchanged": unchanged, "removed": removed}


def _reindex(args):
    lib = _library(args.project)
    if not lib.is_dir():
        raise ValueError("project has no literature directory")
    problems = []
    previous = None
    temp = None
    try:
        sources = list(_sources(lib, _catalog(lib), problems, metadata=False))
        destination = safe(lib, INDEX)
        if not args.rebuild:
            previous = _open_index(lib)
        if previous is not None:
            try:
                old_stamps = _index_stamps(previous)
            except sqlite3.DatabaseError:
                previous.close()
                previous = None
            else:
                if old_stamps == {source.key: source.signature for source in sources}:
                    return {"backend": "fts5", "added": 0, "updated": 0,
                            "unchanged": len(sources), "removed": 0, "issues": problems}

        fd, name = tempfile.mkstemp(prefix=".discovery-", suffix=".sqlite3", dir=lib)
        temp = Path(name)
        os.close(fd)
        try:
            with closing(sqlite3.connect(temp)) as conn:
                if previous is not None:
                    previous.backup(conn)
                else:
                    _reset(conn)
                stats = _write_index(conn, sources, problems)
                conn.commit()
        except sqlite3.DatabaseError:
            if previous is None:
                raise
            # A damaged FTS index may fail its write-time integrity check.
            temp.unlink()
            with closing(sqlite3.connect(temp)) as conn:
                _reset(conn)
                stats = _write_index(conn, sources, problems)
                conn.commit()
        if previous is not None:
            previous.close()
            previous = None
        os.replace(temp, destination)
        return {"backend": "fts5", **stats, "issues": problems}
    except sqlite3.Error as exc:
        if _fts_unavailable(exc):
            return {"backend": "scan", "reason": str(exc), "issues": problems}
        raise ValueError(f"cannot rebuild discovery index: {exc}") from exc
    except (OSError, KeyError) as exc:
        raise ValueError(f"cannot rebuild discovery index: {exc}") from exc
    finally:
        if previous is not None:
            previous.close()
        if temp is not None:
            temp.unlink(missing_ok=True)


def _fts_unavailable(exc):
    return any(marker in str(exc).lower() for marker in ("no such module", "no such tokenizer"))


def _candidates(lib, phrases):
    if not phrases or any(len(phrase) < 3 or "\0" in phrase for phrase in phrases):
        return None
    conn = _open_index(lib)
    if conn is None:
        return None
    expression = " OR ".join('"' + phrase.replace('"', '""') + '"' for phrase in sorted(phrases))
    try:
        with closing(conn):
            stamps = dict(conn.execute("SELECT key, stamp FROM sources JOIN corpus ON sources.id = corpus.rowid"))
            hits = {key for key, in conn.execute(
                "SELECT key FROM sources JOIN corpus ON sources.id = corpus.rowid WHERE corpus MATCH ?",
                (expression,))}
            return stamps, hits
    except sqlite3.Error:
        return None


def _work_identities(db, work_id):
    work = db["works"].get(work_id, {})
    doi = work.get("doi")
    keys = {("doi", _norm(doi).removeprefix("https://doi.org/"))} if doi else set()
    for key in work.get("entries", []):
        digest = db["entries"].get(key, {}).get("sha256")
        if isinstance(digest, str) and re.fullmatch("[0-9a-f]{64}", digest):
            keys.add(("sha256", digest))
    return keys


def _legacy_keys(db):
    keys = defaultdict(set)
    for entry_id, entry in db["entries"].items():
        keys[entry_id].add(entry["work"])
        if entry.get("cache_id"):
            keys[_norm(entry["cache_id"])].add(entry["work"])
    for work_id, work in db["works"].items():
        if work.get("doi"):
            keys[_norm(work["doi"]).removeprefix("https://doi.org/")].add(work_id)
    if not keys:
        return None, keys
    alternatives = "|".join(re.escape(key) for key in sorted(keys, key=len, reverse=True))
    return re.compile(r"(?<![\w-])(?:" + alternatives + r")(?![\w-])"), keys


def _labels(source):
    data = source.payload
    if source.kind == "work":
        labels = [data["id"], data.get("title"), data.get("doi"), data.get("citation_key")]
        labels.extend(data.get("aliases") or [])
        labels.extend(data.get("citation_keys") or [])
        for entry_id, entry in data.get("entries", {}).items():
            labels.extend([entry_id, entry["cache_id"], entry["sha256"]])
    elif source.kind == "collection":
        labels = [data["name"]]
    elif source.kind == "evidence":
        labels = [data.get(field) for field in ("id", "question", "topic", "claim_id")]
    else:
        labels = [source.file, Path(source.file).name, Path(source.file).stem] if source.file else []
    return {_norm(label) for label in labels if label}


def _status(data):
    return {key: data[key] for key in ("status", "supersedes", "superseded_by", "verification")
            if key in data}


def _snippet(value, term):
    normalized = _norm(value)
    position = normalized.find(term)
    start = max(0, position - 45)
    return ("…" if start else "") + normalized[start:start + 260] + (
        "…" if len(normalized) > start + 260 else "")


def _hit(source, passage, loc, reason, term, score):
    result = {"kind": source.kind, "reason": reason, "term": term,
              "snippet": _snippet(passage, term), "location": loc, "score": score}
    if source.file:
        result["file"] = source.file
    if source.entry:
        result["entry"] = source.entry
    if source.kind == "evidence":
        result["evidence"] = source.payload.get("id", source.key)
        result.update(_status(source.payload))
    return result


def _project_search(lib, db, query, args, groups, issues):
    query_terms = _terms(query)
    phrases = {query} | (query_terms if args.question else set())
    file_pattern, file_keys = _legacy_keys(db)
    exact_works = {work_id for work_id, work in db["works"].items() if query in {
        _norm(label) for label in (work_id, work.get("title"), work.get("doi"),
                                   work.get("citation_key"), *work.get("aliases", [])) if label
    }}
    related_keys = {key for key, works in file_keys.items() if exact_works.intersection(works)}
    index = None if args.semantic else _candidates(lib, phrases)
    linked_index = _candidates(lib, phrases | related_keys) if index and related_keys else index
    contexts = []
    candidates = []
    note_links = defaultdict(set)
    for record in db["evidence"]:
        if not isinstance(record, dict) or not isinstance(record.get("note"), str):
            continue
        entry_id = record.get("entry")
        if isinstance(entry_id, str) and entry_id in db["entries"]:
            note_links[record["note"]].add(db["entries"][entry_id]["work"])
    for source in _sources(lib, db, issues):
        labels = _labels(source)
        exact = query in labels
        label_match = exact or (not args.exact and any(query in label for label in labels))
        if args.exact and not exact and source.path is None and source.kind != "evidence":
            continue
        legacy = source.kind in ("note", "topic")
        linked = set(note_links[source.file]) if legacy else set()
        active_index = linked_index if legacy else index
        if (active_index and source.path and not label_match and not linked.intersection(exact_works)
                and active_index[0].get(source.key) == source.signature and source.key not in active_index[1]):
            continue
        if isinstance(source.work, str) and source.work in db["works"]:
            linked.add(source.work)
        if source.kind == "collection":
            linked.update(work for work in source.payload["works"] if work in db["works"])
        hits = []
        if exact:
            hits.append(_hit(source, query, {}, "exact label", query, 125))
        elif label_match:
            hits.append(_hit(source, next(label for label in sorted(labels) if query in label),
                             {}, "label phrase", query, 92))
        if legacy and linked.intersection(exact_works):
            hits.append(_hit(source, source.file, {}, "linked evidence note", query, 58))
        try:
            for passage, loc in _passages(source):
                value = _norm(passage)
                if not value:
                    continue
                if file_pattern and legacy:
                    for match in file_pattern.finditer(value):
                        linked.update(file_keys[match[0]])
                        if match[0] in related_keys and len(hits) < 6:
                            hits.append(_hit(source, passage, loc, "linked material identifier", match[0], 58))
                if query in value:
                    if not args.exact or value == query or exact:
                        base = {"work": 90, "topic": 85, "note": 76,
                                "evidence": 80, "collection": 87}.get(source.kind, 65)
                        if source.kind == "evidence" and (
                            source.payload.get("superseded_by") or
                            source.payload.get("status") in ("superseded", "stale", "invalidated")
                        ):
                            base -= 12
                        hits.append(_hit(source, passage, loc, "phrase", query, base))
                elif args.question and not args.exact:
                    matching = sorted(term for term in query_terms if term in value)
                    if matching:
                        hits.append(_hit(source, passage, loc, "question terms", matching[0],
                                         35 + min(20, len(matching) * 3)))
                if len(hits) > 6:
                    hits.sort(key=lambda item: -item["score"])
                    del hits[6:]
                if args.semantic:
                    words = _terms(value)
                    if words and source.kind != "work" and len(contexts) < 50000:
                        contexts.append((source.key, passage, loc, words))
        except (OSError, ValueError) as exc:
            issues.append({"source": source.key, "error": str(exc)})
            continue
        hits.sort(key=lambda item: -item["score"])
        candidates.append((source, linked, hits[:6]))

    expansions = {}
    if args.semantic and query_terms:
        count = Counter()
        related = Counter()
        for _, _, _, terms in contexts:
            count.update(terms)
            if terms & query_terms:
                related.update(terms - query_terms)
        ranked = sorted(related, key=lambda term: (-related[term] / count[term] ** 0.5, term))
        expansions = {term: related[term] / count[term] ** 0.5 for term in ranked[:12]}
        expanded_hits = defaultdict(list)
        for key, passage, loc, terms in contexts:
            if terms & query_terms:
                continue
            shared = terms.intersection(expansions)
            if shared:
                term = min(shared, key=lambda item: (-expansions[item], item))
                expanded_hits[key].append((min(24, 9 + 3 * len(shared)), term, passage, loc))
        for source, _, hits in candidates:
            if hits:
                continue
            ranked_hits = sorted(expanded_hits[source.key], key=lambda item: -item[0])
            for score, term, passage, loc in ranked_hits[:3]:
                hits.append(_hit(source, passage, loc, "local co-occurrence", term, score))

    project = str(lib.parent)
    for source, linked, hits in candidates:
        if not hits:
            continue
        for hit in hits:
            hit["project"] = project
        for work_id in sorted(linked) or [None]:
            work = db["works"].get(work_id, {})
            key = (project, work_id, "" if work_id else source.key)
            group = groups.setdefault(key, {
                "works": [{"project": project, "work": work_id, "title": work.get("title"),
                           "entries": work.get("entries", [])}] if work_id else [],
                "hits": [], "identity": _work_identities(db, work_id),
            })
            group["hits"].extend(hits)
    return ("fts5" if index else "scan"), list(expansions)


def _merge(groups):
    merged = []
    for group in groups.values():
        projects = {work["project"] for work in group["works"]}
        for old in merged[:]:
            old_projects = {work["project"] for work in old["works"]}
            if projects.isdisjoint(old_projects) and group["identity"] & old["identity"]:
                group["works"].extend(old["works"])
                group["identity"].update(old["identity"])
                group["hits"].extend(old["hits"])
                projects.update(old_projects)
                merged.remove(old)
        merged.append(group)
    for group in merged:
        del group["identity"]
        group["hits"].sort(key=lambda hit: -hit["score"])
        group["score"] = group["hits"][0]["score"]
        group["hit_count"] = len(group["hits"])
        group["hits"] = group["hits"][:8]
    return sorted(merged, key=lambda result: -result["score"])


def _search(args):
    query = _norm(args.query)
    if not query or len(query) > 500 or "\0" in query:
        raise ValueError("search query must contain 1–500 characters")
    if args.exact and (args.semantic or args.question):
        raise ValueError("--exact cannot be combined with --question or --semantic")
    if not 1 <= args.limit <= 100:
        raise ValueError("--limit must be between 1 and 100")
    groups, issues, projects = {}, [], {}
    roots = dict.fromkeys([args.project, *(path.resolve() for path in args.also)])
    for project in roots:
        project_issues = []
        try:
            lib = _library(project)
            if not lib.is_dir():
                raise ValueError("project has no literature directory")
            backend, expansions = _project_search(lib, _catalog(lib), query, args, groups, project_issues)
            projects[str(project)] = {"backend": backend, "expansions": expansions}
        except (OSError, ValueError, KeyError) as exc:
            project_issues.append({"source": "literature", "error": str(exc)})
        issues.extend({"project": str(project), **issue} for issue in project_issues)
    results = _merge(groups)
    return {"query": args.query, "projects": projects, "results": results[:args.limit],
            "total": len(results), "issues": issues}


def _native_records(value):
    if isinstance(value, dict):
        value = value.get("blocks")
    if not isinstance(value, list):
        raise ValueError("expected native locator records")
    for block in value:
        if (not isinstance(block, dict) or not isinstance(block.get("locator"), (str, dict))
                or not isinstance(block.get("text"), str)):
            raise ValueError("invalid native locator record")
        yield block["text"], block["locator"]


def _structured_passages(value, native=False):
    if native or isinstance(value, dict) or (
        isinstance(value, list) and value and isinstance(value[0], dict)
        and "locator" in value[0]
    ):
        for index, (text, locator) in enumerate(_native_records(value)):
            yield text, {"block": index, "locator": locator}
    else:
        for index, block in enumerate(_blocks(value)):
            yield _block_text(block), _locator(block, index)


def _resume_decode(value):
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,4096}", value):
        raise ValueError("invalid continuation token")
    try:
        data = json.loads(base64.urlsafe_b64decode(value + "=" * (-len(value) % 4)))
        target, mode, selection, digest, index, offset = data
        if (not isinstance(target, str) or mode not in ("lines", "page", "block", "locator")
                or not isinstance(digest, str) or type(index) is not int
                or type(offset) is not int or index < 0 or offset < 0
                or (selection is not None and not isinstance(selection, str))):
            raise ValueError
        return target, mode, selection, digest, index, offset
    except (ValueError, TypeError) as exc:
        raise ValueError("invalid continuation token") from exc


def _resume_encode(target, mode, selection, digest, index, offset):
    return base64.urlsafe_b64encode(
        _json([target, mode, selection, digest, index, offset]).encode("utf-8")
    ).decode("ascii").rstrip("=")


def _native_selector(selector):
    if not selector.strip() or len(selector) > 500:
        raise ValueError("locator must contain 1–500 characters")
    if selector.startswith("{"):
        criteria = json.loads(selector)
        if not isinstance(criteria, dict) or not criteria:
            raise ValueError("structured locator must be a nonempty JSON object")
        return criteria
    return selector


def _selector_matches(criteria, locator):
    if isinstance(criteria, dict):
        return isinstance(locator, dict) and all(
            key in locator and locator[key] == value for key, value in criteria.items()
        )
    return criteria == locator


def _material_rows(entry, raw, mode, selection, native):
    if mode == "lines":
        lines = raw.splitlines()
        first, last = _range(selection, "lines", 1) if selection is not None else (1, len(lines))
        for index in range(first - 1, min(last, len(lines))):
            yield lines[index], {"line": index + 1}
        return

    value = json.loads(raw)
    if mode in ("page", "block"):
        minimum = 1 if mode == "page" else 0
        first, last = _range(selection, mode, minimum)
        field = "parsed_page" if mode == "page" else "block"
        criteria = None
    else:
        criteria = _native_selector(selection)
        if isinstance(criteria, dict):
            if set(criteria) == {"page_idx0"} and type(criteria["page_idx0"]) is int:
                yield from _material_rows(entry, raw, "page", str(criteria["page_idx0"] + 1), native)
                return
            if set(criteria) == {"content_list_index0"} and type(criteria["content_list_index0"]) is int:
                yield from _material_rows(entry, raw, "block", str(criteria["content_list_index0"]), native)
                return

    for text, location in _structured_passages(value, native):
        if criteria is not None:
            if not _selector_matches(criteria, location.get("locator")):
                continue
        elif not first <= location.get(field, -1) <= last:
            continue
        page = location.get("parsed_page")
        page_map = entry.get("page_map")
        if page and isinstance(page_map, dict):
            for key, label in (("pdf_start", "mapped_pdf_page"), ("print_start", "mapped_print_page")):
                if type(page_map.get(key)) is int:
                    location[label] = page_map[key] + page - 1
            if any(key.startswith("mapped_") for key in location):
                location["page_mapping"] = "manual, original page not verified"
        yield text, location


def _select_entry(db, target):
    if target in db["entries"]:
        return target, db["entries"][target]
    if target in db["works"]:
        ids = db["works"][target]["entries"]
        usable = [key for key in ids if key in db["entries"]
                  and db["entries"][key].get("mode") != "reference"]
        if len(usable) != 1:
            raise ValueError("specify an entry ID; the work has no unique reading material")
        return usable[0], db["entries"][usable[0]]
    raise ValueError("unknown entry or work ID")


def _read(args):
    lib = _library(args.project)
    if not 1 <= args.limit <= 200 or not 1 <= args.max_chars <= 40000:
        raise ValueError("read limits are 1–200 items and 1–40000 text characters")
    requested = [(mode, getattr(args, mode)) for mode in ("lines", "page", "block", "locator")
                 if getattr(args, mode) is not None]
    digest, index, offset = None, 0, 0
    if args.resume:
        if args.target or requested:
            raise ValueError("--resume already specifies the target and selection")
        target, mode, selection, digest, index, offset = _resume_decode(args.resume)
    else:
        if not args.target:
            raise ValueError("read requires a target or --resume")
        target = args.target
        mode, selection = requested[0] if requested else ("lines", None)

    legacy = "/" in target or "\\" in target
    native = False
    legacy_file = None
    try:
        if legacy:
            if mode != "lines":
                raise ValueError("legacy notes support line selection only")
            path = _note(lib, target)
            legacy_file = path.relative_to(lib).as_posix()
            target = legacy_file
            entry = {}
        else:
            target, entry = _select_entry(_catalog(lib), target)
            if mode == "lines":
                relative = entry.get("markdown")
            else:
                native = mode == "locator" and isinstance(entry.get("locators"), str)
                relative = entry.get("locators") if native else entry.get("blocks")
            if not isinstance(relative, str):
                raise ValueError(f"material has no saved {mode} source")
            path = checked(lib, entry, relative)
        data = _bytes(path)
        current_digest = _digest(data)
        if not legacy and current_digest != entry["files"][relative]:
            raise ValueError("material changed while reading")
        if digest is not None and digest != current_digest:
            raise ValueError("source changed since this continuation was issued")
        rows = _material_rows(entry, data.decode("utf-8-sig"), mode, selection, native)
        result = []
        remaining = args.max_chars
        next_token = None
        for row_index, (text, location) in enumerate(rows):
            if row_index < index:
                continue
            if row_index > index:
                offset = 0
            if offset > len(text):
                raise ValueError("invalid continuation position")
            if len(result) >= args.limit or remaining == 0:
                next_token = _resume_encode(target, mode, selection, current_digest, row_index, offset)
                break
            snippet = text[offset:offset + remaining]
            row = {**location, "text": snippet}
            if offset:
                row["offset"] = offset
            result.append(row)
            remaining -= len(snippet)
            if offset + len(snippet) < len(text):
                row["partial"] = True
                next_token = _resume_encode(
                    target, mode, selection, current_digest, row_index, offset + len(snippet)
                )
                break
    except (OSError, KeyError) as exc:
        raise ValueError(f"cannot read material: {exc}") from exc
    if not result and (selection is not None or args.resume):
        raise ValueError("no content matches the requested location")
    return {"entry": target if not legacy else None, "file": legacy_file or relative,
            "mode": mode, "source_sha256": current_digest, "items": result, "resume": next_token}


def add_commands(subparsers):
    parser = subparsers.add_parser("search", help="find work, notes, and evidence in local libraries")
    parser.add_argument("query")
    parser.add_argument("--also", action="append", type=Path, default=[], metavar="PROJECT")
    parser.add_argument("--limit", type=int, default=20)
    parser.add_argument("--question", action="store_true", help="also match terms from a question")
    parser.add_argument("--exact", action="store_true", help="match exact labels or complete passages")
    parser.add_argument("--semantic", action="store_true", help="expand terms by local co-occurrence")
    parser.set_defaults(handler=_search)

    parser = subparsers.add_parser("reindex", help="build the optional local full-text index")
    parser.add_argument("--rebuild", action="store_true", help="discard previous index contents")
    parser.set_defaults(handler=_reindex)

    parser = subparsers.add_parser("read", help="read a bounded range from one material")
    parser.add_argument("target", nargs="?", help="entry ID, work slug, or legacy path under literature")
    selector = parser.add_mutually_exclusive_group()
    selector.add_argument("--lines", metavar="N[:M]", help="1-based inclusive Markdown lines")
    selector.add_argument("--page", "--pages", metavar="N[:M]", help="1-based inclusive MinerU parsed pages")
    selector.add_argument("--block", "--blocks", metavar="N[:M]", help="0-based inclusive structure indices")
    selector.add_argument("--locator", help="native locator string or JSON object")
    selector.add_argument("--resume", metavar="TOKEN")
    parser.add_argument("--limit", type=int, default=40)
    parser.add_argument("--max-chars", type=int, default=12000)
    parser.set_defaults(handler=_read)
