"""Preview limits and original-content handling using in-memory documents."""

import io
import sys
import unittest
import zipfile
from test_board import SCRIPT

sys.path.insert(0, str(SCRIPT.parent))
import preview  # noqa: E402


def packed(parts):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, value in parts.items():
            archive.writestr(name, value)
    return buf.getvalue()


class PreviewTest(unittest.TestCase):
    def test_preview_limits_and_unsupported(self):
        result = preview.render("long.txt", b"A" * (preview.TEXT_LIMIT + 15))
        self.assertTrue(result["truncated"])
        self.assertEqual(len(result["text"]), preview.TEXT_LIMIT)
        self.assertEqual(preview.render("broken.docx", b"bad")["kind"], "unsupported")
        self.assertEqual(preview.render("secret.bin", b"ABC")["kind"], "unsupported")
        xml = packed(
            {"word/document.xml": "<!DOCTYPE root><root><p><t>X</t></p></root>"}
        )
        self.assertEqual(preview.render("d.docx", xml)["kind"], "unsupported")

    def test_csv_and_sheet(self):
        rows = preview.render("items.csv", b'one,"two,three"\n' * 200)
        self.assertTrue(rows["truncated"])
        self.assertEqual(rows["rows"][0], ["one", "two,three"])
        sheet = packed(
            {
                "xl/worksheets/sheet1.xml": '<worksheet><sheetData><row><c r="A1" t="s"><v>0</v></c><c r="C1"><v>3</v></c></row></sheetData></worksheet>',
                "xl/sharedStrings.xml": "<sst><si><t>name</t></si></sst>",
            }
        )
        self.assertEqual(
            preview.render("team.xlsx", sheet)["rows"], [["name", "", "3"]]
        )

    def test_office_paragraphs(self):
        for name, part in [
            ("a.docx", "word/document.xml"),
            ("a.pptx", "ppt/slides/slide1.xml"),
        ]:
            document = packed(
                {part: '<body xmlns="urn:test"><p><t>验收</t><t>记录</t></p></body>'}
            )
            self.assertEqual(preview.render(name, document)["text"], "验收记录")

    def test_sheet_order_visibility_selection_and_formula(self):
        data = packed(
            {
                "xl/workbook.xml": '<workbook xmlns:r="rels"><sheets><sheet name="First" r:id="b"/><sheet name="Internal" state="hidden" r:id="c"/><sheet name="Last" r:id="a"/></sheets></workbook>',
                "xl/_rels/workbook.xml.rels": '<Relationships><Relationship Id="a" Target="worksheets/sheet1.xml"/><Relationship Id="b" Target="/xl/worksheets/sheet2.xml"/><Relationship Id="c" Target="worksheets/sheet3.xml"/></Relationships>',
                "xl/worksheets/sheet1.xml": '<worksheet><sheetData><row><c t="b"><v>1</v></c></row></sheetData></worksheet>',
                "xl/worksheets/sheet2.xml": "<worksheet><sheetData><row><c><f>1+1</f></c></row></sheetData></worksheet>",
                "xl/worksheets/sheet3.xml": "<worksheet/>",
            }
        )
        first = preview.render("t.xlsx", data, 0)
        self.assertEqual(
            (first["label"], first["pages"], first["rows"]), ("First", 2, [["=1+1"]])
        )
        self.assertEqual(preview.render("t.xlsx", data, 1)["rows"], [["TRUE"]])
        for page in (-1, 2, "0"):
            self.assertEqual(
                preview.render("t.xlsx", data, page)["kind"], "unsupported"
            )

    def test_word_table_and_external_image(self):
        data = packed(
            {
                "word/document.xml": '<body xmlns:r="rels"><p><t>Overview</t><blip r:embed="image"/></p><tbl><tr><tc><p><t>Value</t></p></tc></tr></tbl></body>',
                "word/_rels/document.xml.rels": '<Relationships><Relationship Id="image" TargetMode="External" Target="https://outside.invalid/a.png"/></Relationships>',
            }
        )
        self.assertEqual(
            preview.render("report.docx", data, 0)["blocks"],
            [
                {"kind": "paragraph", "text": "Overview"},
                {"kind": "table", "rows": [["Value"]]},
            ],
        )

    def test_slides_use_presentation_order(self):
        data = packed(
            {
                "ppt/presentation.xml": '<p xmlns:r="rels"><sldIdLst><sldId id="257" r:id="s2"/><sldId id="256" r:id="s1"/></sldIdLst></p>',
                "ppt/_rels/presentation.xml.rels": '<Relationships><Relationship Id="s1" Target="slides/slide1.xml"/><Relationship Id="s2" Target="slides/slide2.xml"/></Relationships>',
                "ppt/slides/slide1.xml": "<slide><p><t>Last</t></p></slide>",
                "ppt/slides/slide2.xml": "<slide><p><t>First</t></p></slide>",
            }
        )
        self.assertEqual(preview.render("t.pptx", data)["text"], "First\n\nLast")
        self.assertEqual(preview.render("t.pptx", data, 1)["blocks"][0]["text"], "Last")

    def test_prototype_uses_only_selected_upload(self):
        import prototypes

        history = [
            {"project": "p", "attachments": ["index1", "old"]},
            {"attachments": ["index2", "new", "document"]},
        ]
        items = [
            dict(id=key, project="p", name=path, kind="upload")
            for key, path in [
                ("index1", "index.html"),
                ("old", "css/old.css"),
                ("index2", "index.html"),
                ("new", "css/样式.css"),
                ("document", "secret.docx"),
            ]
        ]
        sessions = prototypes.Sessions()
        url = sessions.add(prototypes.manifest("index2", history, items), "current")
        prefix = url.removesuffix("index.html")
        key, mime, fields = sessions.resolve(prefix + "css/样式.css?v=3")
        self.assertEqual(
            (mime, fields), ("text/css", {"connection": "current", "resource": "new"})
        )
        for path in ["css/old.css", "%2e%2e/css/old.css", "secret.docx", "/api"]:
            with self.assertRaises(KeyError):
                sessions.resolve(prefix + path)
        sessions.entries[key] = (0, {}, None)
        with self.assertRaises(KeyError):
            sessions.resolve(url)
        self.assertNotIn(key, sessions.entries)
