"""Update the managed plugin package independently of the user's board data."""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

SOURCE = "https://github.com/zhenyangze/team-board-plugin.git"
REF = "refs/heads/main"
PLUGIN = "git-team-board"
SELECTOR = PLUGIN + "@kapok-team"
PACKAGE = Path(__file__).resolve().parents[3]
MARKET = Path.home().resolve() / ".local/share/kapok-team"
LIVE = MARKET / "plugins" / PLUGIN
CACHE = (
    Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")).resolve()
    / "plugins/cache/kapok-team"
    / PLUGIN
)
STATE = MARKET / ".team-board-update.json"
MARKER = MARKET / ".team-board-install"
SCRIPTS = Path("skills/team-board/scripts")
INTERVAL = 86400
FAILURES = (OSError, ValueError, subprocess.SubprocessError)


def digest(root):
    result = hashlib.sha256()
    for path in sorted(root.rglob("*")):
        if "__pycache__" in path.parts or path.suffix == ".pyc":
            continue
        if path.is_symlink():
            raise ValueError("插件目录包含符号链接")
        if path.is_file():
            result.update(path.relative_to(root).as_posix().encode() + b"\0")
            result.update(hashlib.sha256(path.read_bytes()).digest())
    return result.hexdigest()


class OlderVersion(ValueError):
    pass


def validate(root, minimum=None):
    try:
        main, compat = [
            json.loads((root / name).read_text(encoding="utf-8"))
            for name in ("plugin.json", ".codex-plugin/plugin.json")
        ]
        version = main["version"]
        if not (
            main["name"] == compat["name"] == PLUGIN
            and version == compat["version"]
            and re.fullmatch(r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)", version)
            and main["extensions"]["com.openai"]["interface"] == compat["interface"]
            and "name: team-board\n" in (root / SCRIPTS.parent / "SKILL.md").read_text()
        ):
            raise ValueError()
        if minimum and tuple(map(int, version.split("."))) < tuple(
            map(int, minimum.split("."))
        ):
            raise OlderVersion("远端插件版本较低，已跳过降级")
        for name in (
            "board.py",
            "updater.py",
            "settings.py",
            "web.py",
            "index.html",
            "board.js",
        ):
            if not (root / SCRIPTS / name).stat().st_size:
                raise ValueError()
        for name in ("assets/board.svg", "skills/team-board/scripts/en.json"):
            if not (root / name).is_file():
                raise ValueError()
        for path in root.rglob("*.py"):
            compile(path.read_bytes(), str(path), "exec")
        for path in root.rglob("*.json"):
            json.loads(path.read_bytes())
        return version
    except OlderVersion:
        raise
    except (KeyError, SyntaxError, TypeError, ValueError, OSError):
        raise ValueError("插件包校验失败") from None


def git(cwd, *args):
    # Ignore the caller's repository, URL rewrites, hooks and credential helpers.
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    # Carry over only the proxy selected for this exact public URL. Proxy
    # credentials, if configured, stay out of arguments, state and diagnostics.
    if args[0] in ("ls-remote", "fetch") and SOURCE.startswith("https://"):
        proxy = subprocess.run(
            ["git", "config", "--global", "--get-urlmatch", "http.proxy", SOURCE],
            cwd=cwd,
            env=env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=10,
        )
        if proxy.returncode == 0:
            env.update(
                GIT_CONFIG_COUNT="1",
                GIT_CONFIG_KEY_0="http.proxy",
                GIT_CONFIG_VALUE_0=proxy.stdout.decode().strip(),
            )
    env.update(
        GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_TERMINAL_PROMPT="0"
    )
    return subprocess.run(
        [
            "git",
            "-c",
            "core.hooksPath=/dev/null",
            "-c",
            "http.followRedirects=false",
            *args,
        ],
        cwd=cwd,
        env=env,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        check=True,
        timeout=60,
    ).stdout


def fetch(tmp, package, expected):
    """Export only ordinary plugin blobs. Never run the remote installer."""
    git(tmp, "init", "--bare", "source.git")
    repo = tmp / "source.git"
    git(repo, "fetch", "--depth=1", "--no-tags", "--no-recurse-submodules", SOURCE, REF)
    if git(repo, "rev-parse", "FETCH_HEAD").decode().strip() != expected:
        raise ValueError("更新期间远端已变化，请重试")
    tree = git(repo, "ls-tree", "-rz", f"{expected}:plugins/{PLUGIN}")
    for line in tree.rstrip(b"\0").split(b"\0"):
        meta, filename = line.decode().split("\t", 1)
        mode, kind, oid = meta.split()
        path = Path(filename)
        if (
            kind != "blob"
            or mode not in ("100644", "100755")
            or path.is_absolute()
            or ".." in path.parts
            or ".git" in path.parts
        ):
            raise ValueError("插件包校验失败")
        dest = package / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        with dest.open("xb") as out:
            out.write(git(repo, "cat-file", "blob", oid))
        if mode == "100755":
            dest.chmod(0o755)


def state():
    if not STATE.is_file():
        return {}
    data = json.loads(STATE.read_bytes())
    if (
        not isinstance(data, dict)
        or not isinstance(data.get("enabled"), bool)
        or not isinstance(data.get("version"), str)
        or not isinstance(data.get("digest"), str)
        or not isinstance(data.get("attempt", 0), int)
    ):
        raise ValueError("更新设置损坏，请重新安装插件")
    return data


def save(data):
    temp = STATE.with_suffix(".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False) + "\n")
    temp.replace(STATE)


def codex(*args):
    subprocess.run(
        ["codex", "plugin", *args],
        cwd=MARKET,
        check=True,
        timeout=60,
        stdin=subprocess.DEVNULL,
        capture_output=True,
    )


def activate(package, new_state):
    # Probe the CLI in isolation before changing the marketplace or Codex cache.
    subprocess.run(
        [sys.executable, "-E", "-B", str(package / SCRIPTS / "board.py"), "--help"],
        env=dict(os.environ, GIT_TEAM_BOARD_HOME=str(package.parent / "probe")),
        cwd=package,
        timeout=15,
        check=True,
        capture_output=True,
        stdin=subprocess.DEVNULL,
    )
    backup = package.parent / "previous"
    if LIVE.exists():
        LIVE.rename(backup)
    try:
        package.rename(LIVE)
        codex("add", SELECTOR)
        save(new_state)
    except BaseException:
        if LIVE.exists():
            LIVE.rename(package)
        if backup.exists():
            backup.rename(LIVE)
            try:
                codex("add", SELECTOR)
            except FAILURES:
                raise ValueError(
                    "旧版文件已恢复，请重新运行安装脚本修复 Codex 注册"
                ) from None
        raise


def due(data):
    return data.get("enabled") and time.time() - data.get("attempt", 0) >= INTERVAL


def update(data, action, tmp):
    if action in ("enable", "disable"):
        data.update(enabled=action == "enable")
        save(data)
        return
    if action == "auto" and not due(data):
        return
    if action != "check":
        data["attempt"] = int(time.time())
        save(data)
    stage = tmp / "plugin"
    try:
        reply = git(tmp, "ls-remote", "--exit-code", SOURCE, REF).decode().strip()
        if not re.fullmatch(r"[0-9a-f]{40}\s+refs/heads/main", reply):
            raise ValueError("无法确认 GitHub 主分支")
        revision = reply.split()[0]
        data.update(checked=int(time.time()), latest=revision, error="")
        if digest(LIVE) != data["digest"]:
            raise ValueError("安装目录有本地修改，已停止更新")
        if revision == data.get("revision"):
            data.update(result="current", latest_version=data["version"])
            save(data)
            return
        fetch(tmp, stage, revision)
        version = validate(stage, data["version"])
        fingerprint = digest(stage)
        data["latest_version"] = version
        # Recheck after download so a concurrent manual edit also wins.
        if digest(LIVE) != data["digest"]:
            raise ValueError("安装目录有本地修改，已停止更新")
        if fingerprint == data["digest"]:
            data.update(result="current", revision=revision)
        elif action == "check":
            data.update(result="available")
        else:
            activate(
                stage,
                dict(
                    data,
                    result="updated",
                    revision=revision,
                    digest=fingerprint,
                    version=version,
                ),
            )
            return
        save(data)
    except FAILURES as exc:
        message = (
            str(exc)
            if isinstance(exc, ValueError)
            else "插件更新失败，请检查网络和 Codex 安装"
        )
        data.update(result="failed", error=message)
        save(data)
        raise ValueError(message) from None


def managed():
    return (
        (PACKAGE == LIVE or PACKAGE.parent == CACHE)
        and MARKER.is_file()
        and STATE.is_file()
    )


def run(action):
    if not managed():
        raise ValueError("请通过 install.sh 安装后再管理更新")
    if action != "status":
        if action not in ("auto", "check", "apply", "disable", "enable"):
            raise ValueError("无效的更新操作")
        with (MARKET / ".update.lock").open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise ValueError("插件正在更新，请稍后重试") from None
            with tempfile.TemporaryDirectory(dir=MARKET) as folder:
                update(state(), action, Path(folder))
    data = state()
    data.pop("digest", None)
    return dict(data, source=SOURCE, branch="main", interval_hours=INTERVAL // 3600)


def schedule():
    """The user's foreground command never waits for GitHub or consumes its output."""
    try:
        if managed() and due(state()):
            subprocess.Popen(
                [sys.executable, "-B", str(LIVE / SCRIPTS / "updater.py"), "auto"],
                cwd=MARKET,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
    except (*FAILURES, TypeError):
        pass


def install():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--auto-update", action=argparse.BooleanOptionalAction, default=None
    )
    args = parser.parse_args(sys.argv[2:])
    if MARKET.exists() and not MARKER.is_file():
        raise ValueError(f"保留现有目录 {MARKET}")
    LIVE.parent.mkdir(parents=True, exist_ok=True)
    with (
        (MARKET / ".update.lock").open("a") as lock,
        tempfile.TemporaryDirectory(dir=MARKET) as folder,
    ):
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            data = state()
        except ValueError:
            data = {}
        enabled = (
            args.auto_update
            if args.auto_update is not None
            else data.get("enabled", False)
        )
        package = Path(folder) / "plugin"
        shutil.copytree(
            PACKAGE,
            package,
            ignore=shutil.ignore_patterns(".*cache*", "__pycache__", "*.pyc"),
        )
        version = validate(package)
        shutil.copytree(
            PACKAGE.parents[1] / ".agents", MARKET / ".agents", dirs_exist_ok=True
        )
        MARKER.touch()
        codex("marketplace", "add", str(MARKET))
        activate(
            package,
            dict(
                enabled=enabled,
                version=version,
                digest=digest(package),
                result="installed",
            ),
        )
        print(f"{SELECTOR} {version} · auto-update={enabled}")


if __name__ == "__main__":
    try:
        if sys.argv[1:] == ["auto"]:
            run("auto")
        elif sys.argv[1:2] == ["install"]:
            install()
    except FAILURES as exc:
        sys.exit(str(exc))
