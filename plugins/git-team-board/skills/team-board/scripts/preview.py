"""Bounded plain-data previews. Never extract paths or follow embedded references."""

from __future__ import annotations

import csv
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


def spreadsheet(read_xml, names):
    sheets = sorted(
        (n for n in names if re.fullmatch(r"xl/worksheets/sheet[0-9]+\.xml", n)),
        key=lambda n: (len(n), n),
    )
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
            yield value
            column += 1

    rows = read_xml(sheets[0]).iterfind(".//{*}sheetData/{*}row")
    return table((cells(row) for row in rows), len(sheets) > 1)


def office(content, ext):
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

        if ext == "xlsx":
            return spreadsheet(read_xml, archive.namelist())
        files = (
            ["word/document.xml"]
            if ext == "docx"
            else sorted(
                (
                    n
                    for n in archive.namelist()
                    if re.fullmatch(r"ppt/slides/slide[0-9]+\.xml", n)
                ),
                key=lambda n: (len(n), n),
            )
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


def render(name: str, content: bytes) -> dict:
    ext = name.rsplit(".", 1)[-1].lower()
    try:
        if ext in ("docx", "xlsx", "pptx"):
            return office(content, ext)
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
