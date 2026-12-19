"""Project retention rules. Only the web service initiates scheduled runs."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import secrets
import tempfile

DAYS = (0, 3, 7, 15, 30)
BATCH = 50


def authorized(project):
    return project["role"] in ("owner", "admin")


def enabled(view):
    return {
        p["id"]: p for p in view["projects"] if p.get("archive_days") and authorized(p)
    }


def due(card, days, now):
    if (
        not days
        or not card["completed"]
        or card.get("review_id")
        or card["conflict"]
        or card["archived"]
        or card["blocked"]
    ):
        return False
    # Old projections contain no separate completion timestamp. Their latest
    # non-discussion update is a conservative lower bound for time at rest.
    try:
        since = datetime.fromisoformat(card.get("completed_at") or card["latest"]["at"])
        return since.tzinfo is not None and since <= now - timedelta(days=days)
    except (KeyError, TypeError, ValueError):
        return False


def candidates(view, policies, now):
    items = [
        t
        for t in view["tasks"]
        if t["project"] in policies
        and due(t, policies[t["project"]]["archive_days"], now)
    ]
    items.sort(key=lambda t: (t.get("completed_at") or t["latest"]["at"], t["id"]))
    return items


def event(card, rule, actor, now, note):
    return dict(
        version=1,
        kind="archive",
        id=secrets.token_hex(8),
        seq=max(card["seq"] + 1, int(now.timestamp() * 1000000)),
        at=now.isoformat(timespec="seconds"),
        task=card["id"],
        by=actor["email"],
        author=actor["name"],
        parents=[h["id"] for h in card["heads"]],
        stage=card["stage"],
        owner=card["owner"],
        note=note,
        automatic_archive=True,
        archive_rule=rule["archive_rule"],
        archive_days=rule["archive_days"],
        to=[],
    )


def schedule_key(policies):
    return sorted(p["archive_rule"] for p in policies.values())


def ready(repo: Path, policies, now):
    # Multiple local UI processes share this checkpoint under board.lock.
    try:
        saved = json.loads((repo / "archive-check.json").read_text())
        return saved["rules"] != schedule_key(policies) or not (
            now.timestamp() < saved["next"] <= now.timestamp() + 86400
        )
    except (OSError, ValueError, TypeError, KeyError):
        return True


def checkpoint(repo, policies, now, retry=False):
    # Store no task data or queued writes. A crash can only cause another check.
    when = now + timedelta(minutes=10) if retry else now + timedelta(days=1)
    with tempfile.NamedTemporaryFile(mode="w", dir=repo, delete=False) as stream:
        json.dump({"rules": schedule_key(policies), "next": when.timestamp()}, stream)
    os.replace(stream.name, repo / "archive-check.json")


def utc_now():
    return datetime.now(timezone.utc)
