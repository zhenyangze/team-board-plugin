"""Bounded plain-data previews. Never extract paths or follow embedded references."""

from __future__ import annotations

import csv
import office_views
import io
import re
import zipfile
import zlib
from xml.etree import ElementTree as ET

TEXT_LIMIT = 128 * 1024
ROWS = 150
COLS = 32
XML_LIMIT = 4 * 1024 * 1024
TEXT = set(
    "md markdown txt log rst json jsonl xml svg html htm yaml yml toml ini cfg conf "
    "sql py js mjs ts jsx tsx css sh go rs java c cpp h rb php vue diff patch csv tsv".split()
)


def table(rows, clipped=False):
    result = []
    budget = TEXT_LIMIT
    for row in rows:
        if len(result) >= ROWS or budget <= 0:
            clipped = True
            break
        cells = []
        for i, value in enumerate(row):
            if i >= COLS or budget <= 0:
                clipped = True
                break
            cell = value[: min(1024, budget)]
            clipped |= len(cell) < len(value)
            budget -= len(cell)
            cells.append(cell)
        result.append(cells)
    return dict(kind="table", rows=result, truncated=clipped)


def spreadsheet(read_xml, names, page):
    sheets = office_views.ordered_parts(names, read_xml, excel=True)
    selected = page or 0
    strings = []
    if "xl/sharedStrings.xml" in names:
        strings = [
            "".join(s.itertext())
            for s in read_xml("xl/sharedStrings.xml").findall("{*}si")
        ]

    def cells(row):
        column = 0
        for cell in row.findall("{*}c"):
            match = re.match(r"[A-Z]{1,3}", cell.get("r", ""))
            if match:
                pos = 0
                for letter in match[0]:
                    pos = pos * 26 + ord(letter) - 64
                while column < pos - 1:
                    yield ""
                    column += 1
            value = cell.findtext("{*}v", "")
            if cell.get("t") == "s":
                value = (
                    strings[int(value)]
                    if value.isdecimal() and int(value) < len(strings)
                    else ""
                )
            if cell.get("t") == "inlineStr":
                value = "".join(v.text or "" for v in cell.iterfind(".//{*}t"))
            if not value and (formula := cell.findtext("{*}f")):
                value = "=" + formula
            elif cell.get("t") == "b":
                value = "TRUE" if value == "1" else "FALSE"
            yield value
            column += 1

    rows = read_xml(sheets[selected][0]).iterfind(".//{*}sheetData/{*}row")
    result = table((cells(row) for row in rows), len(sheets) > 1 and page is None)
    if page is not None:
        result.update(pages=len(sheets), page=selected, label=sheets[selected][1])
        if 1 < len(sheets) <= 250:
            result["sheets"] = [name for _, name in sheets]
    return result


def office(content, ext, page=None):
    remaining = XML_LIMIT
    with zipfile.ZipFile(io.BytesIO(content)) as archive:

        def read_xml(name):
            nonlocal remaining
            info = archive.getinfo(name)
            if info.file_size > remaining or info.compress_type not in (
                zipfile.ZIP_STORED,
                zipfile.ZIP_DEFLATED,
            ):
                raise ValueError
            with archive.open(info) as stream:
                raw = stream.read(remaining + 1)
            remaining -= len(raw)
            if remaining < 0 or b"<!DOCTYPE" in raw or b"\x00" in raw:
                raise ValueError
            return ET.fromstring(raw.decode("utf-8-sig"))

        names = set(archive.namelist())
        if ext == "xlsx":
            return spreadsheet(read_xml, names, page)
        files = (
            ["word/document.xml"]
            if ext == "docx"
            else [
                path
                for path, _ in office_views.ordered_parts(names, read_xml, excel=False)
            ]
        )
        if page is not None:
            part = files[page]
            blocks, clipped = office_views.blocks(
                archive, names, read_xml, part, read_xml(part), TEXT_LIMIT
            )
            return dict(
                kind="document",
                blocks=blocks,
                truncated=clipped,
                pages=len(files),
                page=page,
            )
        chunks = []
        used = 0
        for name in files[:40]:
            paragraphs = read_xml(name).iterfind(".//{*}p")
            chunk = "\n".join(
                "".join(t.text or "" for t in p.iterfind(".//{*}t")) for p in paragraphs
            )
            chunks.append(chunk)
            used += len(chunk)
            if used > TEXT_LIMIT:
                break
        text = "\n\n".join(chunks)
        if not text.strip():
            raise ValueError
        return dict(
            kind="text",
            text=text[:TEXT_LIMIT],
            truncated=len(text) > TEXT_LIMIT or len(files) > 40,
        )


def render(name: str, content: bytes, page=None) -> dict:
    ext = name.rsplit(".", 1)[-1].lower()
    try:
        if page is not None and (type(page) is not int or page < 0):
            raise ValueError
        if ext in ("docx", "xlsx", "pptx"):
            return office(content, ext, page)
        if ext not in TEXT and name.lower() not in (
            "readme",
            "license",
            "dockerfile",
            "makefile",
        ):
            return {"kind": "unsupported"}
        clipped = len(content) > TEXT_LIMIT
        raw = content[:TEXT_LIMIT]
        if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
            text = raw.decode("utf-16", "replace")
        elif b"\0" in raw:
            return {"kind": "unsupported"}
        else:
            text = raw.decode("utf-8-sig", "replace")
        if ext in ("csv", "tsv"):
            return table(
                csv.reader(io.StringIO(text), delimiter="," if ext == "csv" else "\t"),
                clipped,
            )
        return dict(
            kind="markdown" if ext in ("md", "markdown") else "text",
            text=text,
            truncated=clipped,
        )
    except (
        KeyError,
        ValueError,
        IndexError,
        RuntimeError,
        EOFError,
        csv.Error,
        ET.ParseError,
        zipfile.BadZipFile,
        zlib.error,
    ):
        return {"kind": "unsupported"}


def pdf_page(content, page):
    """Optional local fallback when a browser has no PDF viewer."""
    import base64
    import shutil
    import subprocess

    info = shutil.which("pdfinfo")
    renderer = shutil.which("pdftoppm")
    if (
        not content.startswith(b"%PDF-")
        or type(page) is not int
        or page < 0
        or not info
        or not renderer
    ):
        return {"kind": "unsupported"}

    def run(*args):
        return subprocess.run(
            args,
            input=content,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            check=True,
            timeout=10,
        ).stdout

    try:
        match = re.search(rb"^Pages:\s+(\d+)", run(info, "-"), re.MULTILINE)
        if not match or page >= int(match[1]):
            return {"kind": "unsupported"}
        image = run(
            renderer,
            "-png",
            "-singlefile",
            "-scale-to",
            "1440",
            "-f",
            str(page + 1),
            "-l",
            str(page + 1),
            "-",
        )
        if image.startswith(b"\x89PNG"):
            return dict(
                kind="pdf",
                page=page,
                pages=int(match[1]),
                image=base64.b64encode(image).decode(),
            )
    except (OSError, subprocess.SubprocessError, ValueError):
        pass
    return {"kind": "unsupported"}
