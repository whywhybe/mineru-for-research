"""Offline behavior checks for discovery's public argparse handlers."""

import argparse
from contextlib import closing
import hashlib
import importlib.util
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import types
import unittest
from unittest.mock import patch


def safe(root, name):
    result = root / name
    if result.resolve() != result or not result.is_relative_to(root) or ".." in Path(name).parts:
        raise ValueError("unsafe path")
    return result


def load_db(lib):
    path = safe(lib, "library.json")
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return {"works": {}, "entries": {}, "collections": {}, "evidence": []}


def file_for(lib, entry, rel):
    folder = safe(lib.parent, entry["in_place"]) if entry.get("in_place") else safe(lib, entry["dir"])
    return safe(folder, rel)


def checked(lib, entry, rel):
    path = file_for(lib, entry, rel)
    if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != entry["files"][rel]:
        raise ValueError("material SHA-256 mismatch")
    return path


def module():
    fake = types.ModuleType("library")
    fake.checked, fake.file_for, fake.load_db, fake.safe = checked, file_for, load_db, safe
    spec = importlib.util.spec_from_file_location("_discovery_test_subject",
                                                  Path(__file__).with_name("discovery.py"))
    subject = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, {"library": fake}):
        spec.loader.exec_module(subject)
    return subject


D = module()
EID = "e-" + "1" * 24
EID2 = "e-" + "2" * 24


class DiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name).resolve() / "primary"
        self.lib = self.project / "literature"
        self.cache = self.project / "unused-cache"
        self.lib.mkdir(parents=True)
        self.parser = argparse.ArgumentParser()
        self.parser.add_argument("--project", type=Path, default=self.project)
        self.parser.add_argument("--cache-root", type=Path, default=self.cache)
        D.add_commands(self.parser.add_subparsers(required=True))

    def write(self, file, value):
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(value if isinstance(value, str) else json.dumps(value, ensure_ascii=False),
                        encoding="utf-8")

    def catalog(self, lib=None, *, wid="paper", eid=EID, digest="a", md=None, blocks=None,
                inplace=False, fmt="pdf"):
        lib = lib or self.lib
        entry = {"dir": f"works/{wid}/r1", "work": wid, "files": {}, "mode": "reading",
                 "role": "main", "version": "1", "revision": 1, "format": fmt,
                 "cache_id": "abc-long-cache-id", "sha256": digest * 64,
                 "page_map": {"pdf_start": 10, "print_start": 3}}
        folder = lib / entry["dir"]
        if inplace:
            entry["in_place"] = "old-inputs/parse"
            folder = lib.parent / entry["in_place"]
        for field, name, content in [("markdown", "full.md", md),
                                     ("blocks", "custom_content_list.json", blocks)]:
            entry[field] = name if content is not None else None
            if content is not None:
                self.write(folder / name, content)
                entry["files"][name] = hashlib.sha256((folder / name).read_bytes()).hexdigest()
        data = {"schema": 1,
                "works": {wid: {"title": "拓扑分析", "aliases": ["图网络"], "entries": [eid]}},
                "entries": {eid: entry}, "collections": {"研究合集": [wid]}, "evidence": []}
        self.write(lib / "library.json", data)
        return data

    def run_cmd(self, *argv):
        args = self.parser.parse_args(argv)
        result = args.handler(args)
        json.dumps(result)
        return result

    def test_alias_chinese_evidence_and_cross_project(self):
        data = self.catalog(md="模型共识")
        data["evidence"] = [
            {"entry": EID, "id": "ev-old", "question": "模型共识", "finding": "旧解释"},
            {"entry": EID, "id": "ev-new", "question": "模型共识",
             "finding": "新解释", "supersedes": "ev-old"},
        ]
        self.write(self.lib / "library.json", data)
        self.write(self.lib / "notes" / "study.md", "模型共识笔记\nabc-long-cache-id")
        other = self.project.parent / "other"
        self.catalog(other / "literature", wid="same-source", eid=EID2, md="模型共识")
        result = self.run_cmd("search", "模型共识", "--also", str(other))
        self.assertEqual(result["total"], 1)
        group = result["results"][0]
        self.assertEqual(len(group["works"]), 2)
        older = next(hit for hit in group["hits"] if hit.get("evidence") == "ev-old")
        self.assertEqual(older["superseded_by"], "ev-new")
        self.assertTrue(any(hit["kind"] == "note" for hit in group["hits"]))
        alias = self.run_cmd("search", "图网络", "--exact")
        self.assertEqual(alias["total"], 1)
        self.assertTrue(any(hit["reason"] == "linked material identifier"
                            for hit in alias["results"][0]["hits"]))
        self.assertEqual(self.run_cmd("search", "研究合集", "--exact")["total"], 1)
        self.assertFalse((self.lib / D.INDEX).exists())
        self.assertFalse(self.cache.exists())

    def test_incremental_index_damage_and_hash_on_demand(self):
        self.catalog(md="定理甲乙：建立可行性", blocks=[{"text": "independent block"}])
        self.write(self.lib / "notes" / "local.md", "原始笔记内容")
        first = self.run_cmd("reindex")
        if first["backend"] != "fts5":
            self.skipTest("SQLite trigram tokenizer is unavailable")
        self.assertEqual(first["added"], 3)
        index = self.lib / D.INDEX
        index_bytes = index.read_bytes()
        index_mtime = index.stat().st_mtime_ns
        with patch.object(D.tempfile, "mkstemp", side_effect=AssertionError("unexpected temporary index")), \
                patch.object(D.os, "replace", side_effect=AssertionError("unexpected index replacement")), \
                patch.object(D, "_source_text", wraps=D._source_text) as reads:
            self.assertEqual(self.run_cmd("reindex")["unchanged"], 3)
            reads.assert_not_called()
            self.assertEqual(index.read_bytes(), index_bytes)
            self.assertEqual(index.stat().st_mtime_ns, index_mtime)
            hit = self.run_cmd("search", "建立可行性")
            self.assertEqual(hit["total"], 1)
            self.assertEqual([call.args[0].kind for call in reads.call_args_list], ["markdown"])
        with closing(sqlite3.connect(index)) as conn, conn:
            conn.execute("DELETE FROM corpus WHERE rowid = (SELECT min(id) FROM sources)")
        self.assertEqual(self.run_cmd("reindex")["added"], 3)
        self.assertEqual(self.run_cmd("search", "建立可行性")["total"], 1)
        self.write(self.lib / "notes" / "local.md", "更新后的笔记内容")
        self.assertEqual(self.run_cmd("search", "更新后")["total"], 1)
        self.assertEqual(self.run_cmd("reindex")["updated"], 1)
        (self.lib / "notes" / "local.md").unlink()
        self.assertEqual(self.run_cmd("reindex")["removed"], 1)
        self.write(self.lib / "works" / "paper" / "r1" / "full.md", "已被篡改")
        result = self.run_cmd("search", "已被篡改")
        self.assertEqual(result["total"], 0)
        self.assertIn("SHA-256", result["issues"][0]["error"])
        (self.lib / D.INDEX).write_bytes(b"bad SQLite")
        before = (self.lib / D.INDEX).read_bytes()
        result = self.run_cmd("search", "independent")
        self.assertEqual(result["projects"][str(self.project)]["backend"], "scan")
        self.assertEqual(result["total"], 1)
        self.assertEqual((self.lib / D.INDEX).read_bytes(), before)
        self.assertEqual(self.run_cmd("reindex")["backend"], "fts5")

    def test_no_fts_and_semantic_expansion(self):
        self.catalog(md="robustness resilience")
        self.write(self.lib / "topics" / "context.md", "resilience recovery")
        with patch.object(D, "_reset", side_effect=sqlite3.OperationalError("no such module: fts5")):
            self.assertEqual(self.run_cmd("reindex")["backend"], "scan")
        self.assertFalse((self.lib / D.INDEX).exists())
        self.assertEqual(self.run_cmd("search", "robustness")["total"], 1)
        results = self.run_cmd("search", "robustness", "--semantic")
        self.assertEqual(results["total"], 2)
        self.assertEqual(results["results"][1]["hits"][0]["reason"], "local co-occurrence")
        self.assertIn("resilience", results["projects"][str(self.project)]["expansions"])
        self.assertEqual(self.run_cmd("search", "How can we improve robustness?", "--question")["total"], 1)

    def test_read_in_place_ranges_mapping_and_resume(self):
        blocks = [{"type": "text", "text": "alpha", "page_idx": 0},
                  {"type": "equation", "latex": "beta", "page_idx": 1},
                  {"type": "table", "table_body": "gamma", "page_idx": 1}]
        self.catalog(md="abcdef\nsecond\nthird", blocks=blocks, inplace=True)
        page = self.run_cmd("read", EID, "--page", "2", "--limit", "1")
        self.assertEqual(page["items"][0]["block"], 1)
        self.assertEqual(page["items"][0]["mapped_pdf_page"], 11)
        self.assertEqual(page["items"][0]["mapped_print_page"], 4)
        self.assertIn("not verified", page["items"][0]["page_mapping"])
        follow = self.run_cmd("read", "--resume", page["resume"])
        self.assertEqual([item["text"] for item in follow["items"]], ["gamma"])
        self.assertIsNone(follow["resume"])
        lines = self.run_cmd("read", "paper", "--lines", "1:2", "--max-chars", "3")
        self.assertEqual(lines["items"][0]["text"], "abc")
        follow = self.run_cmd("read", "--resume", lines["resume"])
        self.assertEqual([item["text"] for item in follow["items"]], ["def", "second"])
        zero = self.run_cmd("read", EID, "--locator", '{"content_list_index0":0}')
        self.assertEqual(zero["items"][0]["parsed_page"], 1)
        with self.assertRaises(ValueError):
            self.run_cmd("read", EID, "--block", "3")

    def test_native_python_locator_preserves_whitespace(self):
        code = "    if ready:\n\t\treturn 42  "
        self.catalog(fmt="py", blocks=[{"locator": "line 2", "text": code}])
        full = self.run_cmd("read", EID, "--locator", "line 2")
        self.assertEqual(full["items"][0]["text"], code)
        part = self.run_cmd("read", EID, "--locator", "line 2", "--max-chars", "3")
        rest = self.run_cmd("read", "--resume", part["resume"])
        self.assertEqual(part["items"][0]["text"], "   ")
        self.assertEqual(part["items"][0]["text"] + rest["items"][0]["text"], code)

    def test_native_and_legacy_bounds(self):
        self.catalog(fmt="xlsx", blocks=[{"locator": "sheet 'Data'!A2 (visible)", "text": "27"},
                                         {"locator": {"sheet": "Data", "cell": "B2"}, "text": "34"}])
        for locator, text in [("sheet 'Data'!A2 (visible)", "27"), ('{"cell":"B2"}', "34")]:
            result = self.run_cmd("read", EID, "--locator", locator)
            self.assertEqual(result["items"][0]["text"], text)
        self.assertEqual(self.run_cmd("search", "34")["results"][0]["hits"][0]["location"]["block"], 1)
        self.write(self.lib / "notes" / "old.md", "first\nsecond")
        token = self.run_cmd("read", "notes/old.md", "--limit", "1")["resume"]
        self.write(self.lib / "notes" / "old.md", "changed")
        with self.assertRaisesRegex(ValueError, "source changed"):
            self.run_cmd("read", "--resume", token)
        for path in ("notes/../library.json", "notes/../../outside.md", "notes//old.md"):
            with self.assertRaises(ValueError):
                self.run_cmd("read", path)


if __name__ == "__main__":
    unittest.main()
