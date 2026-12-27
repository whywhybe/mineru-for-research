"""Offline tests for evidence commands using an isolated catalog substitute."""

import argparse
import hashlib
import importlib.util
import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import ModuleType
from unittest.mock import patch


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.project = Path(temp.name)
        self.lib = self.project / "literature"
        self.lib.mkdir()
        self.catalog = self.lib / "library.json"
        self.parser = argparse.ArgumentParser()
        self.parser.set_defaults(project=self.project, cache_root=self.project / "missing-cache")
        self.db = {
            "schema": 1,
            "works": {
                "paper": {"title": "The Paper", "aliases": [], "entries": []},
                "other": {"title": "Other Paper", "aliases": [], "entries": []},
            },
            "entries": {}, "collections": {}, "evidence": [],
        }
        self.a = self.add_entry("a", original=True, in_place=True)
        self.b = self.add_entry("b", version="accepted")
        self.c = self.add_entry("c", role="supplement")
        self.d = self.add_entry("d", work="other")
        self.save(self.db)
        library = ModuleType("library")
        library.load_db = lambda lib: json.loads((lib / "library.json").read_text(encoding="utf-8"))
        library.mutate = self.mutate
        library.checked = self.checked
        library.safe = self.safe
        path = Path(__file__).with_name("evidence.py")
        spec = importlib.util.spec_from_file_location("_evidence_under_test", path)
        module = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, {"library": library}):
            spec.loader.exec_module(module)
        module.add_commands(self.parser.add_subparsers(required=True))
        self.library = library

    def save(self, db):
        self.catalog.write_text(json.dumps(db), encoding="utf-8")

    def mutate(self, project, callback):
        lib = project / "literature"
        db = self.library.load_db(lib)
        result = callback(lib, db)
        self.save(db)
        return result

    @staticmethod
    def safe(root, relative):
        path = (root / relative).resolve()
        if not path.is_relative_to(root.resolve()):
            raise ValueError("path escapes scope")
        return path

    def checked(self, lib, entry, relative):
        root = self.safe(lib, entry.get("in_place", entry["dir"]))
        path = self.safe(root, relative)
        if hashlib.sha256(path.read_bytes()).hexdigest() != entry["files"][relative]:
            raise ValueError("file hash mismatch")
        return path

    def add_entry(self, digit, *, work="paper", role="main", version="published",
                  revision=1, original=False, in_place=False):
        entry_id = "e-" + digit * 24
        relative = f"works/{work}/{role}/{version}/r{revision}"
        physical = f"old/{digit}" if in_place else relative
        folder = self.lib / physical
        folder.mkdir(parents=True, exist_ok=True)
        document = b"%PDF-fixture"
        files = {"full.md": b"a\nb\nc\n",
                 "test_content_list.json": b'[{"page_idx": 2}, {"page_idx": 5}]'}
        if original:
            files["source.pdf"] = document
        for name, data in files.items():
            (folder / name).write_bytes(data)
        entry = {
            "work": work, "role": role, "version": version, "revision": revision,
            "format": "pdf", "mode": "reading", "cache_id": None,
            "sha256": hashlib.sha256(document).hexdigest(),
            "dir": relative, "markdown": "full.md", "blocks": "test_content_list.json",
            "files": {name: hashlib.sha256(data).hexdigest() for name, data in files.items()},
            "page_map": {"pdf_start": 150, "print_start": 200},
        }
        if in_place:
            entry["in_place"] = physical
        if original:
            entry["original"] = "source.pdf"
        self.db["entries"][entry_id] = entry
        self.db["works"][work]["entries"].append(entry_id)
        return entry_id

    def run_command(self, *argv):
        args = self.parser.parse_args(argv)
        result = args.handler(args)
        json.dumps(result, ensure_ascii=False)
        return result

    def record(self, entry=None, *options, question="Which result?"):
        return self.run_command("record", entry or self.a, "--question", question,
                                "--finding", "A scoped result", *options)

    def test_aliases_collections_and_frozen_snapshot(self):
        self.run_command("alias", "paper", "P")
        self.assertFalse(self.run_command("alias", "paper", " p ")["changed"])
        self.run_command("collection", "set", "comparison", "P", "other", "paper")
        self.assertEqual(self.run_command("collection", "show", "comparison")["members"],
                         ["paper", "other"])
        old = self.record(self.a, "--collection", "comparison")["record"]
        self.run_command("collection", "set", "comparison", "paper")
        new = self.record(self.a, "--collection", "comparison")["record"]
        self.run_command("collection", "remove", "comparison")
        self.assertEqual(self.run_command("collection", "list"), {"collections": {}})
        found = self.run_command("history", "--work", "P")["results"]
        self.assertEqual([item["record"]["collection"]["members"] for item in found],
                         [["paper"], ["paper", "other"]])
        self.assertNotEqual(old["collection"]["sha256"], new["collection"]["sha256"])
        canonical = b'{"members":["paper","other"],"name":"comparison"}'
        self.assertEqual(old["collection"]["sha256"], hashlib.sha256(canonical).hexdigest())
        self.run_command("alias", "other", "P")
        with self.assertRaisesRegex(ValueError, "Ambiguous work"):
            self.run_command("history", "--work", "P")
        self.run_command("alias", "other", "p", "--remove")
        self.assertEqual(len(self.run_command("history", "--work", "P")["results"]), 2)

    def test_location_bounds_in_place_and_no_implied_verification(self):
        result = self.record(self.a, "--line", "3", "--line", "1:2", "--block", "0",
                             "--block", "1", "--original-location", "Appendix B")["record"]
        self.assertEqual(result["anchors"]["lines"]["ranges_1based_inclusive"], [[1, 2], [3, 3]])
        self.assertEqual(result["anchors"]["blocks"]["items"],
                         [{"index0": 0, "parse_page_idx0": 2},
                          {"index0": 1, "parse_page_idx0": 5}])
        self.assertEqual(result["original"], {"location": "Appendix B", "verified": None})
        self.assertIsNone(result["scope"])
        self.assertEqual(list(result["checks"].values()), [None, None, None])
        for option in (("--line", "0"), ("--line", "3:2"), ("--line", "4"),
                       ("--block", "-1"), ("--block", "2"),
                       ("--line-file", "../private", "--line", "1")):
            with self.subTest(option=option), self.assertRaises(ValueError):
                self.record(self.a, *option)
        self.assertEqual(len(self.library.load_db(self.lib)["evidence"]), 1)

    def test_explicit_original_verification_and_missing_or_wrong_original(self):
        for options in (("--original-page", "3"), ("--verify-original",),
                        ("--verify-original", "--original-page", "0")):
            with self.subTest(options=options), self.assertRaises(ValueError):
                self.record(self.a, *options)
        with self.assertRaisesRegex(ValueError, "unavailable"):
            self.record(self.b, "--verify-original", "--original-page", "3")
        verified = self.record(self.a, "--verify-original", "--original-page", "3",
                               "--printed-page", "iv", "--proof-rechecked")["record"]
        self.assertTrue(verified["original"]["verified"])
        self.assertEqual(verified["original"]["physical_pages_1based"], [3])
        self.assertEqual(verified["original"]["printed_pages"], ["iv"])
        self.assertTrue(verified["checks"]["proof_rechecked"])
        self.assertIsNone(verified["checks"]["user_read"])
        (self.lib / "old/a/source.pdf").write_bytes(b"changed")
        history = self.run_command("history", "--entry", self.a, "--pending")["results"]
        self.assertEqual(history[0]["warnings"],
                         [{"type": "file-unavailable-or-invalid", "file": "source.pdf"}])
        self.assertTrue(history[0]["record"]["original"]["verified"])
        self.db = self.library.load_db(self.lib)
        self.db["entries"][self.a]["files"]["source.pdf"] = hashlib.sha256(b"changed").hexdigest()
        self.save(self.db)
        with self.assertRaisesRegex(ValueError, "source SHA-256"):
            self.record(self.a, "--verify-original", "--original-page", "3")

    def test_replacement_is_question_specific_idempotent_and_resumable(self):
        old = self.record(self.a, "--pending", "Check appendix")["record"]
        fresh = self.record(self.b, "--supersedes", old["id"], "--scope", "Sections 2 and 3",
                            "--next", "Appendix B", "--pending", "Check appendix")
        duplicate = self.record(self.b, "--supersedes", old["id"], "--scope", "Sections 2 and 3",
                                "--next", "Appendix B", "--pending", "Check appendix",
                                question="  WHICH   result? ")
        self.assertFalse(duplicate["created"])
        self.assertEqual(duplicate["record"], fresh["record"])
        for problem in ("Different question", "Which result?"):
            with self.subTest(question=problem), self.assertRaises(ValueError):
                self.record(self.c, "--supersedes", old["id"], question=problem)
        self.record(self.c, question="Different question")
        found = self.run_command("history", "--question", "which result?", "--pending")
        self.assertEqual(len(found["results"]), 1)
        self.assertEqual(found["resume"]["entry"], self.b)
        self.assertEqual(found["resume"]["next"], "Appendix B")
        all_results = self.run_command("history", "--work", "paper", "--all")["results"]
        self.assertEqual(len(all_results), 3)
        self.assertEqual(all_results[-1]["superseded_by"], fresh["record"]["id"])

    def test_revisions_versions_and_invalidated_hash_remain_separate(self):
        old = self.record(self.a, "--line", "1")["record"]
        self.record(self.b)
        self.record(self.c)
        self.db = self.library.load_db(self.lib)
        newer = self.add_entry("e", revision=2)
        version = self.add_entry("f", version="updated")
        self.add_entry("1", role="supplement", revision=2)
        self.save(self.db)
        (self.lib / "old/a/full.md").unlink()
        result = self.run_command("history", "--entry", self.a, "--pending")["results"][0]
        self.assertEqual(result["record"], old)
        self.assertEqual(result["warnings"], [
            {"type": "file-unavailable-or-invalid", "file": "full.md"},
            {"type": "newer-revision", "entry": newer, "revision": 2},
            {"type": "additional-version", "entry": version, "version": "updated"},
        ])
        self.db["entries"][self.a]["files"]["full.md"] = "f" * 64
        self.save(self.db)
        changed = self.run_command("history", "--entry", self.a)["results"][0]
        self.assertEqual(changed["warnings"][0]["type"], "catalog-file-hash-changed")
        del self.db["entries"][self.a]
        self.save(self.db)
        missing = self.run_command("history", "--entry", self.a)["results"][0]
        self.assertEqual(missing["warnings"], [{"type": "entry-unavailable"}])

    def test_no_note_writes_no_unscoped_history_and_pending_only_record(self):
        folder = self.lib / "notes"
        folder.mkdir()
        (folder / "manual.md").write_bytes(b"handwritten note")
        with self.assertRaises(ValueError):
            self.run_command("history")
        with self.assertRaises(ValueError):
            self.record(self.a, "--note", "notes/../library.json")
        record = self.run_command("record", self.a, "--question", "Still open?",
                                  "--pending", "Missing original", "--note", "notes/manual.md")
        self.assertEqual(record["record"]["finding"], "")
        self.assertEqual((folder / "manual.md").read_bytes(), b"handwritten note")
        self.assertEqual(
            self.run_command("history", "--entry", self.a, "--pending")["resume"]["pending"],
            ["Missing original"],
        )
        self.assertFalse((self.project / "missing-cache").exists())


if __name__ == "__main__":
    unittest.main()
