"""Read models for a personal work queue and explicit, assignment-specific receipts."""

from datetime import date, timedelta

FILTERS = ("conflict", "incoming", "overdue", "today", "blocked", "soon", "waiting")


def handoff(history: list, current: dict) -> dict | None:
    """Carry a request across stage edits, never across a reassignment."""
    requests = {}
    accepted = {}
    for e in history:
        if e["kind"] == "note":
            if e.get("accepts"):
                accepted.setdefault((e["accepts"], e["by"]), e["at"])
            continue
        request = None
        if e.get("request_acceptance"):
            request = e
        elif e["owner"]:
            inherited = [requests[key] for key in e.get("parents", [])]
            if inherited and all(item is inherited[0] for item in inherited):
                request = inherited[0]
        requests[e["id"]] = (
            request if request and request["owner"] == e["owner"] else None
        )
    event = requests[current["id"]]
    if not event:
        return None
    return dict(
        id=event["id"],
        by=event["by"],
        at=event["at"],
        summary=event["note"][:240],
        accepted_at=accepted.get((event["id"], current["owner"]), ""),
    )


def annotate(tasks: list, projects: list, me: str, today: date) -> None:
    """Attach per-user fields to snapshot copies only, never to Git records."""
    admins = {p["id"] for p in projects if p["role"] in ("admin", "owner")}
    end = (today + timedelta(days=3)).isoformat()
    now = today.isoformat()
    for t in tasks:
        reasons = t["focus"] = []
        open_task = not t["archived"] and not t["completed"]
        t["overdue"] = bool(open_task and t["due"] and t["due"] < now)
        h = t.get("handoff")
        t["pending_acceptance"] = bool(
            open_task and h and not h["accepted_at"] and not t["conflict"]
        )
        if not open_task or not me:
            continue
        mine = any(head["owner"] == me for head in t["heads"])
        if t["conflict"] and (mine or t["creator"] == me or t["project"] in admins):
            reasons.append("conflict")
        if t["pending_acceptance"]:
            if mine:
                reasons.append("incoming")
            if h["by"] == me:
                reasons.append("waiting")
        if mine:
            if t["overdue"]:
                reasons.append("overdue")
            elif t["due"] == now:
                reasons.append("today")
            elif t["due"] and t["due"] <= end:
                reasons.append("soon")
            if t["blocked"]:
                reasons.append("blocked")


def queue(view: dict, project: str | None, category: str | None) -> dict:
    projects = {p["id"]: p["name"] for p in view["projects"]}
    if project and project not in projects:
        raise ValueError("找不到项目")
    items = [
        t
        for t in view["tasks"]
        if t["focus"] and (not project or project == t["project"])
    ]
    counts = {k: sum(k in t["focus"] for t in items) for k in FILTERS}
    items.sort(key=lambda t: min(FILTERS.index(k) for k in t["focus"]))
    return dict(
        today=view["today"],
        counts=counts,
        pending=view["pending"],
        unread=sum(not e["read"] and not e["archived"] for e in view["inbox"]),
        tasks=[
            dict(project_name=projects[t["project"]], **t)
            for t in items
            if not category or category in t["focus"]
        ],
    )
