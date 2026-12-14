"""Map execution updates onto each project's existing, non-final columns."""

from __future__ import annotations

import re

LABELS = {
    "start": "开始工作",
    "milestone": "阶段进展",
    "blocked": "工作受阻",
    "resume": "恢复工作",
    "review": "提交验收",
}
ALIASES = {
    "active": {
        "进行中",
        "开发",
        "开发中",
        "处理中",
        "实施中",
        "执行中",
        "inprogress",
        "doing",
        "development",
        "indevelopment",
        "working",
    },
    "blocked": {
        "阻塞",
        "受阻",
        "已阻塞",
        "暂停",
        "已暂停",
        "blocked",
        "onhold",
        "paused",
    },
    "review": {
        "待验收",
        "验收",
        "验收中",
        "待审核",
        "审核中",
        "待评审",
        "评审中",
        "review",
        "inreview",
        "pendingreview",
        "readyforreview",
        "codereview",
        "qa",
        "待测试",
    },
}


def suggest(stages: list) -> dict:
    result = {}
    for key, aliases in ALIASES.items():
        matches = [
            stage
            for stage in stages[1:-1]
            if re.sub(r"[\s_-]+", "", stage.casefold()) in aliases
        ]
        result[key] = matches[0] if len(matches) == 1 else None
    return result


def transition(
    task: dict, stages: list, me: str, event: str, override: str | None
) -> str:
    if event not in LABELS:
        raise ValueError("未知的进度操作")
    if task["stage"] == stages[-1]:
        raise ValueError("请先重新打开末列任务")
    if task["owner"] != me and not (event == "start" and not task["owner"]):
        raise ValueError("仅当前负责人可记录进度，未分配的任务可通过 start 认领")
    if task["blocked"] and event in ("start", "resume", "review"):
        raise ValueError("请先完成前置任务或解决关联问题")
    if event == "review" and task["children_done"] != len(task["children"]):
        raise ValueError("请先完成全部子任务")
    current = task["stage"]
    if override is not None:
        if event == "milestone" or override not in stages[1:-1]:
            raise ValueError("仅阶段变更可指定项目的中间列")
        target = override
    else:
        if event == "milestone" or (event == "start" and current != stages[0]):
            return current
        key = "active" if event in ("start", "resume") else event
        target = suggest(stages)[key]
    # Dependency rules forbid moving a waiting task out of the first column.
    if event == "blocked" and task["blocked"]:
        return current
    return target or current
