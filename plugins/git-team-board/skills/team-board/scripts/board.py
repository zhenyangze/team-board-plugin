"""Git-backed team board. No checkout, working tree, index or database."""

from __future__ import annotations

import argparse
import archive_list
import auto_archive
import alerts
import brief
import bundles
import shutil
import collaboration
import discussion
import directory
import member_index
import delivery
import workflow
import updater
import fcntl
import json
import settings
import planning
import reconciliation
import time
import languages
import library
import reports
from pathlib import Path
import storage
import re
import secrets
import subprocess
import tempfile
import sys
from datetime import date, datetime, timezone
from functools import lru_cache, partial
from concurrent.futures import ThreadPoolExecutor


LOCAL = "refs/team-board/local"
TRACK = "refs/team-board/origin"
CONFIG = {}
REPO = None
REMOTE = ""
STAGES = ("待办", "进行中", "待验收", "已完成")


def require(ok: bool, message: str) -> None:
    if not ok:
        raise ValueError(message)


def git(*args: str, data: bytes = b"", optional: bool = False) -> bytes:
    require(REPO, "请先配置插件的 Git 仓库")
    return settings.run(args[0], *args[1:], repo=REPO, data=data, optional=optional)


def connect() -> None:
    global CONFIG, REPO, REMOTE
    CONFIG = settings.load()
    REPO = None
    if all(CONFIG.values()):
        CONFIG = settings.validate(CONFIG)
        REPO = settings.prepare(CONFIG)
        REMOTE = "refs/heads/" + CONFIG["branch"]


def ref(name: str) -> str:
    return git("rev-parse", "--verify", "--quiet", name, optional=True).decode().strip()


def identity() -> str:
    return CONFIG["email"]


def clean(value: str, limit: int = 120, *, empty: bool = False) -> str:
    require(
        isinstance(value, str) and len(value) <= limit and "\0" not in value,
        f"文本无效或超过 {limit} 字符",
    )
    require(empty or value.strip(), "请填写必填项")
    return value.strip()


def note_text(value, *, empty=False):
    clean(value, 30000, empty=empty)
    # Whitespace is significant in snippets and multiline handoffs.
    return value if value.strip() else ""


def stages_of(values: list) -> list:
    require(
        isinstance(values, list) and 2 <= len(values) <= 12, "项目需要 2 至 12 个阶段"
    )
    stages = [clean(s, 24) for s in values]
    require(len(set(stages)) == len(stages), "阶段名称不能重复")
    return stages


def order(e: dict):
    return e["seq"], e["id"]


def check(event: dict) -> None:
    require(
        event["version"] == 1 and type(event["seq"]) is int and event["seq"] > 0,
        "错误的事件格式",
    )
    settings.address(event["by"])
    clean(event["author"])
    datetime.fromisoformat(event["at"])
    for email in event.get("to", []):
        settings.address(email)
    if event["kind"] in library.KINDS:
        library.check(event)
    elif event["kind"] == "project":
        clean(event["name"])
        stages_of(event["stages"])
    elif event["kind"] in ("read", "file", "unfile"):
        require(
            all(re.fullmatch("[a-f0-9]{16}", x) for x in event["messages"]), "无效消息"
        )
    else:
        clean(event["note"], 30000, empty=event["kind"] == "create")
        if event["kind"] == "change":
            if "title" in event:
                clean(event["title"])
            if "description" in event:
                note_text(event["description"], empty=True)


def project_record(e: dict) -> dict:
    return dict(
        name=e["name"],
        id=e["id"],
        stages=e["stages"],
        creator=e["by"],
        members={},
        default_role="member",
        archive_days=0,
        archive_rule="",
        archive_seq=0,
    )


def make_card(history: list, project: dict) -> dict:
    first = history[0]
    require(
        first["kind"] == "create" and first["project"] == project["id"],
        "任务缺少创建记录",
    )
    heads, states = {}, {}
    records = {e["id"]: e for e in history}
    latest_batch = ""
    for e in history:
        check(e)
        require(e.get("task", e["id"]) == first["id"], "错误的任务编号")
        if e["kind"] == "note":
            continue
        if bundles.is_batch(e):
            latest_batch = e["id"]
        if e["kind"] != "create":
            require(
                e["kind"] in ("change", "archive", "restore")
                and e["parents"]
                and all(k in states for k in e["parents"]),
                "任务缺少前序状态",
            )
            for parent in e["parents"]:
                heads.pop(parent, None)
        require(e["stage"] in project["stages"], "阶段不存在")
        if e["owner"]:
            settings.address(e["owner"])
        heads[e["id"]] = None
        inherited = states[e["parents"][-1]] if e.get("parents") else None
        if len(e.get("parents", [])) > 1:
            # Text is stored by reference. A later edit must inherit both
            # independent text changes even if the last parent carries only one.
            parents, _ = reconciliation.reconcile(e["parents"], records, states, first)
            inherited = parents[-1]
        states[e["id"]] = planning.fields(e, inherited)
        states[e["id"]].update(
            **{k: e[k] for k in ("id", "author", "owner", "stage", "kind")},
            **bundles.fold(e, [states[k] for k in e.get("parents", [])]),
        )
        if e["stage"] == project["stages"][-1]:
            # Restoring or completing again starts a fresh retention period.
            states[e["id"]]["completed_at"] = (
                e["at"]
                if not inherited or e["kind"] == "restore"
                else inherited.get("completed_at", e["at"])
            )
        # Keep only references in the board index. Unrelated changes inherit
        # text from their own branch, even when offline edits are interleaved.
        for key in ("title", "description"):
            ref_key = key + "_revision"
            if e["kind"] == "change" and key in e:
                states[e["id"]][ref_key] = e["id"]
            elif inherited and ref_key in inherited:
                states[e["id"]][ref_key] = inherited[ref_key]
    # A human edit that was already in flight when the scheduled archive
    # landed wins. Keep the archive event for audit, never hide the edit.
    manual = {key: None for key in heads if not records[key].get("automatic_archive")}
    branches, conflicts = reconciliation.reconcile(
        manual or heads, records, states, first
    )
    conflict = bool(conflicts)
    current = branches[-1]
    archived = ""
    if current["kind"] == "archive" and not conflict:
        archived = next(
            e["at"][:7] for e in reversed(history) if e["id"] == current["id"]
        )
    last = next(e for e in reversed(history) if not e.get("discussion"))
    posts = discussion.project(history)
    return dict(
        id=first["id"],
        title=clean(delivery.task_text(records, first, current)[0]),
        project=project["id"],
        creator=first["by"],
        archived=archived,
        completed_at=max((b.get("completed_at", "") for b in branches), default=""),
        heads=branches,
        review_id=current["id"]
        if len(branches) == 1 and records[current["id"]].get("submitted")
        else "",
        conflict_fields=conflicts,
        conflict=conflict,
        owner=current["owner"],
        handoff=collaboration.handoff(history, current),
        stage=current["stage"],
        **planning.fields(current),
        latest_batch=latest_batch,
        **{k: current[k] for k in ("baseline", "adopted") if k in current},
        count=sum(not e.get("discussion") for e in history),
        comment_count=sum(not entry["withdrawn"] for entry in posts.values()),
        latest=dict(at=last["at"], note=last["note"][:160]),
        seq=history[-1]["seq"],
    )


def history_for(head: str, tid: str) -> list:
    require(re.fullmatch("[0-9a-f]{16}", tid), "无效任务编号")
    paths = storage.files(git, head, f"history/{tid[:2]}/{tid}/")
    records = [e for _, _, e in storage.values(git, paths)]
    require(records, "找不到任务")
    return sorted(records, key=order)


def tree_values(tree, prefix):
    for path, _, event in storage.values(git, storage.files(git, tree)):
        yield prefix + "/" + path, event


@lru_cache(maxsize=1)
def message_files(tree):
    return storage.files(git, tree)


# Warm large inboxes after the first screen, outside the Git transaction.
# Capture the repository and immutable object IDs before releasing the lock.
_mail_reader = ThreadPoolExecutor(max_workers=1)


@lru_cache(maxsize=1)
def message_job(repo, tree, email):
    return _mail_reader.submit(
        messages, partial(settings.run, repo=repo), message_files(tree), email
    )


def messages(read_git, paths, email):
    result = []
    for _, _, event in storage.values(read_git, paths):
        check(event)
        require(email in event["to"], "消息收件人不匹配")
        if event.get("discussion"):
            event = dict(event, note="", attachments=[])
        if not event.get("discussion") and bundles.attachments(event):
            event = dict(event, attachment_count=len(bundles.attachments(event)))
        if event.get("delivery") or "description" in event:
            event = {
                k: v for k, v in event.items() if k not in ("delivery", "description")
            }
        result.append(event)
    return sorted(result, key=order, reverse=True)


@lru_cache(maxsize=1)
def mail_flags(receipts, email):
    seen, archived = set(), set()
    records = [e for _, e in tree_values(receipts, "receipts")]
    for event in sorted(records, key=order):
        check(event)
        kind = event["kind"]
        require(
            kind in ("read", "file", "unfile") and event["by"] == email,
            "回执身份不匹配",
        )
        if kind == "unfile":
            archived.difference_update(event["messages"])
        else:
            (seen if kind == "read" else archived).update(event["messages"])
    return seen, archived


@lru_cache(maxsize=1)
def mailbox(inbox, receipts, email):
    seen, archived = mail_flags(receipts, email)
    try:
        rows = message_job(REPO, inbox, email).result()
    except Exception:
        message_job.cache_clear()
        raise
    return [dict(e, read=e["id"] in seen, archived=e["id"] in archived) for e in rows]


@lru_cache(maxsize=1)
def projects_and_cards(tree):
    projects, tasks = [], []
    for path, e in tree_values(tree, "projects"):
        if path.endswith("/project.json"):
            check(e)
            projects.append(project_record(e))
        else:
            tasks.append(validate_card(path, e))
    return projects, tasks


def validate_card(path, e):
    require(
        storage.card_path(e) == path and re.fullmatch("[0-9a-f]{16}", e["project"]),
        "任务路径错误",
    )
    e.setdefault("review_id", "")
    e.update(planning.fields(e))
    # Normalize old projections on read without creating a commit or a receipt.
    e["pending_acceptance"] = False
    if e.get("handoff"):
        e["handoff"].setdefault("effective_at", e["handoff"].get("at", ""))
    for h in e["heads"]:
        h.update(planning.fields(h, e))
    return e


@lru_cache(maxsize=3)
def overview(head: str, email: str, include_archive: bool, counts_only=False) -> dict:
    # Key expensive projections by immutable Git subtrees. Reading mail changes
    # receipts, not the task graph. Opening archives reuses the active cards.
    person = f"people/{storage.member(email)}"
    extra = "archive" if include_archive else "links"
    paths = [
        "projects",
        "catalog",
        "directory",
        extra,
        person + "/inbox",
        person + "/receipts",
    ]
    trees = {}
    if head:
        for row in git("ls-tree", head, "--", *paths).splitlines():
            meta, path = row.split(b"\t", 1)
            _, kind, oid = meta.split()
            require(kind == b"tree", "分支包含非看板文件，请检查仓库和分支")
            trees[path.decode()] = oid.decode()
    base = board_catalog(
        email,
        extra,
        trees.get("projects", ""),
        trees.get("catalog", ""),
        trees.get(extra, ""),
    )
    projects = [p.copy() for p in base["projects"]]
    records, participants, _ = member_state(REPO, head)
    profiles = directory.apply(projects, records)
    for project in projects:
        project["participants"] = participants.get(project["id"], {})
    catalog = dict(base, projects=projects, directory=profiles)
    inbox, receipts = trees.get(paths[4], ""), trees.get(paths[5], "")
    if counts_only:
        # Notification projection filenames are event IDs. The initial screen
        # only needs a badge, so leave message bodies in Git until needed.
        seen, archived = mail_flags(receipts, email)
        ids = (path.rsplit("/", 1)[-1][:-5] for path in message_files(inbox))
        unread = sum(key not in seen and key not in archived for key in ids)
        return dict(
            catalog, inbox=[], unread=unread, inbox_tree=inbox, receipt_tree=receipts
        )
    return dict(catalog, inbox=mailbox(inbox, receipts, email))


@lru_cache(maxsize=1)
def directory_records(tree):
    records = []
    for path, e in tree_values(tree, "directory"):
        check(e)
        require(storage.projection(e) == [path], "成员目录路径错误")
        records.append(e)
    return records


@lru_cache(maxsize=1)
def archive_graph(tree):
    # The links tree is immutable across activity on the live board. Index
    # both directions so an archived child can still block its active parent.
    links, edges = {}, {}
    for _, row in tree_values(tree, "links"):
        tid = row["id"]
        links[tid] = row
        for target in (row.get("parent"), *row.get("depends_on", [])):
            if target:
                edges.setdefault(tid, set()).add(target)
                edges.setdefault(target, set()).add(tid)
    return links, edges


def active_graph(tree, tasks, projects):
    links, edges = archive_graph(tree)
    pending = []
    if links:
        for t in tasks:
            pending.extend(edges.get(t["id"], ()))
            pending.extend(t["depends_on"])
            if t["parent"]:
                pending.append(t["parent"])
    connected = {}
    while pending:
        tid = pending.pop()
        if tid in links and tid not in connected:
            connected[tid] = links[tid].copy()
            pending.extend(edges.get(tid, ()))
    planning.summarize(tasks, list(connected.values()), projects)
    # Keep lightweight references for mail lookups. Never mutate the cache.
    return (links | connected if connected else links).values()


@lru_cache(maxsize=3)
def member_state(repo, head):
    if not head:
        return [], {}, {}
    trees = {}
    for row in git(
        "ls-tree", head, "--", "directory", "history", "projects", "links"
    ).splitlines():
        meta, name = row.split(b"\t", 1)
        _, kind, oid = meta.split()
        require(kind == b"tree", "成员目录路径错误")
        trees[name.decode()] = oid.decode()

    def task_projects():
        _, active = projects_and_cards(trees.get("projects", ""))
        archived, _ = archive_graph(trees.get("links", ""))
        result = {tid: card["project"] for tid, card in archived.items()}
        result.update((card["id"], card["project"]) for card in active)
        return result

    history = trees.get("history", "")
    records = directory_records(trees.get("directory", ""))
    profiles, participants = member_index.load(git, repo, history, task_projects)
    recovered, repairs = member_index.recover(git, history, profiles, records, check)
    return [*records, *recovered], participants, repairs


@lru_cache(maxsize=2)
def board_catalog(email, extra, active, catalog, related):
    raw_projects, raw_tasks = projects_and_cards(active)
    projects = [dict(p, members={}) for p in raw_projects]
    tasks = [card.copy() for card in raw_tasks]
    roles, items = [], []
    if extra == "archive":
        for path, e in tree_values(related, extra):
            tasks.append(validate_card(path, e))
    for path, e in tree_values(catalog, "catalog"):
        require("/roles/" in path or "/library/" in path, "任务路径错误")
        check(e)
        (roles if e["kind"] == "role" else items).append(e)
    library.apply_roles(projects, roles, email)
    links = active_graph(related if extra == "links" else "", tasks, projects)
    return dict(
        archived_links=links,
        library=sorted(items, key=lambda e: (e["kind"], e["name"], e["id"])),
        projects=sorted(projects, key=lambda p: p["name"]),
        tasks=sorted(
            tasks,
            key=lambda t: (t["priority"], t["due"] or "9999-12-31", -t["seq"], t["id"]),
        ),
    )


def message_summary(item, index):
    target = index.get(item.get("task", item["id"]))
    if not target:
        return item
    return dict(
        item,
        project=target["project"],
        task_title=target["title"],
        task_archived=bool(target["archived"]),
    )


def collect_alerts(view, previous, types):
    """Compare immutable inbox subtrees, not unread counts or sender clocks."""
    email = identity()
    tree = view["inbox_tree"]
    files = message_files(tree)
    if previous:
        names = (
            git(
                "diff-tree",
                "-r",
                "--no-renames",
                "--diff-filter=A",
                "--name-only",
                previous,
                tree,
            )
            .decode()
            .splitlines()
        )
    else:
        names = files.keys()
    seen, archived = mail_flags(view["receipt_tree"], email)
    paths = [
        name
        for name in names
        if name in files
        and (mid := Path(name).stem) not in seen
        and mid not in archived
    ]
    count = 0
    single = None
    for start in range(0, len(paths), 64):
        batch = {name: files[name] for name in paths[start : start + 64]}
        for name, _, e in storage.values(git, batch):
            if Path(name).stem != e["id"] or email not in e.get("to", []):
                continue
            check(e)
            if alerts.category(e, email) in types:
                count += 1
                single = e
    if count != 1:
        return {"count": count}
    tid = single.get("task", single["id"])
    target = next(
        (t for key in ("tasks", "archived_links") for t in view[key] if t["id"] == tid),
        None,
    )
    item = message_summary(single, {tid: target})
    return dict(
        count=1,
        **{
            k: item[k]
            for k in (
                "id",
                "task",
                "task_title",
                "task_archived",
                "discussion",
                "target",
                "author",
                "by",
                "at",
            )
            if k in item
        },
    )


def unread_count(view):
    return sum(not e["read"] and not e["archived"] for e in view["inbox"])


@lru_cache(maxsize=1)
def mail_targets(head, email):
    view = overview(head, email, False)
    return {t["id"]: t for key in ("archived_links", "tasks") for t in view[key]}


@lru_cache(maxsize=1)
def archive_catalog(head, email):
    # Only archive searches need completion and dependency status for chains
    # wholly inside the archive. They cannot depend on any active task.
    view = overview(head, email, False, counts_only=True)
    detached = [t.copy() for t in view["archived_links"] if "completed" not in t]
    planning.summarize([], detached, view["projects"])
    return dict(
        view,
        archived_links=detached
        + [t for t in view["archived_links"] if "completed" in t],
    )


@lru_cache(maxsize=2)
def archive_selection(head, email, name, project, facet, query):
    # Page turns reuse the same filtered order. A pull or restore changes head.
    view = archive_catalog(head, email)
    return archive_list.select(git, head, view, project, facet, query, email, name)


def list_page(head, kind, fields):
    """Filter the complete revision before returning a bounded slice."""
    offset = fields.get("offset", 0)
    require(type(offset) is int and offset >= 0, "无效的分页位置")
    query = fields.get("query", "").strip().lower()
    if kind == "archive-page":
        return archive_selection(
            head,
            identity(),
            CONFIG["name"],
            fields.get("project", ""),
            fields.get("facet", ""),
            query,
        ).page(git, offset)
    view = overview(head, identity(), False)
    results = []
    index = mail_targets(head, identity())
    project = fields.get("project")
    for e in view["inbox"]:
        if e["archived"] != bool(fields.get("filed")) or (
            fields.get("unread") and e["read"]
        ):
            continue
        row = message_summary(e, index)
        if project and row.get("project") != project:
            continue
        if (
            query
            and query
            not in " ".join(
                (
                    row["author"],
                    row["by"],
                    row.get("task_title", ""),
                    row.get("note", ""),
                    row.get("task", row["id"]),
                )
            ).lower()
        ):
            continue
        if offset:
            offset -= 1
            continue
        if len(results) == 30:
            return dict(items=results, more=True)
        results.append(
            dict(row, note=row["note"][:200], truncated=len(row["note"]) > 200)
        )
    return dict(items=results, more=False)


def snapshot(include_archive=False, compact=False, paged=False) -> dict:
    if settings.load() != CONFIG:
        connect()
    head, track = (ref(LOCAL), ref(TRACK)) if REPO else ("", "")
    view = overview(head, identity(), include_archive, counts_only=paged).copy()
    links = view.pop("archived_links")
    today = date.today()
    view["tasks"] = [t.copy() for t in view["tasks"]]
    collaboration.annotate(view["tasks"], view["projects"], identity(), today)
    if paged:
        view.pop("inbox_tree")
        view.pop("receipt_tree")
        view["pins"] = languages.pins(settings.connection(CONFIG))
    else:
        index = {t["id"]: t for t in [*links, *view["tasks"]]}
        view["inbox"] = [message_summary(item, index) for item in view["inbox"]]
    if compact:
        view = {
            **view,
            "projects": [
                dict(p, review_stage=workflow.suggest(p["stages"])["review"])
                for p in view["projects"]
            ],
            # Keep storage hashes and event metadata out of browser snapshots.
            "library": [
                {
                    k: e[k]
                    for k in (
                        "id",
                        "project",
                        "folder",
                        "kind",
                        "name",
                        "author",
                        "at",
                        "size",
                    )
                    if k in e
                }
                for e in view["library"]
            ],
            "inbox": [
                {**e, "note": e["note"][:200], "truncated": len(e["note"]) > 200}
                for e in view["inbox"]
            ],
        }
    return dict(
        **view,
        today=today.isoformat(),
        revision=head,
        me=identity(),
        config=CONFIG,
        language=languages.preference(),
        density=languages.density(),
        connection=settings.connection(CONFIG),
        tracked=track,
        pending=head != track,
    )


def commit_events(changes: dict, parents: list, subject: str) -> str:
    if not parents[0]:
        changes["board-format.json"] = storage.object_id(
            git, {"format": "git-team-board", "version": 1}
        )
    # Older clients could merge the history but omit directory/people.
    # Repair missing projections in the next normal write, without new events.
    for parent in parents:
        if parent:
            _, _, repairs = member_state(REPO, parent)
            for path, oid in repairs.items():
                changes.setdefault(path, oid)
    tree = storage.write_tree(REPO, parents[0], changes)
    links = [arg for parent in parents if parent for arg in ("-p", parent)]
    return (
        git(
            "-c",
            "user.name=" + CONFIG["name"],
            "-c",
            "user.email=" + identity(),
            "commit-tree",
            tree,
            *links,
            "-m",
            subject,
        )
        .decode()
        .strip()
    )


def advance(head: str, new: str) -> None:
    # CAS also protects simultaneous edits from multiple Codex sessions.
    git("update-ref", "--no-deref", LOCAL, new, head)


def profile_files(seq: int) -> dict:
    profile = dict(
        kind="profile",
        id=secrets.token_hex(8),
        version=1,
        by=identity(),
        author=CONFIG["name"],
        seq=seq,
        note="成员登记",
        at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
    )
    blob = storage.object_id(git, profile)
    return {
        path: blob
        for path in [storage.event_path(profile), *storage.projection(profile)]
    }


def register_profile(same_account: bool, fields: dict) -> dict:
    # Never publish pending local work as a side effect of editing settings.
    if ref(LOCAL) != ref(TRACK):
        return dict(
            message="设置已保存，请先同步本地更改", synced=False, profile="pending"
        )
    for attempt in range(2):
        try:
            if not attempt:
                before = overview(ref(LOCAL), identity(), False, counts_only=True)
                expected = fields.get(
                    "expected_profile", before["directory"].get(identity())
                )
            pull(ref(LOCAL))
            head = ref(LOCAL)
            if head != ref(TRACK):
                return dict(
                    message="设置已保存，请先同步本地更改",
                    synced=False,
                    profile="pending",
                )
            current = overview(head, identity(), False, counts_only=True)[
                "directory"
            ].get(identity())
            if current == CONFIG["name"]:
                return dict(
                    message="设置已保存，成员信息已同步",
                    synced=True,
                    profile="unchanged",
                )
            # A new device or stale settings form must not overwrite another
            # device's registration. Retry against the original name only.
            if current and (not same_account or current != expected):
                return dict(
                    message="设置已保存，已保留团队显示名，请核对后再保存",
                    synced=True,
                    profile="different",
                )
            seq = int(datetime.now(timezone.utc).timestamp() * 1000000)
            if current:
                records, _, _ = member_state(REPO, head)
                seq = max(
                    seq,
                    1
                    + max(
                        e["seq"]
                        for e in records
                        if e["kind"] == "profile" and e["by"] == identity()
                    ),
                )
            subject = (
                "board: update member name" if current else "board: register member"
            )
            new = commit_events(profile_files(seq), [head], subject)
            # Advance only on success. A read-only Git account can still pull.
            push_commit(new)
            advance(head, new)
            git("update-ref", "--no-deref", TRACK, new)
            return dict(
                message="设置已保存，显示名已同步"
                if current
                else "设置已保存，成员已登记",
                synced=True,
                profile="updated" if current else "registered",
            )
        except (OSError, ValueError, subprocess.TimeoutExpired):
            if attempt:
                return dict(
                    message="设置已保存，成员登记未同步，请检查连接和仓库写权限",
                    synced=False,
                    profile="failed",
                )


def can_rebase(fields, task, project, history):
    """Compare only intended edits against a verified, previously seen state."""
    expected = fields["expected"]
    if not expected or task["conflict"] or task["archived"]:
        return False
    keys = reconciliation.PATCH.intersection(fields)
    if not keys or any(
        k in fields
        for k in ("owner", "parent", "depends_on", "resources", "files", "delivery")
    ):
        return False
    records = {e["id"]: e for e in history}
    if any(i not in records or records[i]["kind"] == "note" for i in expected):
        return False
    base_ids = reconciliation.ancestors(expected, records)
    base = make_card([e for e in history if e["id"] in base_ids], project)
    if (
        base["conflict"]
        or base["archived"]
        or sorted(expected) != sorted(h["id"] for h in base["heads"])
    ):
        return False
    final = project["stages"][-1]
    if base.get("review_id") != task.get("review_id") or (base["stage"] == final) != (
        task["stage"] == final
    ):
        return False
    before, now = base["heads"][-1], task["heads"][-1]
    protected = {"owner", "baseline", "adopted", "parent", "depends_on"}
    return all(
        reconciliation.value(before, k, records, history[0])
        == reconciliation.value(now, k, records, history[0])
        for k in keys | protected
    )


def latest_recipients(head: str, task: dict) -> list[str]:
    """Refresh CC for notes and unversioned CLI writes without rebasing the user's edits.

    Concurrent changes must keep the original parents for conflict detection.
    Only use a newer projection on a fast-forward. Offline/divergent writers
    address the recipients of their own revision.
    """
    try:
        remote, base = fetch_updates(head)
        if remote and remote != head and base == head:
            path = storage.card_path(task)
            blob = git("show", remote + ":" + path, optional=True)
            if blob:
                return validate_card(path, json.loads(blob))["cc"]
    except (OSError, ValueError, subprocess.TimeoutExpired):
        pass
    return task["cc"]


def retry_delay(attempt: int) -> None:
    time.sleep((25 + secrets.randbelow(100)) * (2**attempt) / 1000)


def edit(
    head: str, kind: str, fields: dict, receipt: dict | None = None, *, attempt: int = 0
) -> str:
    request = fields
    view = overview(head, identity(), False)
    if kind == "restore":
        view = with_archived_task(head, view, fields["task"])
    previous = []
    task = None
    key = secrets.token_hex(8)
    me = identity()
    require(me, "请在插件设置中配置身份")
    operation = kind
    require(
        "cc" not in fields or operation in ("create", "change"),
        "仅新建或编辑任务时可设置抄送人",
    )
    exclusive = operation == "move" or operation in workflow.DECISIONS
    if operation in workflow.DECISIONS:
        kind = "change"
        fields = {
            k: fields[k] for k in ("task", "expected", "note", "confirm") if k in fields
        }
        if operation == "approve" and not fields.get("note"):
            fields["note"] = languages.translate("验收通过", LANG)
    scope_edit = "goal" in fields or "criteria" in fields
    require(
        not scope_edit or operation in ("create", "change"),
        "请在任务编辑中修改交付目标",
    )
    for field in ("goal", "criteria"):
        if field in fields:
            require(isinstance(fields[field], str), "交付目标或验收标准格式错误")
            delivery.check_content(fields[field].encode())
    if operation == "move":
        # Dragging changes a stage only. Never claim, reassign or merge implicitly.
        kind = "change"
        require(fields.get("expected"), "任务状态已更新，请重新打开卡片核对")
        fields = {
            k: fields[k]
            for k in ("task", "expected", "stage", "note", "delivery")
            if k in fields
        }
        if not fields.get("note", "").strip():
            fields.update(
                automatic_note=True,
                note=languages.translate("进度阶段", LANG)
                + " → "
                + clean(fields["stage"], 24),
            )
    if operation in bundles.DECISIONS:
        kind = "change"
        label = "设为定稿" if operation == "baseline" else "确认采用"
        fields = dict(
            task=fields["task"],
            batch=fields["batch"],
            expected=fields["expected"],
            note=languages.translate(label, LANG),
        )
    if operation in bundles.REVISIONS:
        require("expected" in fields, "任务状态已更新，请重新打开卡片核对")
        kind = "change"
        label = "更新附件" if operation == "update-file" else "移除附件关联"
        fields = dict(
            task=fields["task"],
            batch=fields["batch"],
            resource=fields["resource"],
            files=fields.get("files", []),
            expected=fields["expected"],
            note=fields.get("note") or languages.translate(label, LANG),
        )
    uploads = []
    if kind in delivery.WRITES:
        kind = "change"
        if operation == "handoff" and "note" not in fields:
            fields = dict(
                fields, note=languages.translate("转交任务", languages.current())
            )
    if kind in discussion.WRITES:
        kind = "note"
        if operation in ("withdraw", "react"):
            fields = dict(
                fields, note="撤回评论" if operation == "withdraw" else "表情回应"
            )
    if kind in ("claim", "accept"):
        kind = "change" if kind == "claim" else "note"
        fields = dict(
            fields,
            owner=me,
            note=fields.get("note")
            or ("认领任务" if operation == "claim" else "已确认接手"),
        )
    event = dict(
        id=key,
        version=1,
        kind=kind,
        by=me,
        author=CONFIG["name"],
        seq=max(
            [0]
            + [t["seq"] for t in view["tasks"]]
            + [m["seq"] for m in view["inbox"]]
            + [int(datetime.now(timezone.utc).timestamp() * 1000000)]
        )
        + 1,
        at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
    )
    recipients = {settings.address(a) for a in fields.get("notify", [])}
    if kind in ("read", "file", "unfile"):
        ids = {
            e["id"]
            for e in view["inbox"]
            if (
                not e["read"] if kind == "read" else e["archived"] == (kind == "unfile")
            )
        }
        if fields.get("message") != "all":
            ids &= {fields["message"]}
        elif kind == "read" and "selected" in fields:
            ids.intersection_update(fields["selected"])
        elif kind == "read" and fields.get("project"):
            library.project_for(view, fields["project"])
            targets = {
                t["id"]
                for t in [*view["tasks"], *view["archived_links"]]
                if t["project"] == fields["project"]
            }
            ids.intersection_update(
                e["id"]
                for e in view["inbox"]
                if not e["archived"] and e.get("task", e["id"]) in targets
            )
        require(ids, "没有符合条件的消息")
        event["messages"] = sorted(ids)[:10000]
        if receipt is not None and fields.get("paged"):
            receipt["affected"] = event["messages"]
    elif kind == "message":
        require(recipients, "请指定收件人")
        event.update(note=note_text(fields["note"]), to=sorted(recipients))
    elif kind == "assignment-mode":
        project = library.project_for(view, fields["project"])
        library.authorize(project, "role")
        require(fields["mode"] in ("strict", "open"), "无效的分配模式")
        event.update(project=project["id"], mode=fields["mode"], note="任务分配模式")
    elif kind in library.KINDS:
        library.populate(event, fields, view, git)
        if (
            kind == "role"
            and event["subject"] != "*"
            and event["role"] != "inherit"
            and "display_name" in fields
        ):
            name = fields["display_name"]
            event["display_name"] = directory.display_name(name) if name else ""
    elif kind == "project":
        name = clean(fields["name"])
        require(not any(p["name"] == name for p in view["projects"]), "同名项目已存在")
        event.update(name=name, stages=stages_of(fields.get("stages", list(STAGES))))
    else:
        editing = operation == "change" and (
            "title" in fields or "description" in fields
        )
        if editing:
            require("expected" in fields, "编辑任务前请先读取任务并核对版本")
            if "title" in fields:
                event["title"] = clean(fields["title"])
            if "description" in fields:
                event["description"] = note_text(fields["description"], empty=True)
                delivery.check_content(event["description"].encode())
            if not fields.get("note"):
                labels = [
                    languages.translate(label, LANG)
                    for key, label in (
                        ("title", "任务标题"),
                        ("description", "任务描述"),
                    )
                    if key in fields
                ]
                fields = dict(
                    fields,
                    note=languages.translate("更新任务", LANG)
                    + " · "
                    + " / ".join(labels),
                    automatic_note=True,
                )
        if operation == "change" and scope_edit and not fields.get("note"):
            fields = dict(
                fields,
                note=languages.translate("更新交付目标与验收标准", LANG),
                automatic_note=True,
            )
        if operation == "change" and "cc" in fields and not fields.get("note"):
            fields = dict(
                fields,
                note=languages.translate("更新抄送人", LANG),
                automatic_note=True,
            )
        event["note"] = note_text(fields.get("note", ""), empty=kind == "create")
        # Keep automatic field summaries in the activity log without displacing handoffs.
        if (
            kind == "change"
            and fields.get("automatic_note") is True
            and not fields.get("delivery")
        ):
            event["automatic_note"] = True
        if kind == "create":
            project = next(
                (p for p in view["projects"] if p["id"] == fields["project"]), None
            )
            require(project, "找不到项目")
            library.authorize(project, kind)
            event.update(
                title=clean(fields["title"]),
                project=project["id"],
                stage=project["stages"][0],
                owner=directory.resolve(
                    view, project, clean(fields.get("owner", ""), empty=True)
                ),
            )
        else:
            task = next((t for t in view["tasks"] if t["id"] == fields["task"]), None)
            require(task, "找不到任务")
            project = library.project_for(view, task["project"])
            library.authorize(project, kind)
            if editing:
                require(not task["completed"], "任务已完成，请先重新打开")
            if scope_edit:
                require(
                    workflow.reviewer(task, project, me),
                    "仅任务创建者或项目管理员可设置交付目标",
                )
                require(fields.get("expected"), "编辑任务前请先读取任务并核对版本")
                require(not task["completed"], "任务已完成，请先重新打开")
            if operation in workflow.DECISIONS:
                target = workflow.decide(operation, fields, task, project, me, event)
                fields = dict(fields, stage=target)
            if operation == "change" and "owner" in fields:
                fields = dict(
                    fields,
                    owner=directory.resolve(
                        view, project, clean(fields["owner"], empty=True)
                    ),
                )
            if operation in delivery.WRITES:
                require(not task["conflict"], "请先解决冲突")
                require(not task["completed"], "任务已完成，请先重新打开")
                if operation == "progress":
                    delivery.check_content(event["note"].encode())
                    action = fields["event"]
                    stage = workflow.transition(
                        task, project["stages"], me, action, fields.get("stage")
                    )
                    label = languages.translate(workflow.LABELS[action], LANG)
                    event.update(progress=action, note=f"{label} · {event['note']}")
                    fields = dict(fields, stage=stage, owner=me)
                    if action != "review" and not any(
                        fields.get("delivery", {}).values()
                    ):
                        fields.pop("delivery", None)
                elif operation in workflow.SUBMISSIONS:
                    target = (
                        workflow.suggest(project["stages"])["review"] or task["stage"]
                    )
                    fields = dict(fields, stage=target, owner=task["owner"])
                else:
                    owner = directory.resolve(view, project, fields["owner"])
                    require(owner, "请选择其他接手人")
                    require(owner != task["owner"] and owner != me, "请选择其他接手人")
                    fields = dict(fields, stage=task["stage"], owner=owner)
                fields["resources"] = sorted(
                    set(task["resources"]).union(fields.get("resources", []))
                )
            if operation == "claim":
                require(
                    not task["owner"]
                    and not task["conflict"]
                    and not task["completed"],
                    "此任务当前不可认领，请刷新看板",
                )
            if operation == "accept":
                handoff = task.get("handoff")
                require(
                    task["owner"] == me
                    and not task["conflict"]
                    and not task["completed"]
                    and handoff
                    and not handoff["accepted_at"]
                    and fields.get("assignment", handoff["id"]) == handoff["id"],
                    "当前没有可确认的交接，请刷新任务",
                )
                event["accepts"] = handoff["id"]
                recipients.add(handoff["by"])
            if kind != "note":
                responsible = (
                    project["role"] in ("owner", "admin")
                    or me == task["creator"]
                    or any(h["owner"] == me for h in task["heads"])
                )
                claim = (
                    kind == "change"
                    and not task["conflict"]
                    and not task["owner"]
                    and fields.get("owner", "").lower() == me
                )
                require(
                    responsible or (claim and not editing and "cc" not in fields),
                    "仅创建者和负责人可更新；未分配的任务可认领，其他成员可追加记录",
                )
                exclusive = exclusive or claim
                if "expected" in fields and sorted(fields["expected"]) != sorted(
                    h["id"] for h in task["heads"]
                ):
                    previous = history_for(head, task["id"])
                    require(
                        (
                            operation == "move"
                            or (
                                operation == "change"
                                and fields.get("merge_disjoint") is True
                            )
                        )
                        and can_rebase(fields, task, project, previous),
                        "任务状态已更新，请重新打开卡片核对",
                    )
            if operation == "move":
                stages = project["stages"]
                target = fields["stage"]
                require(not task["conflict"], "请先解决冲突")
                require(target in stages, "阶段不存在")
                require(target != task["stage"], "任务状态已更新，请重新打开卡片核对")
                if target != stages[0]:
                    require(not task["blocked"], "请先完成前置任务或解决关联问题")
                review = workflow.suggest(stages)["review"]
                if task["stage"] == review and target != stages[-1]:
                    require(not fields.get("automatic_note"), "填写退回原因")
                if target == review:
                    require(
                        task["children_done"] == len(task["children"]),
                        "请先完成全部子任务",
                    )
            if operation == "progress":
                # An ordinary update appends a note without creating competing heads.
                if (
                    task["owner"] == me
                    and stage == task["stage"]
                    and fields["resources"] == sorted(task["resources"])
                    and "delivery" not in fields
                ):
                    kind = event["kind"] = "note"
            event["task"] = task["id"]
            recipients.update(h["owner"] for h in task["heads"])
            recipients.add(task["creator"])
            if operation in workflow.DECISIONS:
                previous = previous or history_for(head, task["id"])
                submission = next(
                    (
                        e
                        for e in previous
                        if e["id"] == event["reviewed"] and e.get("submitted")
                    ),
                    None,
                )
                require(submission, "请先查看最新提交的验收记录")
                recipients.add(submission["by"])
            # Reactions, withdrawals and comment edits keep their own notification rules.
            if kind == "note" and (
                operation not in discussion.WRITES or operation == "comment"
            ):
                copied = (
                    latest_recipients(head, task) if operation == "note" else task["cc"]
                )
                if copied:
                    event["cc"] = copied
            previous = previous or history_for(head, task["id"])
            if operation == "change" and (editing or task["conflict"]):
                records = {e["id"]: e for e in previous}
                versions = [
                    delivery.task_text(records, previous[0], h) for h in task["heads"]
                ]
                for i, name in enumerate(("title", "description")):
                    if len({v[i] for v in versions}) > 1:
                        require(name in event, "请明确选择冲突后的标题和描述")
                if (
                    editing
                    and not task["conflict"]
                    and all(
                        event.get(k, versions[0][i]) == versions[0][i]
                        for i, k in enumerate(("title", "description"))
                    )
                ):
                    require(
                        any(
                            k in fields
                            for k in (
                                *planning.DEFAULTS,
                                "stage",
                                "owner",
                                "files",
                                "delivery",
                            )
                        )
                        or not fields.get("automatic_note"),
                        "任务内容没有变化",
                    )
            if operation in bundles.DECISIONS:
                bundles.decide(operation, fields, task, project, me, previous, event)

            require(bool(task["archived"]) == (kind == "restore"), "请先恢复归档任务")
            if operation in discussion.WRITES:
                discussion.prepare(
                    operation, event, fields, view, project["id"], previous, recipients
                )
                if operation == "comment" and fields.get("file"):
                    attachment = fields["file"]
                    upload = {
                        k: event[k] for k in ("seq", "at", "author", "version", "by")
                    }
                    upload.update(kind="upload", id=secrets.token_hex(8))
                    name = clean(attachment["name"], 200)
                    if any(
                        r["project"] == task["project"]
                        and not r["folder"]
                        and r["name"] == name
                        for r in view["library"]
                    ):
                        name = upload["id"][:8] + "-" + name[-191:]
                    library.populate(
                        upload,
                        dict(
                            project=task["project"],
                            name=name,
                            content=attachment["content"],
                        ),
                        view,
                        git,
                    )
                    check(upload)
                    event["attachments"].append(upload["id"])
                    uploads.append(upload)
            if kind in ("archive", "restore"):
                require(not task["conflict"], "请先解决冲突")
                if kind == "archive" and task["archive_impact"]:
                    require(
                        fields.get("allow_blocking") is True
                        and fields.get("impact", task["archive_impact"])
                        == task["archive_impact"],
                        "归档会使其他任务继续等待，请先完成或解除依赖。确认保留阻塞可使用 --allow-blocking · "
                        + ", ".join(task["archive_impact"][:10]),
                    )
                event.update(
                    parents=[h["id"] for h in task["heads"]],
                    stage=task["stage"],
                    owner=task["owner"],
                )
            if kind == "change":
                if task["conflict"]:
                    require(
                        "owner" in fields and "stage" in fields,
                        "请明确选择冲突后的负责人和阶段",
                    )
                event.update(
                    parents=[e["id"] for e in task["heads"]],
                    stage=fields.get("stage", task["stage"]),
                    owner=clean(fields.get("owner", task["owner"]), empty=True).lower(),
                )
        if kind != "note":
            if (
                kind in ("create", "change")
                and event["owner"]
                and (
                    not task
                    or task["owner"] != event["owner"]
                    or any(h["owner"] != event["owner"] for h in task["heads"])
                )
            ):
                require(
                    library.effective_role(project, settings.address(event["owner"]))
                    != "viewer",
                    "该负责人是只读成员，请先调整项目角色",
                )
                require(
                    directory.eligible(project, event["owner"]),
                    "严格模式下只能分配给已列名的可写项目成员",
                )
                if event["owner"] != me and event["stage"] != project["stages"][-1]:
                    event["assigned"] = True
            if "cc" in fields:
                fields = dict(
                    fields,
                    cc=directory.resolve_cc(
                        view, project, fields["cc"], task["cc"] if task else ()
                    ),
                )
            if task and task["conflict"] and kind == "change":
                for k in planning.DEFAULTS:
                    if any(h[k] != task[k] for h in task["heads"]) and k not in fields:
                        raise ValueError("请明确选择有冲突的任务属性 · " + k)
            event.update(
                planning.fields(fields if kind in ("create", "change") else {}, task)
            )
            if kind == "change":
                finishing = (
                    event["stage"] == project["stages"][-1]
                    and event["stage"] != task["stage"]
                )
                submitting = operation in workflow.SUBMISSIONS or (
                    operation == "progress" and action == "review"
                )
                review_stage = workflow.suggest(project["stages"])["review"]
                if submitting:
                    require(fields.get("expected"), "请先读取最新任务再提交验收")
                    require(
                        event["stage"] != project["stages"][-1], "请先重新打开末列任务"
                    )
                elif (
                    task["review_id"]
                    and event["stage"] == task["stage"] == review_stage
                ):
                    # An edit supersedes the submitted version. Do not leave an
                    # unreviewable card in the project's review column.
                    event["stage"] = workflow.return_stage(task, project["stages"])
                if event["stage"] == project["stages"][-1] and (
                    finishing or task["conflict"]
                ):
                    require(
                        operation == "approve", "请先提交验收，由创建者或管理员确认完成"
                    )
                if (
                    review_stage
                    and event["stage"] == review_stage
                    and task["stage"] != review_stage
                ):
                    require(submitting, "请使用提交验收并填写验证记录")
                passing = (
                    event["owner"]
                    and event["owner"] != task["owner"]
                    and event["owner"] != me
                )
                if (
                    submitting
                    or operation == "handoff"
                    or "delivery" in fields
                    or passing
                ):
                    if submitting:
                        intent = "review"
                    elif operation == "progress":
                        intent = action
                    elif passing:
                        intent = "handoff"
                    else:
                        intent = "update"
                    uploads = delivery.attach(
                        event, fields, view, project["id"], intent, git, check
                    )
                    if submitting:
                        workflow.submission(task, fields, event)
            if operation in bundles.REVISIONS:
                ids, original, path = bundles.revision_target(
                    previous, view["library"], task, fields
                )
                delivery.check_content(event["note"].encode())
                event["note"] = note_text(event["note"] + " · " + path)
                event["base_batch"] = fields["batch"]
                target = original["id"]
                if operation == "update-file":
                    require(
                        isinstance(fields["files"], list) and len(fields["files"]) == 1,
                        "请选择一个附件",
                    )
                    uploads = delivery.upload_files(
                        event,
                        fields["files"],
                        view,
                        project["id"],
                        git,
                        check,
                        replacement=path,
                    )
                    require(
                        uploads[0]["blob"] != original["blob"],
                        "文件内容未变化，无需更新",
                    )
                    ids[ids.index(target)] = uploads[0]["id"]
                    event["replaces"] = target
                else:
                    ids.remove(target)
                    event["unlinked"] = target
                event["attachments"] = ids
                event["resources"] = sorted(set(event["resources"]) - {target})
                if receipt is not None:
                    receipt.update(
                        task=task["id"],
                        batch=event["id"],
                        base_batch=fields["batch"],
                        attachments=ids,
                        resource=target,
                        path=path,
                    )
            if operation in ("create", "change") and fields.get("files"):
                require("delivery" not in fields, "无效的附件")
                delivery.check_content(event["note"].encode())
                uploads = delivery.upload_files(
                    event,
                    fields["files"],
                    view,
                    project["id"],
                    git,
                    check,
                    fields.get("relative_paths"),
                )
                event["attachments"] = [item["id"] for item in uploads]
                if "delivery" in event:
                    event["delivery"]["attachments"] = event["attachments"]
            if uploads:
                event["resources"] = sorted(
                    set(event["resources"]).union(u["id"] for u in uploads)
                )
            if event["parent"]:
                parent = next(
                    (t for t in view["tasks"] if t["id"] == event["parent"]), None
                )
                if parent:
                    recipients.update([parent["creator"], parent["owner"]])
        copied = event.get("cc", [])
        # An unversioned CLI change keeps its original state for reconciliation.
        # Record the actual CC audience separately only when it has since changed.
        if (
            operation == "change"
            and "expected" not in fields
            and "cc" not in fields
            and not fields.get("owner")
            and not fields.get("files")
        ):
            copied = latest_recipients(head, task)
            if copied != event.get("cc", []):
                event["copied"] = copied
        recipients.update(copied)
        recipients.add(event.get("owner", ""))
        event["to"] = sorted(recipients - {"", me})
    check(event)
    blob = storage.object_id(git, event)
    changes = {
        path: blob for path in [storage.event_path(event), *storage.projection(event)]
    }
    for upload in uploads:
        oid = storage.object_id(git, upload)
        for path in [storage.event_path(upload), *storage.projection(upload)]:
            changes[path] = oid
        changes[library.blob_path(upload)] = upload["blob"]
    if kind == "upload":
        changes[library.blob_path(event)] = event["blob"]
    if kind in ("create", "change", "note", "archive", "restore"):
        card = make_card(previous + [event], project)
        if kind in ("create", "change", "restore"):
            validation_view = (
                dict(view, library=view["library"] + uploads) if uploads else view
            )
            planning.validate_change(card, task, project, validation_view)
        write_card(changes, card, task)
    if me not in view["directory"]:
        changes.update(profile_files(event["seq"]))
    new = commit_events(changes, [head], f"board: {operation} {event.get('task', key)}")
    # Never queue a failed claim (including implicit start) or drop for
    # replay. The first fast-forward push wins across independent profiles.
    if exclusive:
        try:
            push_commit(new)
        except (OSError, ValueError, subprocess.TimeoutExpired):
            if operation in workflow.DECISIONS:
                raise ValueError("未确认验收结果，请同步后检查任务记录") from None
            # A competing push may affect only another card. Recheck the
            # exact original heads and permissions before rebuilding the edit.
            # Never retry a possibly accepted write against changed heads.
            if attempt < 2:
                try:
                    pull(head)
                    latest = ref(LOCAL)
                except (OSError, ValueError, subprocess.TimeoutExpired):
                    latest = head
                if latest != head:
                    current = next(
                        (
                            t
                            for t in overview(latest, me, False)["tasks"]
                            if t["id"] == task["id"]
                        ),
                        None,
                    )
                    if current and current["heads"] == task["heads"]:
                        retry_delay(attempt)
                        return edit(
                            latest, operation, request, receipt, attempt=attempt + 1
                        )
                    if (
                        operation != "move"
                        and current
                        and current["owner"]
                        and current["owner"] != me
                    ):
                        raise ValueError("此任务当前不可认领，请刷新看板") from None
            if operation != "move":
                raise ValueError("认领未确认，请同步后核对负责人") from None
            raise ValueError("未能确认移动，请同步后检查任务状态") from None
    advance(head, new)
    if exclusive:
        git("update-ref", "--no-deref", TRACK, new)
    if receipt is not None and operation in ("create", "change") and uploads:
        receipt.update(
            task=event.get("task", key),
            attachments=[item["id"] for item in uploads],
            files=[
                {k: item[k] for k in ("id", "name", "size", "sha256")}
                for item in uploads
            ],
        )
    if receipt is not None and operation == "update-file":
        receipt["replacement"] = uploads[0]["id"]
    if receipt is not None and (
        operation in workflow.DECISIONS or event.get("submitted")
    ):
        receipt.update(
            stage=event["stage"],
            decision=event.get("decision", "submitted"),
            completed=operation == "approve",
        )
    if receipt is not None and operation in delivery.WRITES:
        if operation == "progress":
            receipt.update(progress=action, stage_changed=task["stage"] != stage)
        evidence = event.get("delivery", {})
        receipt.update(
            task=event["task"],
            operation=operation,
            stage=event.get("stage", task["stage"]),
            owner=event.get("owner", task["owner"]),
            attachments=evidence.get("attachments", []),
            commits=evidence.get("commits", []),
        )
    return key


def write_card(changes: dict, card: dict, old: dict | None) -> None:
    if old:
        changes[storage.card_path(old)] = None
        if old["archived"]:
            changes[planning.archive_path(old["id"])] = None
    changes[storage.card_path(card)] = storage.object_id(git, card)
    if card["archived"]:
        changes[planning.archive_path(card["id"])] = storage.object_id(
            git, planning.archive_link(card)
        )


def fetch_updates(head: str) -> tuple[str | None, str]:
    advertised = git("ls-remote", "--heads", CONFIG["url"], REMOTE).decode().split()
    if not advertised:
        require(not ref(TRACK), "远端看板分支已被移除，请先与团队核对")
        return "", ""
    if advertised[0] == ref(TRACK) and head:
        return None, head
    git(
        "fetch",
        "--no-tags",
        "--no-recurse-submodules",
        "--no-write-fetch-head",
        CONFIG["url"],
        f"{REMOTE}:refs/team-board/incoming",
    )
    remote = ref("refs/team-board/incoming")
    require(
        git("ls-tree", remote, "--", "board-format.json")
        and json.loads(git("show", remote + ":board-format.json"))
        == {"format": "git-team-board", "version": 1},
        "指定分支已有其他内容，请使用专用看板分支",
    )
    base = (
        git("merge-base", head, remote, optional=True).decode().strip()
        if head and head != remote
        else head
    )
    if base and remote != base:
        require(
            not git(
                "diff-tree",
                "--no-commit-id",
                "-r",
                "--no-renames",
                "--diff-filter=MDT",
                base,
                remote,
                "--",
                "history/",
            ),
            "远端改写了历史事件，已保留本地数据",
        )
    return remote, base


def pull(head: str) -> str:
    remote, base = fetch_updates(head)
    if remote is None:
        return "已检查远端看板"
    if not remote:
        return "远端暂无看板，首次推送将创建分支"
    if head != remote and base != remote:
        if not head or base == head:
            overview(remote, identity(), False)
            advance(head, remote)
        else:
            advance(head, merge(head, remote))
    git("update-ref", "--no-deref", TRACK, remote)
    if any(t["conflict"] for t in overview(ref(LOCAL), identity(), False)["tasks"]):
        return "已拉取，存在并发修改，请确认冲突任务的负责人和阶段"
    return "已拉取团队看板"


def merge(head: str, remote: str) -> str:
    """Union immutable events, regenerating only cards affected by incoming events."""
    changes = {}
    delta = git(
        "diff-tree",
        "-r",
        "--no-renames",
        "--no-commit-id",
        "--raw",
        "--no-abbrev",
        head,
        remote,
        "--",
        "history/",
    )
    for line in delta.decode().splitlines():
        info, path = line.split("\t", 1)
        *_, oid, status = info.split()
        if status == "D":
            continue
        require(
            status == "A"
            and re.fullmatch(
                "history/[a-f0-9]{2}/[a-f0-9]{16}/[0-9-]{7}/[a-f0-9]{16}\\.json", path
            ),
            "远端事件被改写",
        )
        changes[path] = oid
    incoming = list(storage.values(git, changes))
    current = overview(head, identity(), True)
    projects = {p["id"]: p for p in current["projects"]}
    cards = {t["id"]: t for t in current["tasks"]}
    affected = {}
    for path, blob, event in incoming:
        check(event)
        require(storage.event_path(event) == path, "错误的事件路径")
        for filename in storage.projection(event):
            changes[filename] = blob
        if event["kind"] == "upload":
            changes[library.blob_path(event)] = event["blob"]
        elif event["kind"] == "project":
            projects[event["id"]] = project_record(event)
        elif event["kind"] in ("create", "change", "note", "archive", "restore"):
            tid = event.get("task", event["id"])
            affected.setdefault(tid, []).append(event)
    paths = {}
    folders = [f"history/{tid[:2]}/{tid}/" for tid in affected if tid in cards]
    for start in range(0, len(folders), 500):
        paths.update(storage.files(git, head, *folders[start : start + 500]))
    for _, _, event in storage.values(git, paths):
        affected[event.get("task", event["id"])].append(event)
    for tid, history in affected.items():
        history.sort(key=order)
        card = make_card(history, projects[history[0]["project"]])
        write_card(changes, card, cards.get(tid))
    return commit_events(changes, [head, remote], "board: merge team updates")


def action(kind: str, fields: dict) -> dict:
    if settings.load() != CONFIG:
        connect()
    if "connection" in fields:
        require(
            fields["connection"] == settings.connection(CONFIG),
            "连接已切换，请刷新看板",
        )
    if kind == "pin":
        require(re.fullmatch("[0-9a-f]{16}", fields["project"]), "找不到项目")
        return dict(
            pins=languages.pins(
                settings.connection(CONFIG), fields["project"], fields["pinned"]
            )
        )
    if kind in ("language", "density"):
        languages.save(fields[kind], kind)
        return {kind: fields[kind]}
    if kind == "configure":
        previous = settings.connection(CONFIG)
        settings.save(fields)
        connect()
        same_account = previous == settings.connection(CONFIG)
    require(REPO, "请先配置插件的 Git 仓库")
    # Serialise the pull/merge/push transaction across CLI and UI processes.
    with (REPO / "board.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if kind == "configure":
            return register_profile(same_account, fields)
        result = dispatch(kind, fields)
    if kind in ("sync", "watch-alerts") and "alerts" in result:
        alerts.deliver(settings.connection(CONFIG), result["alerts"])
    return result


def with_archived_task(head, view, tid):
    """Expand one archived card without loading unrelated archived heads."""
    require(re.fullmatch("[0-9a-f]{16}", tid), "无效任务编号")
    if any(c["id"] == tid for c in view["tasks"]):
        return view
    link = next((c for c in view["archived_links"] if c["id"] == tid), None)
    if link:
        path = storage.card_path(link)
        files = storage.files(git, head, path)
    else:
        matches = [
            k
            for k in archive_list.index(git, head).files
            if k.endswith("/" + tid + ".json")
        ]
        require(len(matches) == 1, "找不到任务")
        files = storage.files(git, head, matches[0])
    require(len(files) == 1, "找不到任务")
    path, _, raw = next(storage.values(git, files))
    card = validate_card(path, raw)
    require(card["id"] == tid and card["archived"], "任务路径错误")
    others = [t.copy() for t in view["archived_links"] if t["id"] != tid]
    planning.summarize(
        [card], others + [c.copy() for c in view["tasks"]], view["projects"]
    )
    return dict(view, tasks=[*view["tasks"], card], archived_links=others)


def task_context(head: str, tid: str):
    history = history_for(head, tid)
    view = with_archived_task(
        head, overview(head, identity(), False, counts_only=True), tid
    )
    result = delivery.context(view, tid, discussion.detail(history))
    result.update(me=identity(), revision=head, pending=head != ref(TRACK))
    return result, view


def publish_archive(head, changes, subject):
    # The new commit is unreachable locally until the remote accepts it.
    # No failed archive or settings write can be replayed by ordinary sync.
    new = commit_events(changes, [head], subject)
    push_commit(new)
    advance(head, new)
    git("update-ref", "--no-deref", TRACK, new)
    return new


def archive_batch(head, batch, policies, now):
    changes = {}
    folders = [f"history/{t['id'][:2]}/{t['id']}/" for t in batch]
    histories = {t["id"]: [] for t in batch}
    for _, _, e in storage.values(git, storage.files(git, head, *folders)):
        histories[e.get("task", e["id"])].append(e)
    for task in batch:
        rule = policies[task["project"]]
        event = auto_archive.event(
            task,
            rule,
            CONFIG,
            now,
            languages.translate("自动归档", languages.current()),
        )
        events = sorted(histories[task["id"]], key=order)
        card = make_card(events + [event], rule)
        require(
            card["archived"] and card["stage"] == rule["stages"][-1],
            "任务状态已更新，请重新打开卡片核对",
        )
        changes[storage.event_path(event)] = storage.object_id(git, event)
        write_card(changes, card, task)
    return publish_archive(
        head, changes, f"board: auto-archive {len(batch)} completed tasks"
    )


def change_retention(head, project, days, now):
    require(type(days) is int and days in auto_archive.DAYS, "无效的自动归档周期")
    if days == project["archive_days"]:
        return head
    event = dict(
        id=secrets.token_hex(8),
        kind="archive-policy",
        project=project["id"],
        version=1,
        author=CONFIG["name"],
        by=identity(),
        days=days,
        note="自动归档",
        at=now.isoformat(timespec="seconds"),
        seq=max(project["archive_seq"] + 1, int(now.timestamp() * 1000000)),
    )
    check(event)
    oid = storage.object_id(git, event)
    return publish_archive(
        head,
        {p: oid for p in [storage.event_path(event), *storage.projection(event)]},
        "board: update automatic archiving",
    )


def retention(fields, scheduled=False):
    """Run under the same repository lock as normal UI and CLI edits."""
    head = ref(LOCAL)
    if scheduled:
        if not head or head != ref(TRACK):
            return {}
        local = overview(head, identity(), False, counts_only=True)
        rules = auto_archive.enabled(local)
        if not any(
            auto_archive.authorized(p) for p in local["projects"]
        ) or not auto_archive.ready(REPO, rules, auto_archive.utc_now()):
            return {}
    for attempt in range(3):
        require(head == ref(TRACK), "请先同步本地更改，再进行自动归档")
        try:
            pull(head)
        except (ValueError, OSError, subprocess.TimeoutExpired):
            raise ValueError("无法核对最新状态，请联网后重试") from None
        head = ref(LOCAL)
        require(head and head == ref(TRACK), "请先同步本地更改，再进行自动归档")
        view = overview(head, identity(), False, counts_only=True)
        now = auto_archive.utc_now()
        result = dict(revision=head, synced=True, archived=0, message="已检查自动归档")
        if scheduled:
            policies = auto_archive.enabled(view)
        else:
            project = library.project_for(view, fields["project"])
            result.update(project=project["id"], days=project["archive_days"])
            if "days" in fields or fields.get("run"):
                require(
                    auto_archive.authorized(project),
                    "只有项目创建者或管理员可以管理自动归档",
                )
            if "days" in fields:
                require(
                    fields.get("expected_rule", project["archive_rule"])
                    == project["archive_rule"],
                    "自动归档设置已更新，请刷新后重试",
                )
                try:
                    new = change_retention(head, project, fields["days"], now)
                except (OSError, subprocess.TimeoutExpired, ValueError):
                    raise ValueError("自动归档设置未确认，请刷新后核对") from None
                return dict(
                    result,
                    revision=new,
                    days=fields["days"],
                    message="已保存自动归档设置",
                )
            policies = {project["id"]: project} if project["archive_days"] else {}
        selected = auto_archive.candidates(view, policies, now) if policies else []
        batch = selected[: auto_archive.BATCH]
        result.update(eligible=len(selected), more=len(selected) > len(batch))
        if not scheduled and not fields.get("run"):
            if fields.get("preview"):
                result["items"] = [dict(id=t["id"], title=t["title"]) for t in batch]
            return result
        if batch:
            try:
                new = archive_batch(head, batch, policies, now)
            except (OSError, subprocess.TimeoutExpired, ValueError):
                if attempt == 2:
                    raise ValueError("自动归档未确认，请同步后核对") from None
                retry_delay(attempt)
                head = ref(LOCAL)
                continue
            result.update(revision=new, archived=len(batch), message="自动归档已同步")
        if scheduled and not result["more"]:
            auto_archive.checkpoint(REPO, policies, now)
        return result


def scheduled_archive():
    if settings.load() != CONFIG:
        connect()
    if not REPO:
        return
    with (REPO / "board.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            retention({}, scheduled=True)
        except (
            OSError,
            ValueError,
            TypeError,
            KeyError,
            IndexError,
            subprocess.TimeoutExpired,
        ):
            # Retry only a fresh scan, never the failed write.
            policies = auto_archive.enabled(
                overview(ref(LOCAL), identity(), False, counts_only=True)
            )
            auto_archive.checkpoint(REPO, policies, auto_archive.utc_now(), retry=True)
            raise


def dispatch(kind: str, fields: dict) -> dict:
    head = ref(LOCAL)
    if kind == "move":
        try:
            pull(head)
        except (OSError, ValueError, subprocess.TimeoutExpired):
            raise ValueError("无法核对最新状态，请联网后再移动") from None
        key = edit(ref(LOCAL), kind, fields)
        return dict(
            id=key, synced=True, revision=ref(LOCAL), message="任务已移动并同步"
        )
    if kind == "auto-archive":
        return retention(fields)
    if kind == "alerts":
        return alerts.configure(settings.connection(CONFIG), fields.get("options"))
    if kind == "watch-alerts":
        key = settings.connection(CONFIG)
        prefs = alerts.preferences(alerts.read(key))
        if fields.get("hidden"):
            # A hidden tab never pushes local writes. A detached listener takes precedence.
            if (
                not prefs["desktop"]
                or prefs["background"]
                or alerts.recently_visible(key)
            ):
                return dict(
                    alerts=dict(
                        desktop=prefs["desktop"], background=prefs["background"]
                    )
                )
        elif not prefs["background"]:
            return {}
        pull(head)
        latest = ref(LOCAL)
        view = overview(latest, identity(), False, counts_only=True)
        return dict(
            alerts=alerts.scan(
                key,
                view["inbox_tree"],
                partial(collect_alerts, view),
                False,
                languages.current(),
            )
        )
    # A CLI handoff should not silently supersede a teammate's new assignment.
    if (
        head
        and "expected" not in fields
        and (
            kind in (*delivery.WRITES, *bundles.REVISIONS)
            or (
                kind == "change"
                and (
                    fields.get("files")
                    or "title" in fields
                    or "description" in fields
                    or "cc" in fields
                    or "goal" in fields
                    or "criteria" in fields
                )
            )
        )
    ):
        cached = next(
            (
                card
                for card in overview(head, identity(), False)["tasks"]
                if card["id"] == fields["task"]
            ),
            None,
        )
        if cached:
            fields = dict(
                fields,
                expected=[h["id"] for h in cached["heads"]],
                merge_disjoint=kind == "change",
            )
    if (
        kind
        in (
            "claim",
            "accept",
            "archive",
            "restore",
            *workflow.DECISIONS,
            *bundles.DECISIONS,
            *bundles.REVISIONS,
            *delivery.WRITES,
            *discussion.WRITES,
        )
        or (kind == "change" and ("expected" in fields or "cc" in fields))
        or (kind in ("create", "change") and fields.get("owner"))
        or (kind == "create" and fields.get("cc"))
        or kind in ("role", "assignment-mode")
        or (kind in ("create", "change") and fields.get("files"))
    ):
        # Recheck the live assignment under the same lock as the write.
        try:
            pull(head)
        except (OSError, ValueError, subprocess.TimeoutExpired):
            if (
                kind in ("role", "assignment-mode", "handoff", *workflow.DECISIONS)
                or fields.get("cc")
                or (
                    kind in ("create", "change")
                    and fields.get("owner")
                    and (
                        kind == "create"
                        or not any(
                            c["id"] == fields["task"] and c["owner"] == fields["owner"]
                            for c in overview(head, identity(), False)["tasks"]
                        )
                    )
                )
            ):
                raise ValueError("无法核对成员权限，请联网后重试") from None
            if kind in (
                "claim",
                "accept",
                "progress",
                *bundles.DECISIONS,
                *bundles.REVISIONS,
            ):
                raise ValueError("无法核对最新负责人，请联网后重试") from None
        head = ref(LOCAL)
    if kind == "detail":
        stale = fields.get("revision", head) != head
        require(
            not stale or fields.get("opening") is True, "本地看板已变化，请刷新后重试"
        )
        ctx, _ = task_context(head, fields["task"])
        result = {k: ctx[k] for k in ("history", "comments", "batches", "workflow")}
        if ctx["task"]["archived"]:
            result["archivedCard"] = ctx["task"]
        # Opening a card can race the initial background pull. Serve matching
        # metadata only on a stale open. Never refresh a draft's expected heads.
        if stale:
            result["board"] = snapshot(
                False,
                compact=True,
                paged=fields.get("paged", False),
            )
        return result
    if "revision" in fields and kind not in (
        *workflow.DECISIONS,
        *workflow.SUBMISSIONS,
        *discussion.WRITES,
        *bundles.REVISIONS,
        "sync",
        "push",
        "pull",
        "project",
        "note",
        "change",
        "accept",
        "claim",
        "archive",
        "restore",
        "message",
        "mail",  # Reads one immutable inbox ID for the current recipient.
        "create",
    ):
        require(fields["revision"] == head, "本地看板已变化，请刷新后重试")
    if kind in ("mail-page", "archive-page"):
        return list_page(head, kind, fields)
    if kind == "report":
        return reports.build(git, head, overview(head, identity(), True), fields)
    if kind in ("download", "preview"):
        items = overview(head, identity(), False)["library"]
        rid = fields["resource"]
        content = library.download(head, items, rid, git)
        if kind == "download":
            return content
        import preview

        item = next(e for e in items if e["id"] == rid)
        result = preview.render(item["name"], content, fields.get("page"))
        if (
            fields.get("interactive")
            and item["name"].lower().endswith((".html", ".htm"))
            and "connection" in fields
            and result["kind"] == "text"
        ):
            import prototypes

            tid = fields.get("task")
            if not tid and item.get("source_path"):
                tid = next(
                    (
                        t["id"]
                        for t in overview(head, identity(), False)["tasks"]
                        if rid in t.get("resources", [])
                    ),
                    None,
                )
            if tid:
                result["_prototype"] = prototypes.manifest(
                    rid, history_for(head, tid), items, fields.get("batch")
                )
        return dict(
            id=rid,
            name=item["name"],
            size=len(content),
            **result,
        )
    if kind == "bundle":
        ctx, view = task_context(head, fields["task"])
        return bundles.archive(ctx, view["library"], fields.get("batch", "all"), git)
    if kind == "brief":
        ctx, _ = task_context(head, fields["task"])
        return dict(text=brief.prompt(ctx, fields.get("lang", LANG)))
    if kind == "mail":
        return {
            "body": next(
                (
                    e["note"]
                    for e in overview(head, identity(), False)["inbox"]
                    if e["id"] == fields["message"]
                ),
                "",
            )
        }
    if kind == "pull":
        return dict(message=pull(head))
    if kind in ("sync", "push"):
        result = synchronize()
        if fields.get("paged") and result["synced"]:
            view = overview(result["revision"], identity(), False, counts_only=True)
            tree = view["inbox_tree"]
            if fields.get("alerts") in ("visible", "hidden"):
                try:
                    result["alerts"] = alerts.scan(
                        settings.connection(CONFIG),
                        tree,
                        partial(collect_alerts, view),
                        fields["alerts"] == "visible",
                        fields.get("lang", LANG),
                    )
                except (
                    OSError,
                    ValueError,
                    KeyError,
                    TypeError,
                    subprocess.TimeoutExpired,
                ):
                    # A local alert failure must not turn successful Git sync into a failed edit.
                    result["alerts"] = {"warning": "提醒检查失败，请查看收件箱"}
            if tree:
                message_job(REPO, tree, identity())
        return result
    require(
        kind
        in (
            *library.KINDS,
            *workflow.DECISIONS,
            "assignment-mode",
            *bundles.DECISIONS,
            *bundles.REVISIONS,
            *delivery.WRITES,
            *discussion.WRITES,
            "accept",
            "claim",
            "project",
            "create",
            "change",
            "note",
            "message",
            "read",
            "file",
            "unfile",
            "archive",
            "restore",
        ),
        "未知操作",
    )
    receipt = {}
    key = edit(head, kind, fields, receipt)
    saved_head = (
        ref(LOCAL)
        if kind in ("read", "file", "unfile")
        and fields.get("paged")
        and fields.get("revision") == head
        else None
    )
    # Delivery may fail after commit. Never ask the caller to replay the edit.
    result = dict(id=key, **receipt, **synchronize(saved=True))
    if saved_head and result["revision"] == saved_head:
        result["unread"] = unread_count(overview(saved_head, identity(), False))
    if kind in discussion.WRITES and "connection" in fields:
        result["detail"] = discussion.detail(history_for(ref(LOCAL), fields["task"]))
    return result


def push_commit(head: str) -> None:
    git(
        "push",
        "--no-follow-tags",
        "--recurse-submodules=no",
        CONFIG["url"],
        f"{head}:{REMOTE}",
    )


def synchronize(saved: bool = False) -> dict:
    try:
        for attempt in range(3):
            pull(ref(LOCAL))
            head = ref(LOCAL)
            if head == ref(TRACK):
                break
            try:
                push_commit(head)
                git("update-ref", "--no-deref", TRACK, head)
                break
            except ValueError:
                if attempt == 2:
                    raise
                latest = (
                    git("ls-remote", "--heads", CONFIG["url"], REMOTE).decode().split()
                )
                if not latest or latest[0] == ref(TRACK):
                    raise
                retry_delay(attempt)
        message = (
            "已同步到 " + CONFIG["branch"] if head else "已连接，首次保存将创建看板分支"
        )
        if any(
            t["conflict"]
            for t in overview(head, identity(), False, counts_only=True)["tasks"]
        ):
            message += "，并发修改已保留，请确认标记的任务"
        return dict(message=message, synced=True, revision=head)
    except (
        ValueError,
        OSError,
        KeyError,
        TypeError,
        IndexError,
        subprocess.TimeoutExpired,
    ) as exc:
        prefix = "已保存到本地，" if saved else ""
        error = (
            "Git 连接超时" if isinstance(exc, subprocess.TimeoutExpired) else str(exc)
        )
        return dict(
            message=prefix + "同步失败，稍后重试 · " + error,
            synced=False,
            revision=ref(LOCAL),
        )


def main() -> None:
    global LANG
    first = argparse.ArgumentParser(add_help=False)
    first.add_argument("--lang", choices=languages.CHOICES)
    selected = first.parse_known_args()[0].lang
    LANG = selected if selected in ("zh-CN", "en") else languages.current()
    parser = argparse.ArgumentParser(
        prog="team-board",
        formatter_class=argparse.RawTextHelpFormatter,
        parents=[first],
    )

    commands = parser.add_subparsers(dest="command", required=True)
    alert_cmd = commands.add_parser("alerts")
    alerts.arguments(alert_cmd)
    updates = commands.add_parser("update")
    options = updates.add_mutually_exclusive_group()
    for name, help_text in (
        ("status", "查看本机插件版本与更新状态"),
        ("check", "仅检查 GitHub 最新代码"),
        ("enable", "开启自动更新"),
        ("disable", "关闭自动更新"),
    ):
        options.add_argument(
            "--" + name, dest="mode", action="store_const", const=name, help=help_text
        )
    commands.add_parser("language").add_argument("language", choices=languages.CHOICES)
    commands.add_parser("density").add_argument("density", choices=languages.DENSITIES)
    for name in ("pull", "push", "sync", "serve"):
        commands.add_parser(name)
    config = commands.add_parser("configure")
    urls = config.add_mutually_exclusive_group(required=True)
    urls.add_argument("--url", help="仓库地址，含令牌时建议改用 --url-stdin")
    urls.add_argument(
        "--url-stdin",
        action="store_true",
        help="从标准输入读取仓库地址，终端交互时隐藏输入",
    )
    for key in ("branch", "name", "email"):
        config.add_argument(
            "--" + key,
            required=key != "branch",
            default="codex/team-board" if key == "branch" else None,
        )
    inbox = commands.add_parser("inbox")
    inbox.add_argument("--unread", action="store_true")
    inbox.add_argument("--archived", action="store_true")
    for kind in ("read", "file", "unfile"):
        commands.add_parser(kind).add_argument("message")
    commands.choices["read"].add_argument("--project")
    commands.add_parser("ui", help="在浏览器中打开看板")
    report = commands.add_parser("report")
    report.add_argument("project")
    report.add_argument("--since", "--from")
    report.add_argument("--until", "--to")
    report.add_argument("--csv", action="store_true")
    report.add_argument("--cached", action="store_true")
    role = commands.add_parser("role")
    role.add_argument("project")
    role.add_argument("subject")
    role.add_argument("role", choices=library.ROLES)
    role.add_argument("--name", dest="display_name", help="项目内显示名")
    archive = commands.add_parser("auto-archive")
    archive.add_argument("project")
    options = archive.add_mutually_exclusive_group()
    options.add_argument(
        "--days", type=int, choices=auto_archive.DAYS, help="完成后保留天数，0 表示关闭"
    )
    options.add_argument(
        "--preview", action="store_true", help="预览本批符合条件的任务"
    )
    options.add_argument(
        "--run", action="store_true", help="立即按项目设置归档一批，最多 50 条"
    )
    mode = commands.add_parser("assignment-mode")
    mode.add_argument("project")
    mode.add_argument("mode", choices=["open", "strict"])
    people = commands.add_parser("members")
    people.add_argument("project")
    people.add_argument("--search", default="", help="按姓名或邮箱搜索")
    people.add_argument("--cached", action="store_true")
    roles = commands.add_parser("roles")
    roles.add_argument("project")
    roles.add_argument("--email", help="查询指定邮箱的实际角色，默认查自己")
    for op in ("library", "mkdir", "upload"):
        command = commands.add_parser(op)
        command.add_argument("project")
        location = (
            command.add_mutually_exclusive_group() if op == "library" else command
        )
        location.add_argument("--folder")
        if op == "library":
            location.add_argument("--task", help="仅列出任务直接关联的文件和文件夹")
        if op == "mkdir":
            command.add_argument("name")
        if op == "upload":
            command.add_argument("path", type=Path)
    get = commands.add_parser("download")
    get.add_argument("resource")
    get.add_argument("--output", type=Path, required=True)
    preview = commands.add_parser("preview")
    preview.add_argument("resource")
    for name in ("comments", "tree", *discussion.WRITES):
        cmd = commands.add_parser(name)
        cmd.add_argument("task")
        if name in ("comments", "tree"):
            cmd.add_argument("--cached", action="store_true", help="仅读取本地缓存")
        if name in ("withdraw", "edit-comment", "react"):
            cmd.add_argument("target", help="评论编号")
        if name in ("withdraw", "edit-comment"):
            cmd.add_argument("--version", help="核对当前评论版本")
        if name in ("comment", "edit-comment"):
            delivery.note_arguments(cmd, "--text", required=True)
        if name == "comment":
            cmd.add_argument("--reply-to", help="回复指定评论")
            cmd.add_argument("--file", type=Path, help="同时上传一个本地文件")
            cmd.add_argument("--resource", dest="resources", action="append")
            cmd.add_argument("--notify", action="append")
        if name == "react":
            cmd.add_argument("emoji", choices=discussion.EMOJI)
            cmd.add_argument("--remove", action="store_true", help="取消表情回应")
    show = commands.add_parser("show")
    focus = commands.add_parser("focus")
    focus.add_argument("--project")
    focus.add_argument("--filter", choices=collaboration.FILTERS)
    inbox.add_argument("--project")
    for op in ("accept", "claim"):
        quick = commands.add_parser(op)
        quick.add_argument("task")
        delivery.note_arguments(quick)
        if op == "accept":
            quick.add_argument("--assignment", help="核对本次交接编号")
    for read in (show, focus, inbox, commands.choices["library"], get, roles, preview):
        read.add_argument("--cached", action="store_true", help="仅读取本地缓存")
    show.add_argument("--archived", action="store_true")
    show.add_argument("--mine", action="store_true")
    show.add_argument("--project")
    show.add_argument("--task")
    show.add_argument("--parent")
    show.add_argument("--priority", type=str.upper, choices=planning.PRIORITIES)
    show.add_argument("--blocked", action="store_true")
    show.add_argument("--overdue", action="store_true")
    for name in (
        "project",
        "create",
        "note",
        "change",
        "message",
        "archive",
        "restore",
    ):
        cmd = commands.add_parser(name)
        if name == "archive":
            cmd.add_argument(
                "--allow-blocking",
                action="store_true",
                help="确认归档仍被依赖的未完成任务",
            )
        if name == "project":
            cmd.add_argument("name")
            cmd.add_argument("--stages", nargs="+")
        elif name == "create":
            cmd.add_argument("project")
            cmd.add_argument("title")
        elif name != "message":
            cmd.add_argument("task")
        if name in ("create", "change"):
            cmd.add_argument("--owner")
            cmd.add_argument(
                "--goal",
                help="交付目标，fix 表示修复，report 表示检查报告，也可直接填写目标",
            )
            cmd.add_argument("--criteria", help="验收标准，可用多行文本")
            cc = cmd.add_mutually_exclusive_group()
            cc.add_argument(
                "--cc",
                action="append",
                help="设置抄送人，填邮箱或唯一姓名，可重复，替换原名单",
            )
            if name == "change":
                cc.add_argument(
                    "--clear-cc",
                    dest="cc",
                    action="store_const",
                    const=[],
                    help="清空抄送人",
                )
            cmd.add_argument("--file-root", type=Path, help="保留所选附件的相对目录")
            cmd.add_argument(
                "--file",
                dest="files",
                type=Path,
                action="append",
                help="任务附件，可重复",
            )
            cmd.add_argument("--priority", type=str.upper, choices=planning.PRIORITIES)
            for key, flag in (
                ("resources", "resource"),
                ("parent", "parent"),
                ("due", "due"),
                ("depends_on", "depends-on"),
            ):
                group = cmd.add_mutually_exclusive_group()
                group.add_argument(
                    "--" + flag,
                    dest=key,
                    action="append" if key in ("depends_on", "resources") else "store",
                )
                if name == "change":
                    group.add_argument(
                        "--clear-"
                        + (
                            {
                                "depends_on": "dependencies",
                                "resources": "resources",
                            }.get(key, flag)
                        ),
                        dest=key,
                        action="store_const",
                        const=planning.DEFAULTS[key],
                    )
        if name == "change":
            cmd.add_argument("--stage")
            cmd.add_argument("--title", help="修改任务标题")
            description = cmd.add_mutually_exclusive_group()
            description.add_argument("--description", help="修改任务描述和验收标准")
            description.add_argument(
                "--description-file",
                metavar="PATH",
                help="从 UTF-8 文件读取任务描述，使用 - 从标准输入读取",
            )
            description.add_argument(
                "--description-stdin",
                dest="description_file",
                action="store_const",
                const="-",
                help="从标准输入读取任务描述",
            )
            description.add_argument(
                "--clear-description",
                dest="description",
                action="store_const",
                const="",
                help="清空任务描述，保留历史",
            )
            cmd.add_argument(
                "--expected", action="append", help="核对任务状态版本，可重复"
            )
        if name != "project":
            cmd.add_argument("--notify", action="append", required=name == "message")
            delivery.note_arguments(cmd, required=name not in ("create", "change"))
            if name in ("create", "change"):
                cmd.add_argument(
                    "--note-as-attachment",
                    action="store_true",
                    help="将正文改为 UTF-8 文本附件，与任务一起提交",
                )
    for op in workflow.DECISIONS:
        cmd = commands.add_parser(op)
        cmd.add_argument("task")
        cmd.add_argument(
            "--expected", action="append", required=True, help="验收记录编号"
        )
        delivery.note_arguments(cmd, required=op == "reject")
        if op == "approve":
            cmd.add_argument(
                "--confirm",
                action="store_true",
                required=True,
                help="已人工核对本次交付和全部验收标准",
            )
    for op in bundles.DECISIONS:
        cmd = commands.add_parser(op)
        cmd.add_argument("task")
        cmd.add_argument("batch", help="附件版本编号")
        cmd.add_argument(
            "--expected",
            action="append",
            required=True,
            help="核对任务状态版本，可重复",
        )
    for op in bundles.REVISIONS:
        cmd = commands.add_parser(op)
        cmd.add_argument("task")
        cmd.add_argument("resource")
        cmd.add_argument("--batch", required=True, help="附件版本编号")
        cmd.add_argument("--expected", action="append", help="核对任务状态版本，可重复")
        delivery.note_arguments(cmd)
        if op == "update-file":
            cmd.add_argument("--file", dest="files", nargs=1, type=Path, required=True)
    cmd = commands.add_parser("bundle")
    cmd.add_argument("task")
    cmd.add_argument(
        "--batch", default="all", help="附件版本编号或 all / latest / baseline"
    )
    cmd.add_argument("--output", required=True, type=Path)
    cmd.add_argument("--cached", action="store_true", help="仅读取本地缓存")
    delivery.arguments(commands)
    languages.describe(parser, commands, LANG)
    args = parser.parse_args()
    if hasattr(args, "note"):
        delivery.read_note(args, LANG)
    if (
        args.command == "change"
        and args.note is None
        and args.title is None
        and args.description is None
        and args.cc is None
        and args.goal is None
        and args.criteria is None
    ):
        raise ValueError("请填写变更说明或修改任务标题、描述、抄送人")
    if args.command == "alerts":
        connect()
        print(json.dumps(alerts.cli(args, action, LANG), ensure_ascii=False, indent=2))
        return
    if args.command == "update":
        result = updater.run(args.mode or "apply")
        if result.get("error"):
            result["error"] = languages.translate(result["error"], LANG)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return
    if args.command in ("density", "language"):
        value = getattr(args, args.command)
        languages.save(value, args.command)
        print(json.dumps({args.command: value}))
        return
    if not getattr(args, "cached", False):
        updater.schedule()
    if args.command == "read" and args.project and args.message != "all":
        raise ValueError("项目筛选仅适用于 read all")
    if args.command == "configure" and args.url_stdin:
        import getpass

        args.url = (
            getpass.getpass(languages.translate("仓库地址（隐藏输入） ", LANG))
            if sys.stdin.isatty()
            else sys.stdin.readline().rstrip("\r\n")
        )
    connect()
    if args.command in ("serve", "ui"):
        from web import serve

        serve(
            snapshot,
            action,
            open_browser=args.command == "ui",
            maintenance=scheduled_archive,
        )
        return
    read_commands = (
        "bundle",
        "context",
        "comments",
        "tree",
        "show",
        "focus",
        "inbox",
        "library",
        "download",
        "preview",
        "report",
        "roles",
        "members",
    )
    if REPO and (
        (args.command in read_commands and not args.cached)
        or args.command in ("mkdir", "upload")
    ):
        try:
            action("pull", {})
        except (ValueError, OSError, subprocess.TimeoutExpired):
            if args.command in ("mkdir", "upload"):
                print(
                    languages.translate("远端拉取失败，按已缓存的角色检查权限。", LANG),
                    file=sys.stderr,
                )
            else:
                print(
                    languages.translate("远端拉取失败，显示本地缓存。", LANG),
                    file=sys.stderr,
                )
    if args.command == "comment" and args.file:
        with args.file.open("rb") as stream:
            args.file = dict(
                name=args.file.name, content=stream.read(library.LIMIT + 1)
            )
    if args.command == "upload":
        args.name = args.path.name
        with args.path.open("rb") as f:
            args.content = f.read(library.LIMIT + 1)
    if args.command == "context":
        require(not args.output or args.with_files, "指定下载目录时请使用 --with-files")
        head = ref(LOCAL)
        result, view = task_context(head, args.task)
        if args.description or args.original_description:
            require(
                not (args.prompt or args.with_files or args.verify_files),
                "导出原始描述需单独执行",
            )
            description = (
                result["history"][0]["note"]
                if args.original_description
                else result["description"]
            )
            if sys.stdout.isatty():
                # Do not interpret terminal control sequences from shared notes.
                description = re.sub(
                    r"[\x00-\x08\x0b-\x1f\x7f-\x9f]",
                    lambda m: repr(m[0])[1:-1],
                    description.replace("\r\n", "\n"),
                )
            sys.stdout.buffer.write(description.encode("utf-8"))
            return
        if args.prompt:
            require(
                not (args.verify_files or args.with_files),
                "复制上下文与文件校验或导出需分别执行",
            )
            print(brief.prompt(result, LANG))
            return
        if args.verify_files or args.with_files:
            require(
                not result["missing_resources"],
                "任务关联资料缺失 · " + ", ".join(result["missing_resources"]),
            )
        if args.verify_files and not args.with_files:
            result["verified_files"] = [
                item["id"]
                for item, _ in delivery.verified_files(
                    head, view["library"], result["resources"], git
                )
            ]
        if args.with_files:
            result["directory"] = str(
                delivery.export(
                    head,
                    view["library"],
                    result["resources"],
                    args.output,
                    args.task,
                    git,
                )
            )
            result["verified_files"] = [
                r["id"] for r in result["resources"] if r.get("verified")
            ]
    elif args.command == "comments":
        result = discussion.project(history_for(ref(LOCAL), args.task))
        result = list(result.values())
    elif args.command == "tree":
        result = discussion.tree(snapshot(True), args.task)
    elif args.command == "report":
        result = action("report", vars(args))
        if args.csv:
            print(reports.export(result), end="")
            return
    elif args.command == "preview":
        result = action("preview", {"resource": args.resource})
    elif args.command == "bundle":
        with action("bundle", dict(task=args.task, batch=args.batch)) as stream:
            with args.output.open("xb") as target:
                try:
                    shutil.copyfileobj(stream, target)
                    target.flush()
                except OSError:
                    args.output.unlink(missing_ok=True)
                    raise
                result = dict(path=str(args.output), size=target.tell())
    elif args.command == "download":
        content = action("download", {"resource": args.resource})
        with args.output.open("xb") as f:
            f.write(content)
        result = dict(path=str(args.output), size=len(content))
    elif args.command in ("roles", "members", "library"):
        head = ref(LOCAL)
        view = overview(head, identity(), False)
        project = library.project_for(view, args.project)
        if args.command == "members":
            result = dict(
                assignment_mode=project["assignment_mode"],
                members=directory.members(view, project, args.search),
            )
        elif args.command == "roles":
            result = library.role_summary(
                project, identity() if args.email is None else args.email
            )
        else:
            result = [e for e in view["library"] if e["project"] == args.project]
            if args.task is not None:
                events = history_for(head, args.task)
                require(events[0].get("project") == args.project, "找不到任务")
                linked = set(make_card(events, project)["resources"])
                for post in discussion.project(events).values():
                    linked.update(post["attachments"])
                result = [e for e in result if e["id"] in linked]
            elif args.folder is not None:
                require(
                    not args.folder
                    or any(
                        e["kind"] == "mkdir" and e["id"] == args.folder for e in result
                    ),
                    "找不到文件夹",
                )
                result = [e for e in result if e["folder"] == args.folder]
    elif args.command == "focus":
        result = collaboration.queue(snapshot(), args.project, args.filter)
    elif args.command == "inbox":
        result = [
            e
            for e in snapshot()["inbox"]
            if (not args.unread or not e["read"])
            and args.archived == e["archived"]
            and (not args.project or e.get("project") == args.project)
        ]
    elif args.command == "show":
        result = snapshot(args.archived or bool(args.task))
        result.pop("inbox")
        if args.mine:
            require(result["me"], "请先配置插件身份")
        result["tasks"] = [
            t
            for t in result["tasks"]
            if (args.task or bool(t["archived"]) == args.archived)
            and (not args.mine or any(e["owner"] == result["me"] for e in t["heads"]))
            and (not args.project or t["project"] == args.project)
            and (not args.task or t["id"] == args.task)
            and (not args.parent or t["parent"] == args.parent)
            and (not args.priority or t["priority"] == args.priority)
            and (not args.overdue or t["overdue"])
            and (not args.blocked or t["blocked"])
        ]
        if args.task:
            require(result["tasks"], "找不到任务")
            result["tasks"][0].update(
                discussion.detail(history_for(result["revision"], args.task))
            )
    else:
        fields = (
            delivery.cli_fields(args)
            if args.command in delivery.WRITES
            else {k: v for k, v in vars(args).items() if v is not None}
        )
        if args.command in ("create", "change", "update-file") and (
            args.files or getattr(args, "note_as_attachment", False)
        ):
            with tempfile.TemporaryDirectory(prefix="team-board-inputs-") as tmp:
                fields = delivery.task_inputs(fields, Path(tmp), LANG)
                result = action(args.command, fields)
        else:
            result = action(args.command, fields)
        result["revision"] = ref(LOCAL)
        result["message"] = languages.translate(result["message"], LANG)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if args.command in ("sync", "push") and not result["synced"]:
        sys.exit(1)


if __name__ == "__main__":
    LANG = languages.current()
    try:
        main()
    except KeyboardInterrupt:
        pass
    except (
        ValueError,
        StopIteration,
        KeyError,
        TypeError,
        IndexError,
        OSError,
        subprocess.TimeoutExpired,
    ) as exc:
        sys.exit(languages.translate(f"看板操作失败 · {exc}", LANG))
