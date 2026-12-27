import json
import tempfile
import unittest
import xml.etree.ElementTree as etree
import zipfile
from pathlib import Path
from unittest.mock import patch

from formats import extract


RELS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


def relationships(*items):
    entries = [
        f'<Relationship Id="{key}" Type="{RELS}/{kind}" Target="{target}" {extra}/>'
        for key, kind, target, extra in items
    ]
    return "<Relationships>" + "".join(entries) + "</Relationships>"


class FormatsTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)

    def source(self, name, content):
        path = self.folder / name
        path.write_bytes(content.encode("utf-8") if isinstance(content, str) else content)
        return path

    def archive(self, extension, parts):
        path = self.folder / f"source.{extension}"
        with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for name, data in parts.items():
                archive.writestr(name, data)
        return path

    def test_markdown_and_latex_keep_source_positions(self):
        result = extract(self.source("source.MD", "# 第 1 节\n\n![x](https://example.invalid)\n~~~\n"))
        self.assertEqual(result["format"], "md")
        self.assertEqual(result["blocks"][1]["locator"], "line 3 (第 1 节)")
        self.assertTrue(result["markdown"].startswith("~~~~\n"))
        self.assertEqual(extract(self.source("source.tex", "\\section{Model}\nProof"))["blocks"][1],
                         {"locator": "line 2 (Model)", "text": "Proof"})
        code = extract(self.source("source.py", "raise AssertionError('must never run')"))
        self.assertEqual(code["blocks"][0]["locator"], "line 1")
        self.assertEqual(extract(self.source("source.bib", "@article{key,\n title={Title}}"))
                         ["blocks"][1]["locator"], "line 2 (key)")

    def test_jats_uses_xpath_like_location(self):
        path = self.source("article.xml",
                           '<article><body><sec id="s2"><title>Proof</title>'
                           '<p id="p3">Some <italic>verified</italic> evidence.</p>'
                           '<p>Additional evidence.</p></sec></body></article>')
        blocks = extract(path)["blocks"]
        self.assertEqual(blocks[1], {
            "text": "Some verified evidence.",
            "locator": "/article[1]/body[1]/sec[1]/p[1] id='p3'",
        })
        self.assertTrue(blocks[2]["locator"].endswith("/p[2]"))

    def test_html_source_line_anchor_ignores_active_content(self):
        path = self.source("source.html", '<script>secret</script>\n<p id="a">A <em>&amp; B</em></p>')
        self.assertEqual(extract(path)["blocks"], [
            {"text": "A & B", "locator": "line 2, column 11 #a"},
        ])
        with self.assertRaises(ValueError):
            extract(self.source("broken.html", "<![not-an-html-declaration]>"))

    def test_json_and_jsonl_use_pointer_and_physical_line(self):
        data = extract(self.source("values.json", '{"a/b~":["中文",null]}'))
        self.assertEqual(data["blocks"][0], {
            "text": '"中文"', "locator": "JSON Pointer '/a~1b~0/0'",
        })
        self.assertEqual(extract(self.source("values.jsonl", '1\n\n{"k":false}\n'))["blocks"][1],
                         {"text": "false", "locator": "line 3 JSON Pointer '/k'"})
        json.dumps(data, allow_nan=False)
        for value in ('{"a":1,"a":2}', '{"a":NaN}', "1e500"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                extract(self.source("bad.json", value))

    def test_csv_preserves_embedded_crlf_and_logical_records(self):
        path = self.source("rows.csv", b'name,value\r\n"A\r\nB",3\r\nC,\r\n')
        blocks = extract(path)["blocks"]
        self.assertEqual(blocks[2], {
            "text": "A\r\nB", "locator": "record 2, field 1, physical lines 2-3",
        })
        self.assertEqual(blocks[5], {"text": '""', "locator": "record 3, field 2, physical lines 4"})
        self.assertEqual(extract(self.source("rows.tsv", "a\tb"))["blocks"][1]["text"], "b")
        with self.assertRaises(ValueError):
            extract(self.source("bad.csv", '"unterminated'))

    def test_xlsx_coordinates_formula_cache_and_hidden_sheets(self):
        path = self.archive("xlsx", {
            "_rels/.rels": relationships(("r0", "officeDocument", "xl/workbook.xml", "")),
            "xl/workbook.xml": f'<workbook xmlns:r="{RELS}"><sheets>'
                               '<sheet name="Visible" r:id="r1"/>'
                               '<sheet name="Hidden" state="hidden" r:id="r2"/>'
                               '<sheet name="Very hidden" state="veryHidden" r:id="r3"/>'
                               '</sheets></workbook>',
            "xl/_rels/workbook.xml.rels": relationships(
                ("r1", "worksheet", "worksheets/sheet9.xml", ""),
                ("r2", "worksheet", "worksheets/sheet2.xml", ""),
                ("r3", "worksheet", "worksheets/sheet2.xml", ""),
                ("r4", "sharedStrings", "sharedStrings.xml", ""),
            ),
            "xl/sharedStrings.xml": "<sst><si><r><t>shared</t></r><r><t> text</t></r></si></sst>",
            "xl/worksheets/sheet9.xml": '<worksheet><sheetData><row r="3">'
                                        '<c r="B3"><f>ADD()</f><v/></c>'
                                        '<c r="C3"><f>1-1</f><v>0</v></c>'
                                        '<c r="D3" t="str"><f>""</f><v/></c>'
                                        '<c r="E3"><f t="shared" si="2"/></c>'
                                        '</row><row><c r="A7" t="s"><v>0</v></c></row>'
                                        '<row><c r="A8" t="inlineStr"><is><t>inline</t></is></c></row>'
                                        '</sheetData></worksheet>',
            "xl/worksheets/sheet2.xml": '<worksheet><sheetData><row r="1">'
                                        '<c r="A1" t="b"><v>1</v></c></row></sheetData></worksheet>',
        })
        result = extract(path)
        blocks = result["blocks"]
        self.assertEqual(blocks[0], {"text": "=ADD()\ncache missing",
                                     "locator": "sheet 'Visible'!B3 (visible)"})
        self.assertIn("cached value [n]: '0'", blocks[1]["text"])
        self.assertIn("cached value [str]: ''", blocks[2]["text"])
        self.assertIn("t=shared, si=2", blocks[3]["text"])
        self.assertEqual(blocks[4]["text"], "shared text")
        self.assertEqual(blocks[5]["text"], "inline")
        self.assertIn("!A1 (hidden)", blocks[6]["locator"])
        self.assertEqual([s["visibility"] for s in result["metadata"]["sheets"]],
                         ["visible", "hidden", "veryHidden"])

    def test_docx_heading_style_and_table_position(self):
        path = self.archive("docx", {
            "word/document.xml": '<w:document xmlns:w="urn:w"><w:body>'
                                 '<w:p><w:pPr><w:pStyle w:val="Custom"/></w:pPr>'
                                 '<w:r><w:t>Methods</w:t></w:r></w:p>'
                                 '<w:p><w:r><w:t>Model</w:t><w:tab/><w:t>description</w:t></w:r></w:p>'
                                 '<w:p><w:pPr><w:pStyle w:val="Title"/></w:pPr>'
                                 '<w:r><w:t>Study</w:t></w:r></w:p>'
                                 '<w:tbl><w:tr><w:tc><w:p><w:r><w:t>Cell</w:t></w:r></w:p>'
                                 '</w:tc></w:tr></w:tbl></w:body></w:document>',
            "word/styles.xml": '<w:styles xmlns:w="urn:w">'
                               '<w:style w:type="paragraph" w:styleId="Custom">'
                               '<w:basedOn w:val="Heading2"/></w:style></w:styles>',
            "word/_rels/document.xml.rels": relationships(("r1", "styles", "styles.xml", "")),
        })
        self.assertEqual(extract(path)["blocks"], [
            {"text": "Methods", "locator": "paragraph 1 (heading 2)"},
            {"text": "Model\tdescription", "locator": "paragraph 2"},
            {"text": "Study", "locator": "paragraph 3 (title)"},
            {"text": "Cell", "locator": "table 1, row 1, cell 1, paragraph 1"},
        ])

    def test_pptx_preserves_order_and_separates_speaker_notes(self):
        def slide(tag, shape, placeholder=""):
            return (f'<{tag}><cSld><spTree><sp><nvSpPr><cNvPr id="{shape}"/>'
                    f'{placeholder}</nvSpPr><txBody><p><r><t>Same text</t></r></p></txBody>'
                    f'</sp></spTree></cSld></{tag}>')

        path = self.archive("pptx", {
            "ppt/presentation.xml": f'<presentation xmlns:r="{RELS}"><sldIdLst>'
                                    '<sldId id="10" r:id="a"/><sldId id="11" r:id="b"/>'
                                    '</sldIdLst></presentation>',
            "ppt/_rels/presentation.xml.rels": relationships(
                ("a", "slide", "slides/slide8.xml", ""),
                ("b", "slide", "slides/slide1.xml", ""),
            ),
            "ppt/slides/slide8.xml": slide("sld", 7),
            "ppt/slides/slide1.xml": slide("sld", 8),
            "ppt/slides/_rels/slide8.xml.rels": relationships(
                ("a", "notesSlide", "../notesSlides/notesSlide4.xml", ""),
            ),
            "ppt/notesSlides/notesSlide4.xml": slide("notes", 3, '<nvPr><ph type="body"/></nvPr>'),
        })
        blocks = extract(path)["blocks"]
        self.assertEqual([b["text"] for b in blocks], ["Same text"] * 3)
        self.assertIn("slide 1 slide [ppt/slides/slide8.xml], shape 1 (id 7)", blocks[0]["locator"])
        self.assertIn("slide 1 notes [ppt/notesSlides/notesSlide4.xml]", blocks[1]["locator"])
        self.assertIn("slide 2 slide [ppt/slides/slide1.xml]", blocks[2]["locator"])

    def test_epub_preserves_spine_order_and_anchors(self):
        path = self.archive("epub", {
            "META-INF/container.xml": '<container><rootfiles><rootfile full-path="OPS/book.opf"/>'
                                      '</rootfiles></container>',
            "OPS/book.opf": '<package><manifest>'
                            '<item id="a" href="a.xhtml" media-type="application/xhtml+xml"/>'
                            '<item id="b" href="b.xhtml" media-type="application/xhtml+xml"/>'
                            '</manifest><spine><itemref idref="b"/><itemref idref="a"/></spine></package>',
            "OPS/a.xhtml": '<html><body><p id="p1">First file</p></body></html>',
            "OPS/b.xhtml": '<html><body><p id="p2">First chapter</p></body></html>',
        })
        blocks = extract(path)["blocks"]
        self.assertEqual(blocks[0]["text"], "First chapter")
        self.assertIn("spine 1 [OPS/b.xhtml]", blocks[0]["locator"])
        self.assertTrue(blocks[0]["locator"].endswith("#p2"))

    def test_image_metadata_is_not_ocr(self):
        header = bytes.fromhex("89504e470d0a1a0a0000000d4948445200000010000000080802000000")
        result = extract(self.source("figure.png", header))
        self.assertEqual(result["metadata"], {
            "extraction": "image metadata only", "ocr": False, "width": 16, "height": 8,
        })
        self.assertEqual(result["blocks"][0]["locator"], "original image header")
        with self.assertRaises(ValueError):
            extract(self.source("bad.png", b"\x89PNG"))

    def test_pmc_jats_ignores_only_the_allowed_public_declaration(self):
        prefix = '<?xml version="1.0" encoding="UTF-8"?>\n<!-- PMC export -->\n'
        public = ('-//NLM//DTD JATS (Z39.96) Journal Archiving and Interchange DTD '
                  'with OASIS Tables with MathML3 v1.3 20210610//EN')
        article = '<article><body><p id="p1">Research &amp; evidence.</p></body></article>'
        paths = ('JATS-archive-oasis-article1-3-mathml3.dtd',
                 'https://jats.nlm.nih.gov/archiving/1.3/JATS-archive-oasis-article1-3-mathml3.dtd')
        original_iterparse = etree.iterparse

        def parse_without_dtd(source, **kwargs):
            self.assertNotIn(b"DOCTYPE", source.getvalue())
            self.assertNotIn(b"nlm.nih.gov", source.getvalue())
            return original_iterparse(source, **kwargs)

        for dtd in paths:
            with self.subTest(dtd=dtd), patch("formats.ET.iterparse", side_effect=parse_without_dtd):
                declaration = f"<!DOCTYPE article PUBLIC\n'{public}'\n\"{dtd}\">\n"
                document = (prefix + declaration + article).encode("utf-8-sig")
                result = extract(self.source("pmc.nxml", document))
                self.assertEqual(result["blocks"], [
                    {"text": "Research & evidence.", "locator": "/article[1]/body[1]/p[1] id='p1'"},
                ])

    def test_jats_rejects_other_declarations_and_unsafe_paths(self):
        public = '-//NLM//DTD JATS (Z39.96) Journal Publishing DTD v1.3 20210610//EN'
        dtd = "JATS-journalpublishing1-3.dtd"
        head = f'<!DOCTYPE article PUBLIC "{public}" "{dtd}"'
        good = head + ">"
        article = "<article><p>Evidence</p></article>"
        self.assertEqual(extract(self.source("publishing.xml", good + article))
                         ["blocks"][0]["text"], "Evidence")
        for path in ("../" + dtd, "/" + dtd, "file:///" + dtd,
                     "https://example.invalid/" + dtd,
                     "https://jats.nlm.nih.gov/archiving/../" + dtd,
                     "https://jats.nlm.nih.gov/%2e%2e/" + dtd,
                     "https://jats.nlm.nih.gov@evil.invalid/" + dtd,
                     "https://jats.nlm.nih.gov/" + dtd + "?part=1", r"C:\temp\\" + dtd):
            with self.subTest(path=path), self.assertRaisesRegex(ValueError, "Unsafe XML"):
                extract(self.source("unsafe.nxml", good.replace(dtd, path) + article))
        for document in (good + good + article, head + " []>" + article,
                         head + ' [<!ENTITY e "unsafe">]>' + article,
                         f'<!DOCTYPE article SYSTEM "{dtd}">' + article,
                         good.replace(public, "-//UNKNOWN//DTD Article//EN") + article,
                         good + "<root/>", "<article>" + good + "</article>",
                         good + "<article>&fromDtd;</article>",
                         '<?xml version="1.0" encoding="ISO-8859-1"?>' + good + article):
            with self.subTest(document=document), self.assertRaises(ValueError):
                extract(self.source("unsafe.xml", document))
        for encoding in ("utf-16", "utf-16-be", "utf-32"):
            with self.subTest(encoding=encoding), self.assertRaises(ValueError):
                extract(self.source("unsafe.jats", (good + article).encode(encoding)))

    def test_epub_xhtml_doctype_is_scoped_and_keeps_source_line(self):
        parts = {
            "META-INF/container.xml": '<container><rootfiles><rootfile full-path="book.opf"/>'
                                      '</rootfiles></container>',
            "book.opf": '<package><manifest>'
                        '<item id="a" href="a.xhtml" media-type="application/xhtml+xml"/>'
                        '</manifest><spine><itemref idref="a"/></spine></package>',
        }
        xhtml = '<html xmlns="http://www.w3.org/1999/xhtml"><p id="p1">Text</p></html>'
        prolog = '<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE\nhtml>\n'
        parts["a.xhtml"] = prolog + xhtml
        blocks = extract(self.archive("epub", parts))["blocks"]
        self.assertEqual(blocks[0]["text"], "Text")
        self.assertIn("line 4,", blocks[0]["locator"])
        self.assertTrue(blocks[0]["locator"].endswith("#p1"))
        for declaration in ('<!DOCTYPE html SYSTEM "https://example.invalid/legacy.dtd">',
                            '<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.1//EN" "xhtml.dtd">',
                            "<!DOCTYPE html []>", '<!DOCTYPE html [<!ENTITY x "entity">]>',
                            "<!DOCTYPE html><!DOCTYPE html>", "<!DOCTYPE svg>"):
            with self.subTest(declaration=declaration), self.assertRaisesRegex(ValueError, "Unsafe XML"):
                parts["a.xhtml"] = declaration + xhtml
                extract(self.archive("epub", parts))
        with self.assertRaisesRegex(ValueError, "XML root"):
            parts["a.xhtml"] = "<!DOCTYPE html><article/>"
            extract(self.archive("epub", parts))
        with self.assertRaisesRegex(ValueError, "Unsafe XML"):
            parts["a.xhtml"] = prolog + xhtml
            parts["book.opf"] = "<!DOCTYPE html>" + parts["book.opf"]
            extract(self.archive("epub", parts))


    def test_unsafe_xml_and_archives_rejected(self):
        xml = '<!DOCTYPE x [<!ENTITY y SYSTEM "file:///secret">]><x>&y;</x>'
        for encoding in ("utf-8", "utf-16", "utf-16-be"):
            with self.subTest(encoding=encoding), self.assertRaisesRegex(ValueError, "Unsafe XML"):
                extract(self.source("unsafe.xml", xml.encode(encoding)))
        path = self.archive("docx", {"word/document.xml": xml, "../escape.xml": "<x/>"})
        with self.assertRaisesRegex(ValueError, "Unsafe ZIP member name"):
            extract(path)
        path = self.archive("docx", {"word/document.xml": xml})
        with self.assertRaisesRegex(ValueError, "Unsafe XML"):
            extract(path)
        path = self.archive("docx", {"word/document.xml": "x" * (2 * 1024**2)})
        with self.assertRaisesRegex(ValueError, "expansion limits"):
            extract(path)
        path = self.archive("docx", {"word/document.xml": "<document><body/></document>"})
        with patch("formats.MAX_EXPANDED", 1), self.assertRaisesRegex(ValueError, "expanded-size"):
            extract(path)

    def test_external_office_document_relationship_rejected(self):
        path = self.archive("docx", {
            "_rels/.rels": relationships(("r1", "officeDocument",
                                         "https://example.invalid/document.xml",
                                         'TargetMode="External"')),
        })
        with self.assertRaisesRegex(ValueError, "external"):
            extract(path)


if __name__ == "__main__":
    unittest.main()
