"""Device-only inbox alerts. Cursor and preference changes run under board.lock."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time

import languages
import settings

TYPES = ("direct", "mention", "assignment", "comment", "update")
DEFAULTS = dict(
    in_app=True,
    desktop=False,
    sound=False,
    background=False,
    quiet="",
    types=list(TYPES),
)
INTERVAL = 30


def path(key, suffix="json"):
    return settings.HOME / f"alerts-{key}.{suffix}"


def read(key):
    file = path(key)
    return json.loads(file.read_text()) if file.exists() else {}


def save(key, state):
    with tempfile.NamedTemporaryFile(mode="w", dir=settings.HOME, delete=False) as f:
        json.dump(state, f)
    os.replace(f.name, path(key))


def preferences(state, changes=None):
    prefs = {**DEFAULTS, **state.get("options", {})}
    if changes is None:
        return prefs
    if not isinstance(changes, dict) or changes.keys() - DEFAULTS.keys():
        raise ValueError("请检查提醒选项")
    prefs.update(changes)
    if any(
        type(prefs[k]) is not bool for k in ("desktop", "background", "sound", "in_app")
    ):
        raise ValueError("请检查提醒选项")
    types = prefs["types"]
    if not isinstance(types, list) or not types or any(v not in TYPES for v in types):
        raise ValueError("请至少选择一种消息类型")
    quiet = prefs["quiet"]
    if not isinstance(quiet, str) or (
        quiet
        and (
            not re.fullmatch(
                r"(?:[01]\d|2[0-3]):[0-5]\d-(?:[01]\d|2[0-3]):[0-5]\d", quiet
            )
            or quiet[:5] == quiet[-5:]
        )
    ):
        raise ValueError("请设置不同的免打扰起止时间")
    if changes.get("background") and "desktop" not in changes:
        prefs["desktop"] = True
    if not prefs["desktop"]:
        prefs["background"] = False
    return prefs


def muted(quiet, now):
    if not quiet:
        return False
    start, end = quiet.split("-")
    return start <= now < end if start < end else now >= start or now < end


def category(event, email):
    if email in event.get("mentions", []):
        return "mention"
    if event["kind"] == "message":
        return "direct"
    if event.get("discussion"):
        return "comment"
    if (event.get("assigned") or event.get("request_acceptance")) and event.get(
        "owner"
    ) == email:
        return "assignment"
    return "update"


def native(count, desktop, sound, lang):
    """Only a fixed label and an integer can reach the OS, never Git content."""
    text = f"你有 {count} 条新消息" if lang == "zh-CN" else f"New messages · {count}"
    title = "Git Team Board"
    commands = []
    if sys.platform == "darwin":
        if desktop:
            script = f'display notification "{text}" with title "{title}"'
            commands.append(["/usr/bin/osascript", "-e", script])
        if sound:
            commands.append(["/usr/bin/afplay", "/System/Library/Sounds/Glass.aiff"])
    elif sys.platform == "linux" and shutil.which("powershell.exe"):
        # The board runs under WSL on Windows. No user text in PowerShell.
        script = "[System.Media.SystemSounds]::Asterisk.Play();" if sound else ""
        if desktop:
            script += (
                "Add-Type -AssemblyName System.Windows.Forms;"
                "$n=New-Object System.Windows.Forms.NotifyIcon;"
                "$n.Icon=[System.Drawing.SystemIcons]::Information;$n.Visible=$true;"
                f"$n.ShowBalloonTip(4000,'{title}','{text}',0);"
                "Start-Sleep -Seconds 4;$n.Dispose()"
            )
        commands.append(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script]
        )
    else:
        if desktop:
            commands.append(
                [
                    "notify-send",
                    "-a",
                    title,
                    "-h",
                    "boolean:suppress-sound:true",
                    title,
                    text,
                ]
            )
        if sound:
            commands.append(["canberra-gtk-play", "-i", "message-new-instant"])
    for cmd in commands:
        try:
            subprocess.run(
                cmd,
                check=True,
                timeout=10,
                stdin=subprocess.DEVNULL,
                capture_output=True,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            raise ValueError("提醒发送失败，请检查系统权限和通知工具") from exc


def worker(key, start=False):
    """The child inherits the locked descriptor. No PID files or signals."""
    with path(key, "lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
        if not start:
            return False
        fd = lock.fileno()
        process = subprocess.Popen(
            [sys.executable, "-B", str(Path(__file__).resolve()), key, str(fd)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            cwd=settings.HOME,
            pass_fds=(fd,),
            start_new_session=True,
        )
        # Reap the child if this server lives longer than the watcher.
        threading.Thread(target=process.wait, daemon=True).start()
        return True


def configure(key, changes=None):
    state = read(key)
    prefs = preferences(state, changes)
    if changes is not None:
        state["options"] = prefs
        save(key, state)
    running = worker(key, bool(changes is not None and prefs["background"]))
    warning = (
        "提醒发送失败，请检查系统权限和通知工具" if path(key, "error").exists() else ""
    )
    if prefs["background"] and path(key, "offline").exists():
        warning = "后台拉取失败，将自动重试"
    return dict(options=prefs, running=running and prefs["background"], warning=warning)


def scan(key, tree, collect, visible, lang):
    state = read(key)
    prefs = preferences(state)
    info = dict(desktop=prefs["desktop"], background=prefs["background"])
    if visible and prefs["desktop"]:
        path(key, "foreground").touch(mode=0o600)
        if prefs["background"]:
            worker(key, True)
    if not visible and not prefs["desktop"]:
        return info
    if tree == state.get("tree"):
        return info
    previous = state.get("tree")
    banner = visible and prefs["in_app"]
    desktop = prefs["desktop"] and not banner
    if (
        previous is not None
        and tree
        and (banner or desktop or prefs["sound"])
        and not muted(prefs["quiet"], datetime.now().strftime("%H:%M"))
    ):
        notice = collect(previous, prefs["types"])
        if notice["count"]:
            if banner:
                info["notice"] = notice
            if desktop or prefs["sound"]:
                info["native"] = (notice["count"], desktop, prefs["sound"], lang)
    # The first successful poll establishes a baseline, including an empty inbox.
    state["tree"] = tree
    save(key, state)
    return info


_sender = ThreadPoolExecutor(max_workers=1)


def deliver(key, info):
    args = info.pop("native", None)
    if not args:
        return

    def send():
        try:
            native(*args)
            path(key, "error").unlink(missing_ok=True)
        except ValueError:
            path(key, "error").touch(mode=0o600)

    _sender.submit(send)


def arguments(cmd):
    for flag, help_text in (
        ("in-app", "站内提醒"),
        ("desktop", "系统通知"),
        ("sound", "提示音"),
        ("background", "后台监听"),
    ):
        cmd.add_argument("--" + flag, choices=("on", "off"), help=help_text)
    cmd.add_argument("--quiet", metavar="HH:MM-HH:MM|off", help="免打扰时段")
    cmd.add_argument("--types", nargs="+", choices=TYPES, help="提醒类型")
    cmd.add_argument("--test", action="store_true", help="测试系统通知")


def cli(args, action, lang):
    changes = {
        k: getattr(args, k) == "on"
        for k in ("in_app", "desktop", "sound", "background")
        if getattr(args, k) is not None
    }
    if args.quiet is not None:
        changes["quiet"] = "" if args.quiet == "off" else args.quiet
    if args.types:
        changes["types"] = args.types
    result = action("alerts", {"options": changes or None})
    if args.test:
        native(1, True, result["options"]["sound"], lang)
    if result["warning"]:
        result["warning"] = languages.translate(result["warning"], lang)
    return result


def recently_visible(key):
    marker = path(key, "foreground")
    return marker.exists() and 0 <= time.time() - marker.stat().st_mtime <= 12


def loop(key, fd):
    import board

    board.LANG = languages.current()
    board.connect()
    next_check = 0
    while (
        settings.connection(settings.load()) == key
        and preferences(read(key))["background"]
    ):
        if time.monotonic() >= next_check:
            if not recently_visible(key):
                try:
                    board.action("watch-alerts", {"connection": key})
                    path(key, "offline").unlink(missing_ok=True)
                except (OSError, ValueError, KeyError, subprocess.TimeoutExpired):
                    path(key, "offline").touch(mode=0o600)
                next_check = time.monotonic() + INTERVAL
        time.sleep(1)
    os.close(fd)


if __name__ == "__main__":
    loop(sys.argv[1], int(sys.argv[2]))
