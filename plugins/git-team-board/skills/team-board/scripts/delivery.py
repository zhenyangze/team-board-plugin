"""Task delivery evidence. Filesystem input and output are CLI-only."""

from __future__ import annotations

import base64
import os
import re
import secrets
import shutil
import sys
import tempfile
from pathlib import Path

import bundles
import languages
import library
import settings
import workflow

WRITES = (*workflow.SUBMISSIONS, "handoff", "progress")
DETAILS = ("context", "decisions", "verification", "remaining", "next_steps")
SECRET = re.compile(
    rb"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----|https?://[^\s/:]+:[^\s/]+@"
    rb"|(?:^|\n)\s*(?:export\s+)?(?:[a-z0-9_]*(?:api_key|password|access_token|secret_key))\s*[:=]\s*\S+",
    re.I,
)


def check_content(data: bytes) -> None:
    if SECRET.search(data):
        raise ValueError("交付内容疑似包含凭据，请移除后重试")


def check_name(name: str) -> None:
    lower = name.lower()
    if (
        not name
        or "/" in name
        or "\\" in name
        or lower.startswith((".env", ".#", "~$", "._"))
        or lower
        in {
            ".gitconfig",
            ".netrc",
            ".npmrc",
            ".ds_store",
            "id_rsa",
            "id_ed25519",
            "credentials.json",
        }
        or lower.endswith((".pem", ".key", ".p12", ".pfx", ".tmp", ".swp", "~"))
    ):
        raise ValueError("请排除密钥、配置和临时文件")


def local_bytes(path: Path, limit: int) -> bytes:
    check_name(path.name)
    if path.is_symlink() or not path.is_file():
        raise ValueError("仅可交付普通文件")
    with path.open("rb") as stream:
        before = os.fstat(stream.fileno())
        data = stream.read(limit + 1)
        after = os.fstat(stream.fileno())
    if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
        raise ValueError("读取期间文件发生变化，请重新选择 · " + path.name)
    return data


def capture_inputs(fields: dict, folder: Path) -> dict:
    """Freeze CLI task inputs before waiting for the board lock or a remote pull."""
    copies = []
    root = fields.get("file_root")
    relative = []
    if root:
        root = root.expanduser().resolve()
    paths = {}
    for index, supplied in enumerate(fields["files"]):
        path = supplied.expanduser() if str(supplied).startswith("~/") else supplied
        try:
            content = local_bytes(path, library.LIMIT)
        except (ValueError, OSError) as exc:
            message = str(exc) if isinstance(exc, ValueError) else "无法读取任务附件"
            raise ValueError(f"{message} · {path.name}") from None
        if len(content) > library.LIMIT:
            raise ValueError("单文件上限为 20 MiB · " + path.name)
        check_content(content)
        copy = folder / str(index) / path.name
        copy.parent.mkdir()
        copy.write_bytes(content)
        copies.append(copy)
        if root:
            if not path.resolve().is_relative_to(root):
                raise ValueError("文件不在指定目录中")
            relative.append(
                bundles.path_for(path.resolve().relative_to(root).as_posix())
            )
        # Only substitute paths explicitly bound via --file. Never open paths from prose.
        aliases = {path.absolute(), path.resolve()}
        # macOS reports a physical cwd under /private for /tmp and /var.
        for prefix in ("/tmp", "/var"):
            physical = Path(prefix).resolve()
            if physical != Path(prefix):
                for alias in tuple(aliases):
                    if alias.is_relative_to(physical):
                        aliases.add(Path(prefix) / alias.relative_to(physical))
        for absolute in aliases:
            for ref in (str(absolute), absolute.as_uri(), "file://" + str(absolute)):
                paths[ref] = path.name
            if absolute.is_relative_to(Path.home()):
                paths["~/" + str(absolute.relative_to(Path.home()))] = path.name
    refs = "|".join(re.escape(x) for x in sorted(paths, key=len, reverse=True))
    match = re.compile(r"(?<![A-Za-z0-9_./])(?:" + refs + r")(?![A-Za-z0-9_/-]|\.\w)")
    result = dict(fields, files=copies)
    if relative:
        result["relative_paths"] = relative
    for key in ("title", "note"):
        if key in fields:
            result[key] = match.sub(lambda m: paths[m[0]], fields[key])
    return result


def task_inputs(fields: dict, folder: Path, lang: str) -> dict:
    # A text attachment is a byte-for-byte copy. Apply path substitutions
    # only to the prose that remains on the card.
    attachment_text = (
        fields.pop("note") if fields.pop("note_as_attachment", False) else None
    )
    if fields.get("files"):
        fields = capture_inputs(fields, folder)
    if attachment_text is not None:
        name = "task-description.txt"
        existing = {item.name for item in fields.get("files", [])}
        index = 1
        while name in existing:
            index += 1
            name = f"task-description-{index}.txt"
        attachment = folder / name
        attachment.write_bytes(attachment_text.encode("utf-8"))
        fields.setdefault("files", []).append(attachment)
        if "relative_paths" in fields:
            fields["relative_paths"].append(attachment.name)
        fields["note"] = languages.translate("详见附件", lang) + " · " + attachment.name
    return fields


def commit_ids(values: list) -> list:
    if not isinstance(values, list) or any(
        not isinstance(v, str) or not re.fullmatch("[a-fA-F0-9]{7,64}", v)
        for v in values
    ):
        raise ValueError("请提供 7 到 64 位十六进制提交编号")
    return list(dict.fromkeys(v.lower() for v in values))


def code_info(repo: Path | None, commits: list) -> dict:
    """Only inspect an explicitly supplied worktree. Never read a remote URL."""
    ids = commit_ids(commits)
    if repo is None:
        return dict(commits=ids)
    root = repo.resolve()

    def read(*args):
        return settings.run("-C", str(root), *args).decode(errors="replace").strip()

    if Path(read("rev-parse", "--show-toplevel")).resolve() != root:
        raise ValueError("请指定代码仓库根目录")
    hashes = [
        read("rev-parse", "--verify", value + "^{commit}") for value in ids or ["HEAD"]
    ]
    paths = set()
    for oid in hashes:
        names = read(
            "diff-tree",
            "--root",
            "--first-parent",
            "-m",
            "--no-commit-id",
            "--name-only",
            "-r",
            "-z",
            oid,
        )
        paths.update(n for n in names.split("\0") if n)
    return dict(
        repository=root.name,
        branch=read("branch", "--show-current"),
        commits=hashes,
        changed_files=sorted(paths)[:100],
        files_truncated=len(paths) > 100,
    )


def note_arguments(cmd, *aliases, required=False) -> None:
    group = cmd.add_mutually_exclusive_group(required=required)
    group.add_argument("--note", *aliases, help="交接上下文")
    group.add_argument(
        "--note-file",
        metavar="PATH",
        help="从 UTF-8 文件读取正文，使用 - 从标准输入读取",
    )
    group.add_argument(
        "--note-stdin",
        dest="note_file",
        action="store_const",
        const="-",
        help="从标准输入读取正文，保留缩进和换行",
    )


def read_text_input(source: str, lang: str) -> str:
    if source == "-":
        if sys.stdin.isatty():
            print(
                languages.translate("请输入正文，完成后在新行按 Ctrl+D", lang),
                file=sys.stderr,
            )
        raw = sys.stdin.buffer.read(library.LIMIT + 1)
    else:
        raw = local_bytes(Path(source).expanduser(), library.LIMIT)
    if len(raw) > library.LIMIT:
        raise ValueError("单文件上限为 20 MiB")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise ValueError("正文必须是 UTF-8 文本") from None
    if not text.strip():
        raise ValueError("正文文件或标准输入为空")
    return text


def read_note(args, lang: str) -> None:
    source = vars(args).pop("note_file", None)
    attach = getattr(args, "note_as_attachment", False)
    description_source = vars(args).pop("description_file", None)
    if source == "-" and description_source == "-":
        raise ValueError("标准输入只能用于一个字段")
    if description_source is not None:
        args.description = read_text_input(description_source, lang)
    if source is not None:
        args.note = read_text_input(source, lang)
    if attach and not (args.note or "").strip():
        raise ValueError("请用 --note、--note-file 或 --note-stdin 提供附件正文")
    if args.note is None:
        return
    if "\0" in args.note:
        raise ValueError("正文不能包含空字符")
    if source is not None or attach:
        check_content(args.note.encode("utf-8"))
    if not attach and len(args.note) > 30000:
        hint = "正文超过 30000 字符，请拆分后提交"
        if args.command in ("create", "change"):
            hint += " · 使用 --note-as-attachment 保存完整正文，或用 --file 附加原文件"
        raise ValueError(hint + " (" + str(len(args.note)) + ")")


def arguments(commands) -> None:
    for name in WRITES:
        cmd = commands.add_parser(name)
        cmd.add_argument("task")
        if name == "progress":
            cmd.add_argument("event", choices=workflow.LABELS, help="进度操作")
            cmd.add_argument("--stage", help="指定项目的中间列")
        if name == "handoff":
            cmd.add_argument(
                "--to", dest="owner", required=True, help="接手人邮箱或唯一姓名"
            )
        note_arguments(cmd, "--summary", required=name != "handoff")
        if name != "handoff":
            cmd.add_argument("--outcome", choices=workflow.OUTCOMES, help="交付结果")
            cmd.add_argument("--changes", help="修改文件及改动说明")
        cmd.add_argument("--context", type=Path, help="UTF-8 交接说明文件")
        for key, label in zip(
            DETAILS[1:], ("关键决策", "验证结果", "遗留问题", "下一步")
        ):
            cmd.add_argument("--" + key.replace("_", "-"), dest=key, help=label)
        cmd.add_argument(
            "--file", dest="files", action="append", type=Path, help="交付文件，可重复"
        )
        cmd.add_argument("--resource", dest="resources", action="append")
        cmd.add_argument(
            "--commit", dest="commits", action="append", help="代码提交编号，可重复"
        )
        cmd.add_argument("--code-repo", type=Path, help="读取指定代码仓库的提交信息")
        cmd.add_argument("--notify", action="append")
        cmd.add_argument("--expected", action="append", help="核对任务状态版本，可重复")
    cmd = commands.add_parser("context")
    output = cmd.add_mutually_exclusive_group()
    output.add_argument(
        "--description",
        action="store_true",
        help="仅输出任务当前描述原文，适合重定向到文件",
    )
    output.add_argument(
        "--original-description",
        action="store_true",
        help="仅输出任务初始描述原文，适合重定向到文件",
    )
    cmd.add_argument(
        "--prompt", action="store_true", help="输出可粘贴给 Agent 的纯文本上下文"
    )
    cmd.add_argument("task")
    cmd.add_argument("--cached", action="store_true", help="仅读取本地缓存")
    cmd.add_argument(
        "--verify-files", action="store_true", help="校验任务关联文件，无需导出"
    )
    cmd.add_argument("--with-files", action="store_true", help="下载关联文件到新目录")
    cmd.add_argument("--output", type=Path, help="指定新的下载目录")


def cli_fields(args) -> dict:
    data = {k: v for k, v in vars(args).items() if v is not None}
    if args.context:
        data["context"] = local_bytes(args.context, 120000).decode("utf-8-sig")
    data["delivery"] = {k: data.pop(k) for k in DETAILS if k in data}
    if "changes" in data:
        data["delivery"]["changes"] = data.pop("changes")
    data["delivery"].update(code_info(args.code_repo, args.commits or []))
    data["delivery"]["files"] = data.pop("files", [])
    return data


def attach(event, fields, view, project, operation, git, check) -> list:
    """Build immutable upload events without moving the board ref."""
    raw = fields.get("delivery", {})
    if not isinstance(raw, dict) or not isinstance(raw.get("files", []), list):
        raise ValueError("无效的交付内容")
    info = {
        "type": operation,
        "commits": commit_ids(raw.get("commits", [])),
    }
    check_content(event["note"].encode())
    for key in (*DETAILS, "changes"):
        text = raw.get(key, "")
        if not isinstance(text, str) or len(text) > 30000 or "\0" in text:
            raise ValueError("交付说明每项最多 30000 字符")
        if text.strip():
            check_content(text.encode())
            info[key] = text
    if isinstance(fields.get("code_repo"), Path) and raw.get("repository"):
        # This metadata is supplied exclusively by the CLI after local inspection.
        for key in ("repository", "branch", "changed_files", "files_truncated"):
            info[key] = raw[key]
    uploads = upload_files(event, raw.get("files", []), view, project, git, check)
    info["attachments"] = [u["id"] for u in uploads]
    event["delivery"] = info
    return uploads


def upload_files(
    event, sources, view, project, git, check, paths=None, *, replacement=None
) -> list:
    """Stage task inputs and deliverables without persisting client paths."""
    if not isinstance(sources, list):
        raise ValueError("无效的附件")
    if not sources:
        return []
    names = {
        r["name"]
        for r in view["library"]
        if r["project"] == project and not r["folder"]
    }
    uploads = []
    for i, source in enumerate(sources):
        if isinstance(source, Path):
            name = source.name
            path = paths[i] if paths else name
            content = local_bytes(source, library.LIMIT)
        elif (
            isinstance(source, dict)
            and isinstance(source.get("name"), str)
            and isinstance(source.get("content"), str)
        ):
            name = source["name"].strip()
            path = source.get("relative") or name
            content = base64.b64decode(source["content"], validate=True)
        else:
            raise ValueError("无效的附件")
        check_name(name)
        if replacement:
            # Preserve the original relative path even for a renamed local copy.
            path = replacement
            original = path.rsplit("/", 1)[-1]
            if Path(name).suffix.lower() != Path(original).suffix.lower():
                raise ValueError("请选择与原附件格式相同的文件")
            name = original
            check_name(name)
        if path != name:
            if not bundles.path_for(path).endswith("/" + name):
                raise ValueError("附件路径无效")
            for component in path.split("/")[:-1]:
                check_name(component)
        if len(content) > library.LIMIT:
            raise ValueError("单文件上限为 20 MiB")
        check_content(content)
        upload = {k: event[k] for k in ("seq", "at", "author", "version", "by")}
        upload.update(id=secrets.token_hex(8), kind="upload", source_path=path)
        if name in names:
            name = upload["id"][:8] + "-" + name[-191:]
        names.add(name)
        library.populate(
            upload, dict(project=project, name=name, content=content), view, git
        )
        check(upload)
        uploads.append(upload)
    return uploads


def task_text(records: dict, first: dict, head: dict) -> tuple[str, str]:
    title = (
        records[head["title_revision"]]["title"]
        if head.get("title_revision")
        else first["title"]
    )
    description = (
        records[head["description_revision"]]["description"]
        if head.get("description_revision")
        else first["note"]
    )
    return title, description


def context(view: dict, tid: str, detail: dict) -> dict:
    index = {t["id"]: t for t in [*view["archived_links"], *view["tasks"]]}
    task = index[tid]
    project = library.project_for(view, task["project"])
    history = detail["history"]
    linked = set(task["resources"])
    for post in detail["comments"]:
        linked.update(post["attachments"])
    for record in history:
        linked.update(bundles.attachments(record))
    resources = [
        {
            k: r[k]
            for k in ("id", "name", "kind", "size", "folder", "sha256", "source_path")
            if k in r
        }
        for r in view["library"]
        if r["id"] in linked and r["project"] == project["id"]
    ]
    missing = sorted(linked.difference(r["id"] for r in resources))
    related = [
        {
            k: index[key].get(k)
            for k in ("id", "title", "owner", "stage", "completed", "archived")
        }
        for key in dict.fromkeys(
            [task["parent"], *task["children"], *task["depends_on"]]
        )
        if key in index
    ]
    return dict(
        task=task,
        last_delivery_id=next(
            (entry["id"] for entry in reversed(history) if entry.get("delivery")), ""
        ),
        workflow=workflow.suggest(project["stages"]),
        project={
            k: project[k] for k in ("id", "name", "stages", "role", "assignment_mode")
        },
        description=task_text(
            {e["id"]: e for e in history}, history[0], task["heads"][-1]
        )[1],
        related=related,
        resources=resources,
        batches=bundles.batches(history, resources),
        missing_resources=missing,
        **detail,
    )


def verified_files(head, items, resources, git):
    """Verify the committed bytes one file at a time, including legacy uploads."""
    index = {e["id"]: e for e in items}
    for item in resources:
        if item["kind"] == "upload":
            rid = item["id"]
            content = library.download(head, [index[rid]], rid, git)
            item["verified"] = True
            yield item, content


def export(head, items, resources, output, tid, git) -> Path:
    """Write into a fresh private directory. Never overwrite an existing path."""
    if output:
        output.mkdir(mode=0o700)
    else:
        output = Path(tempfile.mkdtemp(prefix=f"team-board-{tid}-", dir=Path.cwd()))
    try:
        for item, content in verified_files(head, items, resources, git):
            name = item["name"]
            if not re.fullmatch(r"[^/\\\x00-\x1f]+", name) or not re.fullmatch(
                "[0-9a-f]{16}", item["id"]
            ):
                raise ValueError("资料名称无效")
            # Keep the ID and file extension even for long Unicode file names.
            while len(name.encode("utf-8")) > 235:
                name = name[1:]
            dest = output / (item["id"] + "-" + name)
            with dest.open("xb") as stream:
                stream.write(content)
            item["path"] = str(dest.resolve())
    except Exception:
        shutil.rmtree(output)
        raise
    return output.resolve()
