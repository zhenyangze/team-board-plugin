"""Per-user plugin settings and a dedicated bare cache for each connection."""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import tempfile
import sys
from pathlib import Path
from urllib.parse import unquote, urlsplit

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


def split_credentials(url: str) -> tuple[str, tuple[str, str] | None]:
    """Accept pasted HTTPS userinfo, but never send it to Git as a URL."""
    if not isinstance(url, str) or re.search(r"[\x00-\x1f\x7f]", url):
        raise ValueError("请检查仓库地址")
    url = url.strip()
    # Some chat clients copy links as [address](address).
    match = re.fullmatch(r"\[[^\]]*\]\(([^\s]+)\)", url)
    if match:
        url = match[1]
    if url.startswith("~/"):
        url = str(Path(url).expanduser())
    if "://" not in url or url.startswith("/"):
        return url, None
    try:
        parsed = urlsplit(url)
        if parsed.scheme != "https" or "@" not in parsed.netloc:
            return url, None
        host = parsed.netloc.rsplit("@", 1)[1]
        if parsed.password is None:
            return url, None
        username = unquote(parsed.username or "", errors="strict")
        password = unquote(parsed.password or "", errors="strict")
        path = unquote(parsed.path, errors="strict")
        if (
            not username
            or not password
            or not parsed.hostname
            or parsed.query
            or parsed.fragment
            or not path.strip("/")
            or re.search(r"[\x00-\x1f\x7f]", username + password + path)
            or re.search(r"[\s%\\]", host)
            or parsed.port == 0
        ):
            raise ValueError
        return parsed._replace(netloc=host).geturl(), (username, password)
    except ValueError:
        raise ValueError(
            "请检查 HTTPS 地址。凭据中的特殊字符需使用 URL 编码。"
        ) from None


def store_credentials(repo: Path, url: str, auth: tuple[str, str]) -> None:
    """Keep secrets on the helper's stdin. Configure only this bare repository."""
    username, password = auth
    helper = "osxkeychain" if sys.platform == "darwin" else "libsecret"
    parsed = urlsplit(url)
    target = f"protocol=https\nhost={parsed.netloc}\npath={unquote(parsed.path.lstrip('/'))}\nusername={username}\n"
    try:
        run(
            "credential-" + helper,
            "store",
            repo=repo,
            data=(target + "password=" + password + "\n\n").encode(),
        )
        run("config", "--local", "credential.useHttpPath", "true", repo=repo)
        run("config", "--local", "credential.username", username, repo=repo)
        run("config", "--local", "--replace-all", "credential.helper", "", repo=repo)
        run("config", "--local", "--add", "credential.helper", helper, repo=repo)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        raise ValueError(
            f"无法保存凭据。请检查系统的 Git {helper} 凭据助手，或使用 SSH。"
        ) from None


def validate_url(url: str) -> str:
    # Keep remote paths intact, including leading /, ~user and optional .git.
    if Path(url).is_absolute():
        return url
    if "://" not in url:
        if re.fullmatch(
            r"(?:[\w.][\w.+-]*@)?(?:[\w][\w.-]*|\[[0-9a-fA-F:]+\]):(?!:)[\w./~+@%-]+",
            url,
        ):
            return url
        raise ValueError("请填写 Git 地址、SSH 别名加路径或本机绝对路径")
    try:
        parsed = urlsplit(url)
        scheme = parsed.scheme
        host = parsed.hostname
        port = parsed.port
        path = unquote(parsed.path, errors="strict")
        user = unquote(parsed.username or "", errors="strict")
    except ValueError:
        raise ValueError("请检查仓库地址和端口") from None
    if (
        parsed.password is not None
        or parsed.query
        or parsed.fragment
        or not path.strip("/")
        or re.search(r"[\x00-\x1f\x7f]", path + user)
        or re.search(r"\s|\\", url)
        or user.startswith("-")
        or port == 0
        or "%" in parsed.netloc.rsplit("@", 1)[-1]
    ):
        raise ValueError(
            "请检查路径，只有 HTTPS 支持用户名加令牌，请勿在地址中附加查询参数"
        )
    if (
        scheme == "file"
        and parsed.netloc in ("", "localhost")
        and parsed.path.startswith("/")
    ):
        return url
    if (
        scheme in ("ssh", "git+ssh", "ssh+git", "git", "http", "https")
        and host
        and not host.startswith("-")
    ):
        if "@" in parsed.netloc and (
            not user or scheme in ("http", "git") or parsed.netloc.count("@") != 1
        ):
            raise ValueError("请用 HTTPS 或 SSH 传递认证信息")
        if scheme in ("git+ssh", "ssh+git"):
            return parsed._replace(scheme="ssh").geturl()
        return url
    raise ValueError("支持 HTTPS、HTTP、SSH、git://、file:// 和本机绝对路径")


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
    result["url"] = validate_url(result["url"])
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


def _digest(data: dict) -> str:
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()[:24]


def _identity_key(data: dict) -> str:
    return _digest({k: data[k] for k in ("url", "branch", "email")})


def connection(data: dict) -> str:
    # Before 1.24 the display name was part of the cache key. Keep the
    # existing repository, credential helpers, pins and alerts in place.
    key = _identity_key(data)
    binding = HOME / ("cache-" + key)
    if binding.is_file():
        legacy = binding.read_text().strip()
        if re.fullmatch("[a-f0-9]{24}", legacy):
            return legacy
    legacy = _digest(data)
    return legacy if (HOME / (legacy + ".git") / "HEAD").is_file() else key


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
    key = _identity_key(data)
    binding = HOME / ("cache-" + key)
    if repo.stem != key and not binding.exists():
        with tempfile.NamedTemporaryFile(dir=HOME, mode="w", delete=False) as f:
            f.write(repo.stem)
        os.replace(f.name, binding)
    run("check-ref-format", "refs/heads/" + data["branch"])
    if not (repo / "HEAD").exists():
        run("init", "--bare", str(repo))
    return repo


def save(values: dict) -> dict:
    url, auth = split_credentials(values.get("url", ""))
    data = validate({**values, "url": url})
    repo = prepare(data)
    if auth:
        store_credentials(repo, data["url"], auth)
    with tempfile.NamedTemporaryFile(
        dir=HOME, mode="w", encoding="utf8", delete=False
    ) as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(f.name, CONFIG)
    return data
