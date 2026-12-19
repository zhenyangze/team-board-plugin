"""Project snapshots by assignment and time-bounded activity by event author."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime
import csv
import io

import storage
import library

METRICS = (
    "assigned",
    "open",
    "completed",
    "blocked",
    "overdue",
    "created",
    "updated",
    "notes",
    "comments",
    "handoffs",
    "accepted",
    "finished",
    "active_days",
)


def day(value):
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        raise ValueError("请使用有效的 YYYY-MM-DD 日期") from None


def histories(git, head, ids):
    # Read this project's task histories in batches, excluding uploads and messages.
    folders = [f"history/{tid[:2]}/{tid}/" for tid in ids]
    for start in range(0, len(folders), 128):
        paths = storage.files(git, head, *folders[start : start + 128])
        batch = defaultdict(list)
        files = list(paths.items())
        for i in range(0, len(files), 128):
            for _, _, e in storage.values(git, dict(files[i : i + 128])):
                key = e.get("task", e["id"])
                if key in ids:
                    batch[key].append(
                        {
                            k: e.get(k)
                            for k in (
                                "kind",
                                "accepts",
                                "decision",
                                "reviewed",
                                "discussion",
                                "id",
                                "parents",
                                "stage",
                                "owner",
                                "by",
                                "at",
                                "seq",
                            )
                        }
                    )
        yield from batch.items()


def build(git, head, view, fields):
    project = library.project_for(view, fields["project"])
    start, end = day(fields.get("since")), day(fields.get("until"))
    if start and end and start > end:
        raise ValueError("开始日期不能晚于结束日期")
    tasks = {t["id"]: t for t in view["tasks"] if t["project"] == project["id"]}
    people = {}
    days = defaultdict(set)
    final = project["stages"][-1]

    def row(email):
        return people.setdefault(email, dict(email=email, **dict.fromkeys(METRICS, 0)))

    row(project["creator"])
    for email in project["members"]:
        row(email)
    today = date.today().isoformat()
    for task in tasks.values():
        if task["archived"]:
            continue
        r = row(task["owner"])
        r["assigned"] += 1
        if task["completed"]:
            r["completed"] += 1
        else:
            r["open"] += 1
            if task["blocked"]:
                r["blocked"] += 1
            if task["due"] and task["due"] < today:
                r["overdue"] += 1
    for tid, history in histories(git, head, tasks):
        byid = {e["id"]: e for e in history}
        finished = set()
        for e in history:
            when = datetime.fromisoformat(e["at"]).astimezone().date()
            if (start and when < start) or (end and when > end):
                continue
            person = e["by"]
            days[person].add(when)
            r = row(person)
            if e["kind"] == "create":
                r["created"] += 1
            if e["kind"] == "note":
                if e.get("discussion") == "comment":
                    r["comments"] += 1
                elif not e.get("discussion"):
                    r["accepted" if e.get("accepts") else "notes"] += 1
            if e["kind"] != "change":
                continue
            r["updated"] += 1
            prev = [byid[x] for x in e["parents"]]
            if e["owner"] and any(
                p["owner"] and p["owner"] != e["owner"] for p in prev
            ):
                r["handoffs"] += 1
            if e["stage"] == final and all(p["stage"] != final for p in prev):
                # Credit the submitted work to its author, not the reviewer.
                finished.add(
                    byid[e["reviewed"]]["by"]
                    if e.get("decision") == "approve" and e.get("reviewed") in byid
                    else person
                )
        for person in finished:
            row(person)["finished"] += 1
    for email, r in people.items():
        r["active_days"] = len(days[email])
    rows = sorted(
        people.values(), key=lambda r: (not r["email"], -r["open"], r["email"])
    )
    return dict(
        project=project["id"],
        name=project["name"],
        since=str(start or ""),
        until=str(end or ""),
        revision=head,
        rows=rows,
        totals={k: sum(r[k] for r in rows) for k in METRICS if k != "active_days"},
    )


def export(report: dict) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["email", *METRICS])
    for r in report["rows"]:
        name = r["email"]
        if name.startswith(("=", "+", "-", "@")):
            name = "'" + name
        writer.writerow([name, *[r[k] for k in METRICS]])
    return buf.getvalue()
