"""Per-user plugin settings and a dedicated bare cache for each connection."""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

HOME = (
    Path(
        os.environ.get(
            "GIT_TEAM_BOARD_HOME", Path.home() / ".config" / "git-team-board"
        )
    )
    .expanduser()
    .resolve()
)
CONFIG = HOME / "settings.json"
DEFAULTS = Path(__file__).with_name("defaults.json")


def address(value: str) -> str:
    if (
        not isinstance(value, str)
        or not re.fullmatch(r"[^\s<>@,;]+@[^\s<>@,;]+", value.strip())
        or len(value) > 120
    ):
        raise ValueError("请使用成员的通知邮箱")
    return value.strip().lower()


def validate(data: dict) -> dict:
    result = {}
    for key in ("url", "branch", "name", "email"):
        value = data.get(key)
        if (
            not isinstance(value, str)
            or not value.strip()
            or any(ord(c) < 32 for c in value)
        ):
            raise ValueError("请填写仓库地址、看板分支、姓名和邮箱")
        result[key] = value.strip()
    url = result["url"]
    parsed = urlsplit(url)
    if not (
        re.fullmatch(r"[\w.-]+@[\w.-]+:[\w./~-]+", url)
        or (
            parsed.scheme in ("https", "ssh")
            and parsed.hostname
            and parsed.path
            and not parsed.password
            and not parsed.query
            and not parsed.fragment
            and (parsed.scheme == "ssh" or "@" not in parsed.netloc)
            and not re.search(r"\s", url)
        )
        or (Path(url).is_absolute() and Path(url).is_dir())
    ):
        raise ValueError("请用 SSH、无凭据的 HTTPS 地址或本机裸仓库绝对路径")
    if not re.fullmatch(r"[\w][\w./-]{0,150}", result["branch"]):
        raise ValueError("分支名无效")
    if len(result["name"]) > 80 or re.search(r"[<>]", result["name"]):
        raise ValueError("请检查姓名")
    result["email"] = address(result["email"])
    return result


def load() -> dict:
    return json.loads(
        (CONFIG if CONFIG.exists() else DEFAULTS).read_text(encoding="utf8")
    )


def connection(data: dict) -> str:
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()[:24]


def directory(data: dict) -> Path:
    return HOME / (connection(data) + ".git")


def run(
    *args: str,
    repo: Path | None = None,
    data: bytes = b"",
    optional: bool = False,
    index: str | None = None,
) -> bytes:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env["GIT_TERMINAL_PROMPT"] = "0"
    if index:
        env["GIT_INDEX_FILE"] = index
    command = ["git", "--no-replace-objects"]
    if repo:
        command.append(f"--git-dir={repo}")
    process = subprocess.run(
        [*command, *args],
        cwd=HOME,
        env=env,
        input=data,
        capture_output=True,
        timeout=60,
    )
    if optional and process.returncode == 1:
        return b""
    if process.returncode:
        if args[0] in ("push", "fetch", "ls-remote"):
            raise ValueError(
                f"git {args[0]} 失败。检查插件设置、权限和网络，若远端已更新请重新拉取。"
            )
        raise ValueError(
            process.stderr.decode(errors="replace").strip() or f"git {args[0]} 失败"
        )
    return process.stdout


def prepare(data: dict) -> Path:
    HOME.mkdir(mode=0o700, parents=True, exist_ok=True)
    repo = directory(data)
    run("check-ref-format", "refs/heads/" + data["branch"])
    if not (repo / "HEAD").exists():
        run("init", "--bare", str(repo))
    return repo


def save(values: dict) -> dict:
    data = validate(values)
    prepare(data)
    with tempfile.NamedTemporaryFile(
        dir=HOME, mode="w", encoding="utf8", delete=False
    ) as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(f.name, CONFIG)
    return data
