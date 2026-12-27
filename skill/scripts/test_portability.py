"""Offline portability regression tests. No installed project library is needed."""

import argparse
import hashlib
import json
import shutil
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

import portability


ENTRY = "e-" + "a" * 24
OTHER = "e-" + "b" * 24


def hash_bytes(content):
    return hashlib.sha256(content).hexdigest()


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


def safe(lib, rel):
    path = lib / rel
    if not path.resolve().is_relative_to(lib.resolve()):
        raise ValueError("Path outside library")
    return path


def checked(lib, entry, rel):
    base = entry.get("in_place", {}).get(rel)
    path = safe(lib.parent, base) if base else safe(safe(lib, entry["dir"]), rel)
    if not path.is_file() or hash_bytes(path.read_bytes()) != entry["files"][rel]:
        raise ValueError("Catalog hash check failed")
    return path


def mutate(project, callback):
    lib = project / "literature"
    path = lib / "library.json"
    db = read(path)
    result = callback(lib, db)
    write(path, db)
    return result


class PortabilityTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.project = self.base / "source"
        self.lib = self.project / "literature"
        self.payload = self.lib / "works/paper/main/r1"
        self.destination = self.base / "export"
        self.make_file("full.md", b"![Figure](images/plot.png)\n[DOI](https://doi.org/10.1234/abc)\n")
        self.make_file("paper_content_list.json", b'[{"type":"image","img_path":"images/plot.png"}]')
        self.make_file("images/plot.png", b"fixture image")
        self.make_file("author private manuscript.pdf", b"fixture PDF")
        self.make_file("diagnostics.json", b'{"api_key":"fixture-secret"}')
        self.make_file("source.json", b'{"cache_root":"C:/Users/PRIVATE/cache"}')
        files = {
            p.relative_to(self.payload).as_posix(): hash_bytes(p.read_bytes())
            for p in self.payload.rglob("*") if p.is_file() and p.name != "source.json"
        }
        self.entry = {
            "work": "paper", "role": "main", "version": "published", "revision": 1,
            "format": "pdf", "mode": "archive", "cache_id": "fixture-private-cache",
            "sha256": files["author private manuscript.pdf"], "dir": "works/paper/main/r1",
            "files": files, "markdown": "full.md", "blocks": "paper_content_list.json",
            "original": "author private manuscript.pdf",
            "signed": "https://example.com/a?X-Amz-Signature=PRIVATE",
            "page_map": {"pdf_start": 1, "print_start": 11, "comment": "PRIVATE"},
        }
        self.db = {
            "schema": 1,
            "works": {
                "paper": {"title": "Paper", "aliases": ["cite", "C:/Users/PRIVATE/a", "doi:10.1234/abc"], "entries": [ENTRY]},
                "other": {"title": "Other", "aliases": [], "entries": [OTHER]},
            },
            "entries": {ENTRY: self.entry, OTHER: {
                **self.entry, "work": "other", "mode": "reference", "dir": "works/other/main/r1",
                "files": {}, "markdown": None, "blocks": None, "original": None,
            }},
            "collections": {"set": ["paper", "other"], "C:/Users/PRIVATE/a": ["paper"]},
            "evidence": [{"path": "/home/PRIVATE/notes"}],
            "token": "PRIVATE",
        }
        self.save()
        module = types.ModuleType("library")
        module.load_db = lambda lib: read(lib / "library.json")
        module.checked = checked
        module.safe = safe
        module.mutate = mutate
        replacements = patch.dict(sys.modules, {"library": module})
        replacements.start()
        self.addCleanup(replacements.stop)
        self.parser = argparse.ArgumentParser()
        self.parser.add_argument("--project", type=Path, required=True)
        self.parser.add_argument("--cache-root", type=Path)
        portability.add_commands(self.parser.add_subparsers(required=True))

    def make_file(self, rel, content):
        path = self.payload / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)

    def save(self):
        write(self.lib / "library.json", self.db)

    def run_command(self, *argv, project=None):
        args = self.parser.parse_args(["--project", str(project or self.project), *map(str, argv)])
        return args.handler(args)

    def exported_entry(self):
        lib = self.destination / "literature"
        entry = read(lib / "library.json")["entries"][ENTRY]
        return entry, lib / entry["dir"]

    def evidence_record(self, *, changes=None, entry_id=ENTRY):
        entry = self.db["entries"][entry_id]
        source = {key: entry[key] for key in
                  ("work", "role", "version", "revision", "format", "sha256", "cache_id")}
        snapshot = {"name": "set", "members": [source["work"]]}
        digest = lambda value: hash_bytes(json.dumps(
            value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode("utf-8"))
        snapshot["sha256"] = digest(snapshot)
        payload = {
            "entry": entry_id, "source": source, "question": "What was observed?",
            "finding": "Result checked against the supplied material.", "kind": "reading",
            "scope": "First page only.", "pending": ["Check the second figure."],
            "next": "Figure 2", "original": {"location": None, "verified": None},
            "anchors": {"lines": {"file": "full.md", "sha256": entry["files"].get("full.md"),
                                  "ranges_1based_inclusive": [[1, 1]]}},
            "checks": {"proof_rechecked": None, "experiment_reproduced": None, "user_read": True},
            "note": None, "collection": snapshot, "supersedes": None,
        }
        payload.update(changes or {})
        identity = {**payload, "question": " ".join(payload["question"].split()).casefold()}
        return {**payload, "id": "ev-" + digest(identity)[:24],
                "created_at": "2026-12-27T10:45:58+00:00", "known_entries": [entry_id]}

    def set_original(self, rel, *, fmt, original_format=None):
        (self.payload / self.entry["original"]).unlink()
        self.entry["files"].pop(self.entry["original"])
        self.make_file(rel, b"independently supplied original")
        sha = hash_bytes(b"independently supplied original")
        self.entry.update(original=rel, sha256=sha, format=fmt, cache_id=None)
        self.entry["files"][rel] = sha
        if original_format is not None:
            self.entry["original_format"] = original_format

    def original_evidence(self):
        return {
            "location": "Rows 2 to 4", "verified": True, "file": self.entry["original"],
            "sha256": self.entry["sha256"], "physical_pages_1based": [], "printed_pages": [],
        }

    def test_portable_code_provenance_and_nonexecutable_originals(self):
        self.set_original("original.bin", fmt="py", original_format="py")
        self.entry["code"] = {
            "commit": "f00ab12", "path": "tests/check.py", "sha256": self.entry["sha256"],
            "commit_verified": False, "repository": "https://example.com/code?token=PRIVATE",
        }
        self.save()
        default_dest = self.base / "default"
        self.run_command("export", default_dest, "--work", "paper")
        self.assertNotIn("code", read(default_dest / "literature/library.json")["entries"][ENTRY])
        reading_dest = self.base / "reading"
        self.run_command("export", reading_dest, "--work", "paper", "--portable")
        reading_entry = read(reading_dest / "literature/library.json")["entries"][ENTRY]
        self.assertEqual(reading_entry["original_format"], "py")
        self.assertNotIn("original", reading_entry)
        self.run_command("export", self.destination, "--work", "paper", "--portable", "--originals")
        entry, folder = self.exported_entry()
        self.assertEqual(entry["code"], {
            key: self.entry["code"][key] for key in ("commit", "path", "sha256", "commit_verified")
        })
        self.assertEqual(entry["original"], "original.bin")
        self.assertEqual(entry["original_format"], "py")
        self.assertEqual(entry["format"], "py")
        self.assertTrue((folder / "original.bin").is_file())
        self.assertFalse(list(folder.glob("*.py")))
        self.assertEqual(read(folder / "source.json"), entry)
        for index, code_path in enumerate(("C:/private/check.py", "/private/check.py", "../check.py")):
            with self.subTest(code_path=code_path):
                self.entry["code"]["path"] = code_path
                self.save()
                dest = self.base / f"code-{index}"
                self.run_command("export", dest, "--work", "paper", "--portable", "--originals")
                exported = read(dest / "literature/library.json")["entries"][ENTRY]
                self.assertNotIn("code", exported)
                self.assertEqual(exported["original"], "original.bin")

    def test_evidence_exact_round_trip_and_cache_identity(self):
        self.entry["cache_id"] = self.entry["sha256"] + "-" + "1" * 16
        prior = self.evidence_record()
        latest = self.evidence_record(changes={
            "finding": "A second reading narrowed the finding.", "supersedes": prior["id"],
        })
        unrelated = self.evidence_record(entry_id=OTHER)
        self.db["evidence"] = [prior, latest, unrelated]
        self.db["collections"]["set"] = ["paper", "other"]
        self.save()
        self.run_command("export", self.destination, "--work", "paper", "--portable", "--with-evidence")
        backup = self.base / "reader-project"
        shutil.copytree(self.destination, backup)
        shutil.rmtree(self.project)
        result = self.run_command("verify", project=backup)
        catalog = read(backup / "literature/library.json")
        self.assertEqual(result["evidence"], 2)
        self.assertEqual(catalog["evidence"], [prior, latest])
        self.assertEqual(catalog["entries"][ENTRY]["cache_id"], self.entry["cache_id"])
        self.assertEqual(catalog["collections"]["set"], ["paper"])

    def test_evidence_requires_portable_and_verified_original(self):
        self.set_original("original.csv", fmt="csv")
        record = self.evidence_record(changes={"original": self.original_evidence()})
        self.db["evidence"] = [record]
        self.save()
        with self.assertRaisesRegex(ValueError, "requires --portable"):
            self.run_command("export", self.destination, "--work", "paper", "--with-evidence")
        with self.assertRaisesRegex(ValueError, "verified original"):
            self.run_command("export", self.destination, "--work", "paper", "--portable", "--with-evidence")
        self.assertFalse(self.destination.exists())
        self.run_command(
            "export", self.destination, "--work", "paper", "--portable", "--with-evidence", "--originals"
        )
        self.assertEqual(self.run_command("verify", project=self.destination)["evidence"], 1)
        self.assertEqual(read(self.destination / "literature/library.json")["evidence"], [record])

    def test_legacy_script_or_web_original_cannot_keep_an_executable_locator(self):
        for original in ("original.py", "original.html"):
            with self.subTest(original=original):
                self.set_original(original, fmt=original.split(".")[-1])
                original_ref = self.original_evidence()
                self.db["evidence"] = [self.evidence_record(changes={"original": original_ref})]
                self.save()
                with self.assertRaisesRegex(ValueError, "verified original"):
                    self.run_command(
                        "export", self.destination, "--work", "paper", "--portable", "--with-evidence", "--originals"
                    )
                self.assertFalse(self.destination.exists())
        self.set_original("original.bin", fmt="html", original_format="html")
        record = self.evidence_record(changes={"original": self.original_evidence()})
        self.db["evidence"] = [record]
        self.save()
        self.run_command(
            "export", self.destination, "--work", "paper", "--portable", "--with-evidence", "--originals"
        )
        self.assertEqual(self.run_command("verify", project=self.destination)["evidence"], 1)
        entry, folder = self.exported_entry()
        self.assertEqual(entry["original"], "original.bin")
        self.assertEqual(entry["original_format"], "html")
        self.assertFalse(list(folder.glob("*.html")))

    def test_sensitive_or_unmigratable_evidence_fails_closed(self):
        self.entry["cache_id"] = None
        cross_scope = {"name": "set", "members": ["paper", "other"], "sha256": "unused"}
        cases = (
            ({"finding": "Saved to /opt/PRIVATE/model.csv."}, "sensitive"),
            ({"pending": ["Copy from C:/PRIVATE/file."]}, "sensitive"),
            ({"next": "Reach https://example.org/?sig=PRIVATE."}, "sensitive"),
            ({"scope": "token: PRIVATE"}, "sensitive"),
            ({"finding": f"See evidence for {OTHER}."}, "outside the selected works"),
            ({"collection": cross_scope}, "snapshot extends beyond"),
            ({"anchors": {"lines": {"file": "full.md", "sha256": "f" * 64}}}, "original hash"),
            ({"note": "notes/review.md"}, "linked notes"),
        )
        for changes, reason in cases:
            with self.subTest(changes=changes):
                self.db["evidence"] = [self.evidence_record(changes=changes)]
                self.save()
                with self.assertRaisesRegex(ValueError, reason):
                    self.run_command("export", self.destination, "--work", "paper", "--portable", "--with-evidence")
                self.assertFalse(self.destination.exists())
        # The same private record remains strictly local with ordinary --portable.
        self.run_command("export", self.destination, "--work", "paper", "--portable")
        self.assertEqual(read(self.destination / "literature/library.json")["evidence"], [])

    def test_cross_scope_successor_and_damaged_evidence_material_are_errors(self):
        self.entry["cache_id"] = None
        original = self.evidence_record()
        successor = self.evidence_record(entry_id=OTHER, changes={"supersedes": original["id"]})
        self.db["evidence"] = [original, successor]
        self.save()
        export = ("export", self.destination, "--work", "paper", "--portable", "--with-evidence")
        with self.assertRaisesRegex(ValueError, "history crosses"):
            self.run_command(*export)
        self.db["evidence"] = [original]
        self.save()
        self.make_file("full.md", b"changed")
        with self.assertRaisesRegex(ValueError, "checked reading material is unavailable"):
            self.run_command(*export)
        self.assertFalse(self.destination.exists())

    def test_default_export_selected_work_and_privacy(self):
        output = self.run_command("export", self.destination, "--work", "paper")
        self.assertEqual(len(output["missing"]), 2)
        catalog = read(self.destination / "literature/library.json")
        self.assertEqual(list(catalog["works"]), ["paper"])
        self.assertEqual(catalog["collections"], {"set": ["paper"]})
        self.assertEqual(catalog["evidence"], [])
        entry, folder = self.exported_entry()
        self.assertEqual(entry["mode"], "reference")
        self.assertIsNone(entry["cache_id"])
        self.assertEqual(read(folder / "source.json"), entry)
        self.assertEqual(entry["page_map"], {"pdf_start": 1, "print_start": 11})
        for file in self.destination.rglob("*.json"):
            text = file.read_text(encoding="utf-8")
            for secret in ("PRIVATE", "fixture-private", "diagnostics", "manuscript", "signed"):
                self.assertNotIn(secret, text)
        self.assertTrue(self.run_command("verify", project=self.destination)["verified"])
        with self.assertRaisesRegex(ValueError, "already exists"):
            self.run_command("export", self.destination)

    def test_portable_round_trip_and_in_place_material(self):
        image = self.project / "older" / "plot.png"
        image.parent.mkdir()
        image.write_bytes((self.payload / "images/plot.png").read_bytes())
        (self.payload / "images/plot.png").unlink()
        self.entry["in_place"] = {"images/plot.png": "older/plot.png"}
        self.save()
        self.run_command("export", self.destination, "--work", "paper", "--portable", "--originals")
        entry, folder = self.exported_entry()
        self.assertEqual(entry["mode"], "archive")
        self.assertNotIn("in_place", entry)
        self.assertEqual(entry["original"], "original.pdf")
        self.assertEqual((folder / "images/plot.png").read_bytes(), b"fixture image")
        self.assertEqual(set(entry["files"]), {"full.md", "paper_content_list.json", "images/plot.png", "original.pdf"})
        moved = self.base / "moved"
        shutil.copytree(self.destination, moved)
        shutil.rmtree(self.destination)
        shutil.rmtree(self.project)
        self.assertEqual(self.run_command("verify", project=moved)["files"], 4)
        (moved / "literature" / entry["dir"] / "images/plot.png").write_bytes(b"damaged")
        with self.assertRaisesRegex(ValueError, "hash check failed"):
            self.run_command("verify", project=moved)

    def test_originals_can_be_selected_without_reading_files(self):
        self.run_command("export", self.destination, "--work", "paper", "--originals")
        entry, _ = self.exported_entry()
        self.assertEqual(entry["files"], {"original.pdf": self.entry["sha256"]})
        self.assertIsNone(entry["markdown"])
        self.assertTrue(self.run_command("verify", project=self.destination)["verified"])

    def test_damaged_source_is_reported_and_not_copied(self):
        self.make_file("images/plot.png", b"wrong hash")
        result = self.run_command("export", self.destination, "--work", "paper", "--portable", "--originals")
        self.assertIn({"entry": ENTRY, "material": "reading", "status": "unavailable-or-unsafe"}, result["missing"])
        entry, _ = self.exported_entry()
        self.assertEqual(set(entry["files"]), {"original.pdf"})
        self.assertEqual(self.run_command("verify", project=self.destination)["files"], 1)

    def test_unsafe_reading_paths_and_signed_urls_are_omitted(self):
        for index, content in enumerate((
            b'![secret](../private.png)',
            b'![not an image](diagnostics.json)',
            b'<img src="images/%2e%2e/private.png">',
            b'![plot](images/plot.png)\n[signed](https://example.com/p?X-Amz-Signature=PRIVATE)',
            b'![plot](images/plot.png)\n[local](file:///Users/PRIVATE/p)',
        )):
            with self.subTest(content=content):
                self.make_file("full.md", content)
                self.entry["files"]["full.md"] = hash_bytes(content)
                self.save()
                dest = self.base / f"unsafe-{index}"
                result = self.run_command("export", dest, "--work", "paper", "--portable")
                self.assertEqual(result["missing"][0]["status"], "unavailable-or-unsafe")
                self.assertEqual(self.run_command("verify", project=dest)["files"], 0)

    def test_unlisted_file_and_modified_catalog_fail_verification(self):
        self.run_command("export", self.destination, "--work", "paper", "--portable")
        _, folder = self.exported_entry()
        extra = folder / "extra.txt"
        extra.touch()
        with self.assertRaisesRegex(ValueError, "Files on disk"):
            self.run_command("verify", project=self.destination)
        extra.unlink()
        catalog = self.destination / "literature/library.json"
        catalog.write_bytes(catalog.read_bytes() + b"\n")
        with self.assertRaisesRegex(ValueError, "catalog hash"):
            self.run_command("verify", project=self.destination)

    def test_disallows_export_into_source_literature(self):
        with self.assertRaisesRegex(ValueError, "outside the source"):
            self.run_command("export", self.lib / "output")

    def test_import_native_zotero_by_key_and_preserve_information(self):
        self.db["works"]["paper"]["zotero"] = {
            "ITEM0001": {"bibliography": {"title": "Manual title"}, "attachments": ["OLD00001"], "local": "existing"}
        }
        self.save()
        zotero = self.base / "zotero.json"
        write(zotero, {"items": [
            {"key": "ITEM0001", "data": {
                "itemType": "journalArticle", "title": "Zotero title", "DOI": "10.1234/ABC",
                "url": "https://example.com/p?token=PRIVATE", "notes": ["PRIVATE"],
                "attachments": [{"key": "NEST0001", "path": "C:/Users/PRIVATE/author.pdf"}],
            }},
            {"key": "ATT00001", "data": {"itemType": "attachment", "parentItem": "ITEM0001", "path": "/home/PRIVATE/author.pdf"}},
        ]})
        before = zotero.read_bytes()
        output = self.run_command("zotero", zotero, "--key", "ITEM0001", "--work", "paper")
        self.assertEqual(output["attachments"], ["ATT00001", "NEST0001"])
        self.assertEqual(zotero.read_bytes(), before)
        work = read(self.lib / "library.json")["works"]["paper"]
        link = work["zotero"]["ITEM0001"]
        self.assertEqual(work["title"], "Paper")
        self.assertEqual(link["bibliography"]["title"], "Manual title")
        self.assertEqual(link["attachments"], ["OLD00001", "ATT00001", "NEST0001"])
        self.assertEqual(link["local"], "existing")
        self.assertNotIn("PRIVATE", json.dumps(work).replace("C:/Users/PRIVATE/a", ""))
        self.run_command("export", self.destination, "--work", "paper")
        exported = read(self.destination / "literature/library.json")["works"]["paper"]
        self.assertNotIn("local", exported["zotero"]["ITEM0001"])

    def test_import_csl_by_doi_and_reject_ambiguity(self):
        csl = self.base / "csl.json"
        item = {"type": "article-journal", "DOI": "https://doi.org/10.1234/ABC", "title": "CSL"}
        write(csl, [item])
        selection = ("zotero", csl, "--doi", "doi:10.1234/abc")
        self.assertEqual(self.run_command(*selection)["work"], "paper")
        self.run_command("export", self.destination, "--work", "paper")
        exported = read(self.destination / "literature/library.json")["works"]["paper"]
        self.assertIn("doi:10.1234/abc", exported["zotero"])
        write(csl, [item, item])
        with self.assertRaisesRegex(ValueError, "exactly one bibliographic"):
            self.run_command(*selection)
        write(csl, [item])
        self.db["works"]["other"]["doi"] = "10.1234/abc"
        self.save()
        with self.assertRaisesRegex(ValueError, "exactly one catalog"):
            self.run_command(*selection)
        with self.assertRaisesRegex(ValueError, "also matches another"):
            self.run_command(*selection, "--work", "paper")


if __name__ == "__main__":
    unittest.main()
