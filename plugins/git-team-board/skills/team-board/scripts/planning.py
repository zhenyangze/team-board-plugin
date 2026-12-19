"""Planning fields live on the child or dependent card, never on its neighbours."""

from __future__ import annotations

from collections import defaultdict, deque
from datetime import date
import re

import settings

PRIORITIES = ("P0", "P1", "P2", "P3")
DEFAULTS = dict(
    parent="",
    due="",
    priority="P2",
    depends_on=[],
    resources=[],
    cc=[],
    goal="",
    criteria="",
)


def fields(record: dict, inherited: dict | None = None) -> dict:
    base = inherited or DEFAULTS
    plan = {k: record.get(k, base.get(k, v)) for k, v in DEFAULTS.items()}
    for key, limit in (("goal", 500), ("criteria", 3000)):
        value = plan[key]
        if not isinstance(value, str) or len(value) > limit or "\0" in value:
            raise ValueError("交付目标或验收标准格式错误")
        plan[key] = value.strip()
    if plan["priority"] not in PRIORITIES:
        raise ValueError("优先级必须为 P0、P1、P2 或 P3")
    due = plan["due"]
    try:
        if not isinstance(due, str) or (
            due and date.fromisoformat(due).isoformat() != due
        ):
            raise ValueError
    except ValueError:
        raise ValueError("请使用有效的 YYYY-MM-DD 日期") from None
    deps = plan["depends_on"]
    if not isinstance(deps, list) or not all(
        isinstance(x, str) and re.fullmatch("[a-f0-9]{16}", x) for x in deps
    ):
        raise ValueError("请提供有效的前置任务编号")
    if not isinstance(plan["parent"], str) or not re.fullmatch(
        "(?:[a-f0-9]{16})?", plan["parent"]
    ):
        raise ValueError("请提供有效的父任务编号")
    plan["depends_on"] = sorted(set(deps))
    ids = plan["resources"]
    if not isinstance(ids, list) or not all(
        isinstance(i, str) and re.fullmatch("[a-f0-9]{16}", i) for i in ids
    ):
        raise ValueError("无效的资料编号")
    plan["resources"] = sorted(set(ids))
    if not isinstance(plan["cc"], list):
        raise ValueError("请提供抄送人列表")
    plan["cc"] = sorted({settings.address(email) for email in plan["cc"]})
    return plan


def graph(tasks: dict):
    children = defaultdict(list)
    dependents = defaultdict(list)
    for tid, t in tasks.items():
        if t.get("parent"):
            children[t["parent"]].append(tid)
        for dep in t.get("depends_on", []):
            dependents[dep].append(tid)
    needs = {
        tid: set(t.get("depends_on", [])).union(children[tid])
        for tid, t in tasks.items()
    }
    return children, dependents, needs


def summarize(tasks: list, archived_links: list, projects: list) -> None:
    """Calculate transitive completion iteratively. Concurrent cycles only block their own chain."""
    index = {t["id"]: t for t in [*archived_links, *tasks]}
    final = {p["id"]: p["stages"][-1] for p in projects}
    children, dependents, needs = graph(index)
    waiting = {tid: len(deps) for tid, deps in needs.items()}
    followers = defaultdict(list)
    for tid, deps in needs.items():
        for dep in deps:
            followers[dep].append(tid)
    queue = deque(tid for tid, n in waiting.items() if not n)
    completed = set()
    while queue:
        tid = queue.popleft()
        t = index[tid]
        if (
            t["stage"] == final[t["project"]]
            and not t.get("conflict")
            and needs[tid] <= completed
        ):
            completed.add(tid)
        for follower in followers[tid]:
            waiting[follower] -= 1
            if waiting[follower] == 0:
                queue.append(follower)
    for t in archived_links:
        t["completed"] = t["id"] in completed
        t["blocked"] = bool(waiting[t["id"]]) or any(
            dep not in completed for dep in t.get("depends_on", [])
        )
    for t in tasks:
        tid = t["id"]
        kids = sorted(children[tid])
        blocked = [i for i in t["depends_on"] if i not in completed]
        downstream = set(dependents[tid])
        if t.get("parent"):
            downstream.add(t["parent"])
        t["archive_impact"] = (
            sorted(i for i in downstream if i in index and not index[i].get("archived"))
            if tid not in completed and not t["archived"]
            else []
        )
        t.update(
            children=kids,
            children_done=sum(i in completed for i in kids),
            dependents=sorted(dependents[tid]),
            blocked_by=blocked,
            blocked=bool(blocked or waiting[tid]),
            relation_issue=bool(waiting[tid]),
            completed=tid in completed,
        )
        refs = set(kids + blocked + t["depends_on"] + t["dependents"] + [t["parent"]])
        t["archived_links"] = {
            i: index[i]["title"]
            for i in refs
            if i in index and index[i].get("archived")
        }


def validate_change(card: dict, old: dict | None, project: dict, view: dict) -> None:
    index = {t["id"]: t for t in [*view["archived_links"], *view["tasks"]]}
    tid = card["id"]
    if set(card["resources"]) - {
        e["id"] for e in view["library"] if e["project"] == project["id"]
    }:
        raise ValueError("请选择当前项目的资料")
    previous = old or DEFAULTS
    new_parent = card["parent"] if card["parent"] != previous["parent"] else ""
    added = set(card["depends_on"]) - set(previous["depends_on"])
    for other in added | ({new_parent} if new_parent else set()):
        if other == tid:
            raise ValueError("任务不能关联自身")
        target = index.get(other)
        if not target or target["project"] != project["id"] or target["archived"]:
            raise ValueError("请选择同一项目内未归档的任务")
        if target.get("conflict"):
            raise ValueError("请先解决关联任务的冲突")
    if (
        new_parent
        and index[new_parent]["completed"]
        and card["stage"] != project["stages"][-1]
    ):
        raise ValueError("请先重新打开已完成的父任务")
    if added or new_parent:
        index[tid] = card
        _, _, needs = graph(index)
        # A parent waits on its children. Detect cycles across both kinds of edges.
        for source, target in [(tid, x) for x in added] + (
            [(new_parent, tid)] if new_parent else []
        ):
            seen = set()
            stack = [target]
            while stack:
                nxt = stack.pop()
                if nxt == source:
                    raise ValueError("父子关系或前置任务形成循环")
                if nxt not in seen:
                    seen.add(nxt)
                    stack.extend(needs.get(nxt, ()))
    if card["stage"] != project["stages"][0] and (
        not old or old["stage"] != card["stage"] or added or old.get("conflict")
    ):
        if any(
            i not in index or not index[i].get("completed") for i in card["depends_on"]
        ):
            raise ValueError("请先完成前置任务，或将当前任务退回首列")
    if (
        old
        and card["stage"] == project["stages"][-1]
        and old["children_done"] != len(old["children"])
    ):
        raise ValueError("请先完成全部子任务")


def archive_path(tid: str) -> str:
    return f"links/{tid[:2]}/{tid}.json"


def archive_link(card: dict) -> dict:
    # Small immutable directory entry. Keep descriptions, heads and files
    # on the individual card so archive lists can skip those blobs.
    return dict(
        id=card["id"],
        project=card["project"],
        title=card["title"],
        stage=card["stage"],
        parent=card.get("parent", ""),
        depends_on=card.get("depends_on", []),
        archived=card["archived"],
        priority=card.get("priority", "P2"),
        owner=card["owner"],
        seq=card["seq"],
        latest=dict(at=card["latest"]["at"], note=card["latest"]["note"][:160]),
    )
