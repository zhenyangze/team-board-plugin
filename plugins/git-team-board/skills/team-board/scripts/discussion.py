"""Discussion records remain compatible with older append-only task histories."""

from __future__ import annotations

import re
import settings

WRITES = ("comment", "edit-comment", "withdraw", "react")
EMOJI = ("👍", "❤️", "🎉", "👀", "✅", "🤔")
MENTION = re.compile(
    r"(?<![A-Za-z0-9_@.+-])@([A-Za-z0-9_+.-]+@[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)*)"
)


def mentions(text: str) -> list[str]:
    # Literal examples in fenced and inline code should never ping teammates.
    prose = re.sub(r"```[\s\S]*?(?:```|$)|`[^`\n]*`", "", text)
    return sorted({settings.address(m) for m in MENTION.findall(prose)})


def project(history: list) -> dict:
    """Fold events in the same stable (sequence, ID) order used by task history."""
    posts = {}
    for e in history:
        op = e.get("discussion")
        if not op or e["kind"] != "note":
            continue
        if op == "comment":
            posts[e["id"]] = dict(
                id=e["id"],
                version=e["id"],
                by=e["by"],
                author=e["author"],
                at=e["at"],
                edited_at="",
                withdrawn=False,
                text=e["note"],
                reply_to=e.get("reply_to", ""),
                attachments=e.get("attachments", []),
                mentions=e.get("mentions", []),
                reactions={},
            )
            continue
        post = posts.get(e.get("target"))
        if not post or post["withdrawn"]:
            continue
        if op == "react":
            users = post["reactions"].setdefault(e["emoji"], [])
            if e["remove"]:
                if e["by"] in users:
                    users.remove(e["by"])
                if not users:
                    del post["reactions"][e["emoji"]]
            elif e["by"] not in users:
                users.append(e["by"])
        elif post["by"] == e["by"]:
            if op == "withdraw":
                post.update(
                    withdrawn=True,
                    text="",
                    attachments=[],
                    reactions={},
                    mentions=[],
                    version=e["id"],
                )
            elif op == "edit-comment":
                post.update(
                    text=e["note"],
                    edited_at=e["at"],
                    version=e["id"],
                    mentions=e["mentions"],
                )
    return posts


def prepare(
    op: str,
    event: dict,
    fields: dict,
    view: dict,
    project_id: str,
    history: list,
    recipients: set,
) -> None:
    posts = project(history)
    event["discussion"] = op
    if op in ("comment", "edit-comment"):
        event["mentions"] = mentions(event["note"])
        recipients.update(event["mentions"])
    if op == "comment":
        attachments = fields.get("resources", [])
        valid = {e["id"] for e in view["library"] if e["project"] == project_id}
        if not isinstance(attachments, list) or any(
            r not in valid for r in attachments
        ):
            raise ValueError("请选择当前项目的资料")
        event["attachments"] = list(dict.fromkeys(attachments))
        reply = fields.get("reply_to")
        if reply:
            if reply not in posts or posts[reply]["withdrawn"]:
                raise ValueError("原评论不存在或已撤回")
            event["reply_to"] = reply
            recipients.add(posts[reply]["by"])
        return
    post = posts.get(fields.get("target"))
    if not post or post["withdrawn"]:
        raise ValueError("原评论不存在或已撤回")
    event["target"] = post["id"]
    if op == "react":
        emoji = fields["emoji"]
        if emoji not in EMOJI:
            raise ValueError("请选择支持的表情")
        remove = bool(fields.get("remove"))
        if (event["by"] in post["reactions"].get(emoji, [])) == (not remove):
            raise ValueError("表情状态未变化")
        event.update(emoji=emoji, remove=remove)
        recipients.clear()
        return
    if post["by"] != event["by"]:
        raise ValueError("仅作者可编辑或撤回评论")
    if fields.get("version", post["version"]) != post["version"]:
        raise ValueError("评论已被更新，请刷新后核对")
    event["previous_version"] = post["version"]
    if op == "withdraw":
        recipients.clear()
    else:
        # Only newly mentioned people need an additional notification.
        recipients.clear()
        recipients.update(set(event["mentions"]) - set(post["mentions"]))


def detail(history: list) -> dict:
    comments = list(project(history).values())
    # The UI and ordinary detail queries must not expose withdrawn content.
    log = [
        e
        if not e.get("discussion")
        else {
            k: e[k] for k in ("id", "at", "by", "author", "kind", "discussion", "task")
        }
        for e in history
    ]
    return dict(history=log, comments=comments)


def tree(view: dict, tid: str) -> list:
    index = {t["id"]: t for t in view["tasks"]}
    if tid not in index:
        raise ValueError("找不到任务")
    seen, rows, stack = set(), [], [(tid, 0)]
    while stack:
        key, depth = stack.pop()
        if key in seen or key not in index:
            continue
        seen.add(key)
        task = index[key]
        rows.append(
            dict(
                depth=depth,
                **{
                    k: task[k]
                    for k in (
                        "id",
                        "title",
                        "owner",
                        "stage",
                        "parent",
                        "children",
                        "children_done",
                        "due",
                        "priority",
                        "completed",
                        "blocked",
                        "archived",
                        "conflict",
                    )
                },
            )
        )
        stack.extend((child, depth + 1) for child in reversed(task["children"]))
    return rows
