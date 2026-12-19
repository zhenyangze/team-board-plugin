"""Local, rebuildable participant summaries keyed by the immutable history tree.

No message bodies, file contents or permissions are cached. Profile blobs used
for repairs must come from this revision of Git, never from the local cache.
"""

from __future__ import annotations

import json
import os
import re
import tempfile

import settings
import storage

PATH = re.compile(r"[a-f0-9]{2}/[a-f0-9]{16}/[0-9-]{7}/[a-f0-9]{16}\.json")


def _delta(git, old, tree):
    if old == tree:
        return {}
    if not re.fullmatch("[a-f0-9]{40,64}", old):
        return None
    try:
        lines = git(
            "diff-tree",
            "--no-renames",
            "--no-commit-id",
            "-r",
            "--raw",
            "--no-abbrev",
            old,
            tree,
        )
    except ValueError:
        return None
    paths = {}
    for line in lines.decode().splitlines():
        meta, path = line.split("\t", 1)
        _, mode, _, oid, status = meta.split()
        if status != "A" or mode != "100644" or not PATH.fullmatch(path):
            return None
        paths[path] = oid
    return paths


def _events(git, paths, sizes):
    # The initial walk already has blob sizes. Bound bytes rather than starting
    # hundreds of Git processes for small events. Deltas normally have 1–2 rows.
    batch, size = {}, 0
    for path, oid in paths.items():
        length = sizes.get(path, 1_000_000)
        if batch and size + length > 8 * 1024 * 1024:
            yield from storage.values(git, batch)
            batch, size = {}, 0
        batch[path] = oid
        size += length
    if batch:
        yield from storage.values(git, batch)


def _remember(people, email, event=None):
    if not email or not isinstance(email, str):
        return
    try:
        email = settings.address(email)
    except ValueError:
        return
    prev = people.setdefault(email, [0, "", ""])
    if event and (event["seq"], event["id"]) > (prev[0], prev[1]):
        people[email] = [event["seq"], event["id"], event["author"]]


def _valid_cache(profiles, projects):
    return (
        isinstance(profiles, list)
        and all(isinstance(path, str) and PATH.fullmatch(path) for path in profiles)
        and isinstance(projects, dict)
        and all(
            isinstance(rows, dict)
            and all(
                isinstance(row, list)
                and len(row) == 3
                and type(row[0]) is int
                and isinstance(row[1], str)
                and isinstance(row[2], str)
                for row in rows.values()
            )
            for rows in projects.values()
        )
    )


def load(git, repo, tree, task_projects):
    if not tree:
        return [], {}
    path = repo / "participants-v1.json"
    paths = None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        profiles, projects = data["profiles"], data["projects"]
        if _valid_cache(profiles, projects):
            paths = _delta(git, data["tree"], tree)
    except (OSError, ValueError, TypeError, KeyError):
        pass
    sizes = {}
    if paths is None:
        profiles, projects = [], {}
        paths = storage.files(git, tree, sizes=sizes)
    lookup = None
    for name, _, event in _events(git, paths, sizes):
        kind = event["kind"]
        if kind == "profile":
            profiles.append(name)
            continue
        if kind not in (
            "create",
            "change",
            "archive",
            "restore",
            "note",
            "upload",
            "mkdir",
        ):
            continue
        pid = event.get("project")
        if not pid and event.get("task"):
            if lookup is None:
                lookup = task_projects()
            pid = lookup.get(event["task"])
        if not pid:
            continue
        people = projects.setdefault(pid, {})
        _remember(people, event.get("by"), event)
        _remember(people, event.get("owner"))
        for key in ("cc", "copied", "mentions"):
            for email in event.get(key, []):
                _remember(people, email)
    if paths:
        try:
            with tempfile.NamedTemporaryFile(
                dir=repo, mode="w", encoding="utf-8", delete=False
            ) as f:
                json.dump(
                    dict(tree=tree, profiles=profiles, projects=projects),
                    f,
                    ensure_ascii=False,
                )
            os.replace(f.name, path)
        except OSError:
            pass
    return profiles, {
        pid: {email: row[2] for email, row in people.items()}
        for pid, people in projects.items()
    }


def recover(git, tree, profiles, records, check):
    projected = {
        storage.event_path(e).removeprefix("history/")
        for e in records
        if e["kind"] == "profile"
    }
    missing = [
        p
        for p in profiles
        if isinstance(p, str) and PATH.fullmatch(p) and p not in projected
    ]
    restored, repairs = [], {}
    for offset in range(0, len(missing), 128):
        sizes = {}
        files = storage.files(git, tree, *missing[offset : offset + 128], sizes=sizes)
        for name, oid, event in _events(git, files, sizes):
            if (
                event["kind"] != "profile"
                or storage.event_path(event) != "history/" + name
            ):
                continue
            check(event)
            restored.append(event)
            repairs[storage.projection(event)[0]] = oid
    return restored, repairs
