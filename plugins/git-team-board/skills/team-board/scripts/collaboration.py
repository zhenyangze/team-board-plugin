"""Read models for a personal work queue and immediately effective assignments."""

from datetime import date, timedelta

FILTERS = ("conflict", "incoming", "overdue", "today", "blocked", "soon")


def handoff(history: list, current: dict) -> dict | None:
    """Carry an assignment across stage edits, never across a reassignment."""
    requests = {}
    accepted = {}
    for e in history:
        if e["kind"] == "note":
            if e.get("accepts"):
                accepted.setdefault((e["accepts"], e["by"]), e["at"])
            continue
        request = None
        if e.get("assigned") or e.get("request_acceptance"):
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
        effective_at=event["at"],
        summary=event["note"][:240],
        accepted_at=accepted.get((event["id"], current["owner"]), ""),
    )


def annotate(tasks: list, projects: list, me: str, today: date) -> None:
    """Attach per-user fields to snapshot copies only, never to Git records."""
    admins = {p["id"] for p in projects if p["role"] in ("admin", "owner")}
    first_stage = {p["id"]: p["stages"][0] for p in projects}
    end = (today + timedelta(days=3)).isoformat()
    now = today.isoformat()
    for t in tasks:
        reasons = t["focus"] = []
        open_task = not t["archived"] and not t["completed"]
        t["overdue"] = bool(open_task and t["due"] and t["due"] < now)
        # Legacy cards may have an unanswered request. Ownership comes from
        # the assigned state, never from the presence of an explicit receipt.
        t["pending_acceptance"] = False
        if not open_task or not me:
            continue
        mine = any(head["owner"] == me for head in t["heads"])
        if t["conflict"] and (mine or t["creator"] == me or t["project"] in admins):
            reasons.append("conflict")
        if (
            mine
            and not t["conflict"]
            and t.get("handoff")
            and t["stage"] == first_stage[t["project"]]
        ):
            reasons.append("incoming")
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
