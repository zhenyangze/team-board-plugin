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
