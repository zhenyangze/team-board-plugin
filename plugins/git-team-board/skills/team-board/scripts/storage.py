"""Immutable event history, plus small Git-tracked card and inbox projections."""

from __future__ import annotations

import hashlib
import io
import json
import re
import tempfile
from pathlib import Path

import settings


def member(email: str) -> str:
    return hashlib.sha256(email.encode()).hexdigest()[:24]


def event_path(event: dict) -> str:
    eid = event["id"]
    group = event.get("task", eid)
    return f"history/{group[:2]}/{group}/{event['at'][:7]}/{eid}.json"


def card_path(task: dict) -> str:
    tid = task["id"]
    base = "archive/" + task["archived"] if task["archived"] else "projects"
    return f"{base}/{task['project']}/tasks/{tid[:2]}/{tid}.json"


def projection(event: dict) -> list[str]:
    """Notifications reuse the event blob. Git stores its body once."""
    eid = event["id"]
    suffix = f"{event['at'][:7]}/{eid}.json"
    if event["kind"] == "profile":
        return [f"directory/people/{member(event['by'])}/{eid}.json"]
    if event["kind"] in ("assignment-mode", "archive-policy"):
        return [f"directory/projects/{event['project']}/{eid}.json"]
    if event["kind"] in ("role", "mkdir", "upload"):
        group = "roles" if event["kind"] == "role" else "library"
        return [f"catalog/{event['project']}/{group}/{suffix}"]
    if event["kind"] == "project":
        return [f"projects/{eid}/project.json"]
    if event["kind"] in ("read", "file", "unfile"):
        return [f"people/{member(event['by'])}/receipts/{suffix}"]
    return [f"people/{member(email)}/inbox/{suffix}" for email in event.get("to", [])]


def object_id(git, value: dict) -> str:
    data = (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode()
    if len(data) > 1_000_000:
        raise ValueError("单条记录过大，请拆分")
    return git("hash-object", "-w", "--stdin", data=data).decode().strip()


def files(git, commit: str, *paths: str, sizes: dict | None = None) -> dict:
    if not commit:
        return {}
    lines = git("ls-tree", "-rl", commit, "--", *paths).splitlines()
    result = {}
    for line in lines:
        match = re.fullmatch(
            rb"100644 blob ([a-f0-9]+) +([0-9]+)\t([a-z0-9/-]+\.json)", line
        )
        if not match or int(match[2]) > 1_000_000:
            raise ValueError("分支包含非看板文件，请检查仓库和分支")
        path = match[3].decode()
        result[path] = match[1].decode()
        if sizes is not None:
            sizes[path] = int(match[2])
    return result


def values(git, paths: dict):
    if not paths:
        return
    stream = io.BytesIO(
        git("cat-file", "--batch", data=("\n".join(paths.values()) + "\n").encode())
    )
    for path, oid in paths.items():
        header = stream.readline().split()
        value = json.loads(stream.read(int(header[2])))
        stream.read(1)
        if not isinstance(value, dict) or not re.fullmatch("[a-f0-9]{16}", value["id"]):
            raise ValueError("无效的看板记录")
        yield path, oid, value


def write_tree(repo: Path, base: str, changes: dict) -> str:
    """Reuse untouched directory trees. For bulk merges, batch through a private index."""
    if len(changes) <= 20:
        root = {}
        for path, oid in changes.items():
            if not re.fullmatch(r"[a-z0-9/-]+\.(?:json|blob)", path):
                raise ValueError("无效的文件路径")
            *parts, name = path.split("/")
            parent = root
            for part in parts:
                parent = parent.setdefault(part, {})
            parent[name] = oid
        return patch_directory(repo, base, root)
    with tempfile.TemporaryDirectory(dir=repo) as tmp:

        def run(*args, data=b""):
            return settings.run(
                *args, repo=repo, index=str(Path(tmp) / "index"), data=data
            )

        if base:
            run("read-tree", base)
        rows = []
        for path, oid in changes.items():
            if not re.fullmatch(r"[a-z0-9/-]+\.(?:json|blob)", path):
                raise ValueError("无效的文件路径")
            rows.append(
                ("100644 " + oid if oid else "0 " + "0" * 40) + "\t" + path + "\n"
            )
        run("update-index", "--index-info", data="".join(rows).encode())
        return run("write-tree").decode().strip()


def patch_directory(repo: Path, tree: str, edits: dict) -> str:
    entries = {}
    if tree:
        for line in settings.run("ls-tree", tree, repo=repo).splitlines():
            meta, name = line.split(b"\t", 1)
            entries[name.decode()] = meta.decode()
    for name, patch in edits.items():
        if isinstance(patch, dict):
            previous = entries.get(name, "").split(" ")[-1]
            oid = patch_directory(repo, previous, patch)
            prefix = "040000 tree "
        else:
            prefix = "100644 blob "
            oid = patch
        if oid:
            entries[name] = prefix + oid
        else:
            entries.pop(name, None)
    if not entries:
        return ""
    rows = "".join(f"{meta}\t{name}\n" for name, meta in entries.items())
    return settings.run("mktree", repo=repo, data=rows.encode()).decode().strip()
