"""Project access, immutable library metadata and raw Git blobs."""

from __future__ import annotations

import base64
import hashlib
import re

import settings

LIMIT = 20 * 1024 * 1024
ROLES = ("admin", "member", "viewer", "inherit")
KINDS = ("role", "mkdir", "upload")


def project_for(view: dict, pid: str) -> dict:
    for project in view["projects"]:
        if project["id"] == pid:
            return project
    raise ValueError("找不到项目")


def authorize(project: dict, kind: str) -> None:
    if kind == "role" and project["role"] != "owner":
        raise ValueError("仅项目创建者可管理角色")
    if project["role"] == "viewer":
        raise ValueError("此项目为只读，无法修改")


def apply_roles(projects: list, events: list, email: str) -> None:
    index = {p["id"]: p for p in projects}
    for p in projects:
        p["member_names"] = {}
        p["assignment_mode"] = "open"
    for e in sorted(events, key=lambda x: (x["seq"], x["id"])):
        p = index[e["project"]]
        if e["by"] != p["creator"]:
            continue
        if e["subject"] == "*":
            p["default_role"] = e["role"]
        elif e["role"] == "inherit":
            p["members"].pop(e["subject"], None)
            p["member_names"].pop(e["subject"], None)
        else:
            p["members"][e["subject"]] = e["role"]
            if "display_name" in e:
                p["member_names"][e["subject"]] = e["display_name"]
    for p in projects:
        p["role"] = effective_role(p, email)


def effective_role(project: dict, email: str) -> str:
    if email == project["creator"]:
        return "owner"
    return project["members"].get(email, project["default_role"])


def role_summary(project: dict, email: str) -> dict:
    email = settings.address(email)
    return dict(
        project=project["id"],
        creator=project["creator"],
        default_role=project["default_role"],
        members=project["members"],
        assignment_mode=project["assignment_mode"],
        member_names=project["member_names"],
        email=email,
        role=effective_role(project, email),
    )


def blob_path(e: dict) -> str:
    return f"library/{e['project']}/{e['id']}.blob"


def check(e: dict) -> None:
    if not re.fullmatch("[a-f0-9]{16}", e["project"]):
        raise ValueError("找不到项目")
    if e["kind"] == "role":
        if e["subject"] == "*":
            if e["role"] not in ("member", "viewer"):
                raise ValueError("默认角色只能是成员或只读")
        else:
            settings.address(e["subject"])
            if e["role"] not in ROLES:
                raise ValueError("无效的角色")
        return
    if not re.fullmatch(r"[^/\\\x00-\x1f]{1,200}", e["name"]) or e["name"] in (
        ".",
        "..",
    ):
        raise ValueError("资料名称无效")
    if not re.fullmatch("(?:[a-f0-9]{16})?", e["folder"]):
        raise ValueError("找不到文件夹")
    if e["kind"] == "upload" and not (
        0 <= e["size"] <= LIMIT and re.fullmatch("[a-f0-9]{40}", e["blob"])
    ):
        raise ValueError("无效的文件内容")


def populate(event: dict, fields: dict, view: dict, git) -> None:
    kind = event["kind"]
    project = project_for(view, fields["project"])
    authorize(project, kind)
    event["project"] = project["id"]
    if kind == "role":
        subject = fields["subject"]
        if subject != "*":
            subject = settings.address(subject)
        if subject == project["creator"]:
            raise ValueError("无法更改项目创建者的角色")
        event.update(subject=subject, role=fields["role"])
        return
    folder = fields.get("folder", "")
    items = [e for e in view["library"] if e["project"] == project["id"]]
    if folder and not any(e["kind"] == "mkdir" and e["id"] == folder for e in items):
        raise ValueError("找不到文件夹")
    name = fields["name"].strip()
    if any(e["folder"] == folder and e["name"] == name for e in items):
        raise ValueError("已有同名资料，请更换名称")
    event.update(folder=folder, name=name)
    if kind == "upload":
        data = fields["content"]
        if isinstance(data, str):
            data = base64.b64decode(data, validate=True)
        if not isinstance(data, bytes) or len(data) > LIMIT:
            raise ValueError("单文件上限为 20 MiB")
        event.update(
            size=len(data),
            sha256=hashlib.sha256(data).hexdigest(),
            blob=git("hash-object", "-w", "--stdin", data=data).decode().strip(),
        )


def download(head: str, items: list, rid: str, git) -> bytes:
    e = next((e for e in items if e["id"] == rid and e["kind"] == "upload"), None)
    if not e:
        raise ValueError("找不到资料文件")
    obj = head + ":" + blob_path(e)
    if (
        git("rev-parse", "--verify", obj).decode().strip() != e["blob"]
        or int(git("cat-file", "-s", obj)) != e["size"]
    ):
        raise ValueError("无效的文件内容")
    content = git("cat-file", "blob", obj)
    if "sha256" in e:
        valid = hashlib.sha256(content).hexdigest() == e["sha256"]
    else:
        # Older uploads recorded only the Git object ID.
        valid = (
            git("hash-object", "--stdin", data=content).decode().strip() == e["blob"]
        )
    if not valid:
        raise ValueError("文件内容校验失败 · " + rid)
    return content
