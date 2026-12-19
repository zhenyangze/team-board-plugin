"""Repository profiles are suggestions. Only the project creator controls membership."""

from __future__ import annotations

import re
import unicodedata

import auto_archive
import library
import settings


def display_name(name: str) -> str:
    if not isinstance(name, str) or not re.fullmatch(
        r"[^<>\x00-\x1f]{1,80}", name.strip()
    ):
        raise ValueError("请检查姓名")
    return name.strip()


def apply(projects, records):
    people = {}
    index = {p["id"]: p for p in projects}
    for e in sorted(records, key=lambda r: (r["seq"], r["id"])):
        if e["kind"] == "profile":
            people[e["by"]] = display_name(e["author"])
        elif e["kind"] == "archive-policy":
            p = index.get(e["project"])
            if p and type(e["days"]) is int and e["days"] in auto_archive.DAYS:
                p.update(
                    archive_days=e["days"], archive_rule=e["id"], archive_seq=e["seq"]
                )
        elif e["kind"] == "assignment-mode":
            p = index.get(e["project"])
            if p and e["by"] == p["creator"] and e["mode"] in ("strict", "open"):
                p["assignment_mode"] = e["mode"]
    return people


def eligible(p, email):
    return library.effective_role(p, email) != "viewer" and (
        p["assignment_mode"] == "open" or email == p["creator"] or email in p["members"]
    )


def members(view, p, search=""):
    profiles = view["directory"]
    participants = p.get("participants", {})
    known = {p["creator"], *p["members"], *profiles, *participants}
    known.update(
        c["owner"] for c in view["tasks"] if c["project"] == p["id"] and c["owner"]
    )
    rows = []
    query = normalize(search)
    for email in sorted(known):
        team_name = profiles.get(email, "")
        name = p["member_names"].get(email) or team_name or participants.get(email, "")
        if query and not any(
            query in normalize(value) for value in (name, team_name, email)
        ):
            continue
        rows.append(
            dict(
                email=email,
                name=name,
                role=library.effective_role(p, email),
                listed=email == p["creator"] or email in p["members"],
                assignable=eligible(p, email),
                historical=email in participants
                and email not in profiles
                and email not in p["members"]
                and email != p["creator"],
            )
        )
    return rows


def normalize(text):
    return unicodedata.normalize("NFKC", text.strip()).casefold()


def resolve(view, p, value):
    """Only exact names can identify an assignee. Never choose the first search hit."""
    if not value.strip():
        return ""
    if "@" in value:
        return settings.address(value)
    matches = [
        r["email"] for r in members(view, p) if normalize(r["name"]) == normalize(value)
    ]
    if len(matches) > 1:
        raise ValueError("姓名重复，请使用完整邮箱" + " · " + ", ".join(matches[:8]))
    if not matches:
        raise ValueError("未找到该姓名，请从成员列表选择或填写完整邮箱")
    return matches[0]


def resolve_cc(view, project, values, existing=()):
    """Receiving updates does not require write access or change a member's role."""
    if not isinstance(values, list) or not all(
        isinstance(v, str) and v.strip() for v in values
    ):
        raise ValueError("请提供抄送人列表")
    emails = {resolve(view, project, v) for v in values}
    if project["assignment_mode"] == "strict" and emails.difference(
        project["members"], [project["creator"]], existing
    ):
        raise ValueError("严格模式下只能抄送已列名的项目成员")
    return sorted(emails)
