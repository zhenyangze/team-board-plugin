"""Read only local OOXML parts. Return structured data, never office markup."""

import base64
import posixpath
import re
import zipfile


def attr(element, name):
    return next((v for k, v in element.items() if k.split("}")[-1] == name), "")


def relationships(part, names, read):
    parent, filename = posixpath.split(part)
    path = posixpath.join(parent, "_rels", filename + ".rels")
    if path not in names:
        return {}
    return {
        rel.get("Id"): posixpath.normpath(
            posixpath.join(parent, rel.get("Target", ""))
        ).lstrip("/")
        for rel in read(path)
        if rel.get("TargetMode", "Internal") == "Internal"
    }


def ordered_parts(names, read, *, excel):
    if excel:
        root, tag, pattern = (
            "xl/workbook.xml",
            "sheet",
            r"xl/worksheets/sheet[0-9]+\.xml",
        )
    else:
        root, tag, pattern = (
            "ppt/presentation.xml",
            "sldId",
            r"ppt/slides/slide[0-9]+\.xml",
        )
    paths = sorted(
        (p for p in names if re.fullmatch(pattern, p)), key=lambda p: (len(p), p)
    )
    if root not in names:
        return [(p, str(i)) for i, p in enumerate(paths, 1)]
    links = relationships(root, names, read)
    parts = []
    allowed = set(paths)
    for node in read(root).iterfind(".//{*}" + tag):
        if node.get("state", "visible") != "visible":
            continue
        rid = next((v for k, v in node.items() if k.endswith("}id")), "")
        target = links.get(rid)
        if target in allowed:
            parts.append((target, node.get("name", str(len(parts) + 1))[:100]))
    return parts


def blocks(archive, names, read, part, document, budget):
    links = relationships(part, names, read)
    result = []
    image_bytes = 3 * 1024 * 1024
    clipped = False
    used = set()

    def image(node):
        nonlocal image_bytes, clipped
        path = links.get(attr(node, "embed"), "")
        if (
            not re.fullmatch(
                r"(word|ppt)/media/[^/]+\.(png|jpe?g|gif|webp)", path, re.I
            )
            or path not in names
        ):
            return
        info = archive.getinfo(path)
        if info.file_size > image_bytes or info.compress_type not in (
            zipfile.ZIP_DEFLATED,
            zipfile.ZIP_STORED,
        ):
            clipped = True
            return
        with archive.open(info) as stream:
            data = stream.read(image_bytes + 1)
        if len(data) > image_bytes:
            clipped = True
            return
        image_bytes -= len(data)
        ext = path.rsplit(".", 1)[-1].lower()
        result.append(
            dict(
                kind="image",
                format="jpeg" if ext == "jpg" else ext,
                data=base64.b64encode(data).decode(),
            )
        )

    def text(node):
        nonlocal budget, clipped
        value = "".join(t.text or "" for t in node.iterfind(".//{*}t"))
        if len(value) > budget:
            clipped = True
        value = value[:budget]
        budget -= len(value)
        return value

    for node in document.iter():
        if len(result) >= 1500 or budget <= 0:
            clipped = True
            break
        tag = node.tag.split("}")[-1]
        if tag == "tbl":
            used.update(node.iterfind(".//{*}p"))
            rows = []
            for row in node.iterfind("{*}tr"):
                if len(rows) >= 150 or budget <= 0:
                    clipped = True
                    break
                cells = row.findall("{*}tc")
                clipped |= len(cells) > 32
                rows.append([text(cell) for cell in cells[:32]])
            if rows:
                result.append(dict(kind="table", rows=rows))
        elif tag == "p" and node not in used:
            style = node.find("{*}pPr/{*}pStyle")
            heading = style is not None and attr(style, "val").lower().startswith(
                ("heading", "title", "标题")
            )
            value = text(node)
            if value:
                result.append(
                    dict(kind="heading" if heading else "paragraph", text=value)
                )
        elif tag == "br" and attr(node, "type") == "page":
            result.append(dict(kind="break"))
        elif tag == "blip":
            image(node)
    return result, clipped
