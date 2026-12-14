"""A batch is one immutable task upload. Its event ID survives merges and renumbering."""

from __future__ import annotations

import re
import tempfile
import unicodedata
import zipfile

import library

DECISIONS = ("baseline", "adopt")


def path_for(value):
    # The remote is untrusted. Keep archive paths portable across desktop systems.
    if not isinstance(value, str) or len(value.encode()) > 2048:
        raise ValueError("附件路径无效")
    for part in value.split("/"):
        if (
            not part
            or part.endswith((" ", "."))
            or len(part.encode()) > 255
            or re.search(r'[\\:*?"<>|\x00-\x1f]', part)
            or part.casefold() == ".git"
            or re.fullmatch(r"(?i)(con|prn|aux|nul|com[1-9]|lpt[1-9])(\..*)?", part)
        ):
            raise ValueError("附件路径无效")
    return value


def attachments(event):
    return event.get("delivery", {}).get("attachments") or event.get("attachments", [])


def batches(history, resources):
    index = {item["id"]: item for item in resources}
    result = []
    previous = {}
    for e in history:
        ids = attachments(e)
        if e.get("discussion") or not ids:
            continue
        files = []
        current = {}
        for rid in ids:
            item = index.get(rid, {})
            # Older versions prefixed a duplicate name with its own resource ID.
            name = item.get("source_path") or item.get("name", rid).removeprefix(
                rid[:8] + "-"
            )
            fingerprint = item.get("sha256") or rid
            change = (
                "added"
                if name not in previous
                else "same"
                if previous[name] == fingerprint
                else "changed"
            )
            files.append(dict(id=rid, path=name, change=change))
            current[name] = fingerprint
        result.append(
            dict(
                id=e["id"],
                number=len(result) + 1,
                files=files,
                removed=sorted(previous.keys() - current.keys()),
            )
        )
        previous = current
    return result


def decide(operation, fields, task, project, me, history, event):
    if task["archived"] or task["completed"] or task["conflict"]:
        raise ValueError("请先核对任务状态")
    target = fields["batch"]
    rows = [e for e in history if not e.get("discussion") and attachments(e)]
    number = next((i for i, e in enumerate(rows, 1) if e["id"] == target), None)
    if not number:
        raise ValueError("找不到附件版本")
    if operation == "baseline":
        if me != task["creator"] and project["role"] not in ("owner", "admin"):
            raise ValueError("仅任务创建者或管理员可定稿")
        if task.get("baseline") == target:
            raise ValueError("已是当前定稿")
        event["baseline"] = target
    else:
        if me != task["owner"] or target != task.get("baseline"):
            raise ValueError("仅负责人可采用当前定稿")
        if task.get("adopted") == target:
            raise ValueError("已采用此版本")
        event["adopted"] = target
    event["note"] += f" · V{number} · #{target}"


def fold(e, parents):
    """Inherit only agreed choices. Reassignment requires a fresh adoption."""
    state = {}
    for key in ("baseline", "adopted"):
        values = {p.get(key, "") for p in parents}
        inherited = values.pop() if len(values) == 1 else ""
        if key == "adopted" and any(p["owner"] != e["owner"] for p in parents):
            inherited = ""
        if value := e.get(key, inherited):
            state[key] = value
    return state


def archive(ctx, items, selector, git):
    versions = ctx["batches"]
    all_files = selector == "all"
    if selector == "baseline":
        selector = ctx["task"].get("baseline")
    elif selector == "latest" and versions:
        selector = versions[-1]["id"]
    paths = {}
    for batch in versions:
        if all_files or batch["id"] == selector:
            prefix = f"V{batch['number']}/" if all_files else ""
            for item in batch["files"]:
                paths[item["id"]] = prefix + path_for(item["path"])
    if all_files:
        if ctx["missing_resources"]:
            raise ValueError("任务关联资料缺失")
        for item in ctx["resources"]:
            if item["kind"] == "upload" and item["id"] not in paths:
                paths[item["id"]] = (
                    "linked/" + item["id"] + "-" + path_for(item["name"])
                )
    if not paths:
        raise ValueError("找不到附件版本")
    by_id = {r["id"]: r for r in items if r["project"] == ctx["project"]["id"]}
    archive = tempfile.SpooledTemporaryFile(max_size=4 * 1024 * 1024)
    used = set()
    folders = set()
    try:
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as out:
            for rid, path in paths.items():
                if rid not in by_id:
                    raise ValueError("任务关联资料缺失")
                key = unicodedata.normalize("NFC", path).casefold()
                parents = {key[:i] for i, c in enumerate(key) if c == "/"}
                if key in used or key in folders or parents & used:
                    raise ValueError("附件路径冲突，请分开下载")
                folders.update(parents)
                used.add(key)
                out.writestr(
                    path, library.download(ctx["revision"], [by_id[rid]], rid, git)
                )
        archive.seek(0)
        return archive
    except BaseException:
        archive.close()
        raise
