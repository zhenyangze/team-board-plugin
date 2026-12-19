"""Local-only display preference. Never translate project or task content."""

from __future__ import annotations
import json
import os
import tempfile
from pathlib import Path

import settings

DENSITIES = ("compact", "standard")
CHOICES = ("auto", "zh-CN", "en")
EN = json.loads(Path(__file__).with_name("en.json").read_text(encoding="utf-8"))


def preference() -> str:
    path = settings.HOME / "language"
    return path.read_text().strip() if path.exists() else "auto"


def density() -> str:
    path = settings.HOME / "density"
    if path.is_file() and path.read_text().strip() == "standard":
        return "standard"
    return "compact"


def save(value: str, key: str = "language") -> None:
    choices = {"language": CHOICES, "density": DENSITIES}
    if key not in choices or value not in choices[key]:
        raise ValueError("Unsupported display preference")
    settings.HOME.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=settings.HOME, mode="w", delete=False) as f:
        f.write(value)
    os.replace(f.name, settings.HOME / key)


def pins(connection, project=None, pinned=False):
    """Device-only navigation preferences, scoped to the configured board."""
    path = settings.HOME / ("pins-" + connection)
    rows = path.read_text().splitlines() if path.exists() else []
    if project is not None:
        rows = [i for i in rows if i != project]
        if pinned:
            rows.insert(0, project)
        with tempfile.NamedTemporaryFile(
            dir=settings.HOME, mode="w", delete=False
        ) as f:
            f.write("\n".join(rows))
        os.replace(f.name, path)
    return rows


def current() -> str:
    pref = preference()
    if pref != "auto":
        return pref
    loc = os.getenv("LC_ALL") or os.getenv("LC_MESSAGES") or os.getenv("LANG", "")
    return (
        "zh-CN"
        if loc.lower().startswith(("zh", "c.", "posix")) or loc in ("C", "")
        else "en"
    )


def translate(message: str, lang: str) -> str:
    if lang != "en":
        return message
    for zh in sorted(EN, key=len, reverse=True):
        if zh in message:
            message = message.replace(zh, EN[zh])
    return message


COMMANDS = {
    "alerts": "本机消息提醒",
    "update-file": "更新附件",
    "unlink-file": "移除附件关联",
    "bundle": "下载附件 ZIP",
    "baseline": "设为定稿",
    "adopt": "确认采用",
    "update": "从 GitHub 更新本机插件",
    "progress": "记录任务进度或提交验收",
    "context": "读取任务交付上下文",
    "submit": "提交验收",
    "approve": "确认验收通过",
    "reject": "退回修改",
    "complete": "提交验收（兼容旧命令，不直接完成）",
    "handoff": "转交任务",
    "tree": "查看子任务树",
    "comments": "查看讨论",
    "comment": "发表评论",
    "edit-comment": "编辑评论",
    "withdraw": "撤回评论",
    "react": "表情回应",
    "focus": "查看个人工作台",
    "accept": "发送交接回执（可选）",
    "claim": "认领任务",
    "report": "项目报表",
    "configure": "仓库设置",
    "ui": "打开看板",
    "serve": "启动本机看板服务",
    "pull": "拉取团队看板",
    "push": "推送更新",
    "sync": "立即同步",
    "project": "新建项目",
    "create": "创建任务",
    "change": "更新任务",
    "note": "追加上下文",
    "show": "查看任务",
    "archive": "归档任务",
    "restore": "恢复任务",
    "members": "搜索项目与团队成员",
    "auto-archive": "查看或设置项目自动归档",
    "assignment-mode": "设置任务分配模式",
    "role": "设置项目角色",
    "roles": "查看项目角色与默认权限",
    "library": "项目资料库",
    "mkdir": "新建文件夹",
    "upload": "上传文件",
    "download": "下载文件",
    "preview": "预览文本或表格",
    "message": "发消息",
    "inbox": "收件箱",
    "file": "归档消息",
    "unfile": "恢复消息",
    "read": "标为已读",
    "language": "显示语言",
    "density": "项目看板密度",
}


def describe(parser, commands, lang):
    def tr(text):
        return translate(text, lang)

    parser.description = tr("Git 团队看板")
    parser.epilog = "\n".join(
        f"{cmd:12} {tr(label)}" for cmd, label in COMMANDS.items()
    )
    labels = {
        "--since": "开始日期",
        "--until": "结束日期",
        "--csv": "导出 CSV",
        "--due": "截止日期 YYYY-MM-DD",
        "--priority": "优先级 P0–P3",
        "--parent": "父任务编号",
        "--depends-on": "前置任务编号，可重复",
        "--resource": "资料编号，可重复",
        "--blocked": "仅显示受阻任务",
        "--overdue": "仅显示逾期任务",
        "--owner": "负责人邮箱或唯一姓名",
        "--note": "交接上下文",
        "--folder": "文件夹编号",
        "--notify": "通知邮箱，可重复",
        "--clear-parent": "解除父任务",
        "--clear-dependencies": "清空前置任务",
        "--clear-due": "清空截止日期",
        "--clear-resources": "解除资料关联",
        "--lang": "显示语言",
    }
    for cmd, sub in [("", parser), *commands.choices.items()]:
        if cmd:
            sub.description = tr(COMMANDS[cmd])
        if cmd == "role":
            sub.epilog = tr(
                "用 '*' 设置未列名成员的默认角色（member 或 viewer），用 inherit 清除个人设置。"
            )
        if lang == "zh-CN":
            sub._positionals.title = "位置参数"
            sub._optionals.title = "选项"
        for option in sub._actions:
            flag = option.option_strings[0] if option.option_strings else ""
            if flag == "--note" and cmd in ("comment", "edit-comment"):
                option.help = tr("评论正文，支持 Markdown 和 @邮箱")
            elif flag == "--note" and "--summary" in option.option_strings:
                option.help = tr("交付摘要")
            elif flag in labels:
                option.help = tr(labels[flag])
            elif flag == "-h" and lang == "zh-CN":
                option.help = "显示帮助并退出"
            elif option.help:
                option.help = tr(option.help)
