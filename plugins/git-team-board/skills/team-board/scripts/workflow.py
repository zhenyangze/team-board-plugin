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


DECISIONS = ("approve", "reject")
SUBMISSIONS = ("submit", "complete")
OUTCOMES = ("fixed", "not-reproduced", "report", "delivered")


def reviewer(task, project, me):
    return project["role"] in ("owner", "admin") or me == task["creator"]


def ready(task):
    if task["blocked"] or task["conflict"] or task["archived"]:
        raise ValueError("请先完成前置任务或解决关联问题")
    if task["children_done"] != len(task["children"]):
        raise ValueError("请先完成全部子任务")
    if not task.get("goal"):
        raise ValueError("请创建者或管理员先确认交付目标")


def submission(task, fields, event):
    """Review assertions are explicit. A free-form note never means approval."""
    ready(task)
    if task.get("review_id"):
        raise ValueError("已提交验收，请先退回修改")
    outcome = fields.get("outcome")
    allowed = {"fix": ("fixed", "not-reproduced"), "report": ("report",)}
    if outcome not in allowed.get(task["goal"], ("delivered",)):
        raise ValueError("请选择与目标相符的交付结果")
    proof = event["delivery"]
    if not proof.get("verification", "").strip() or fields.get("automatic_note"):
        raise ValueError("请填写实际结果和验证记录")
    if proof.get("remaining"):
        raise ValueError("仍有遗留问题，请先记录进度")
    if outcome == "fixed" and not (proof.get("commits") or proof.get("changes")):
        raise ValueError("请提供修改文件及改动说明或代码提交编号")
    proof["outcome"] = outcome
    event["submitted"] = True


def return_stage(task, stages):
    if task["blocked"]:
        return stages[0]
    return suggest(stages)["active"] or stages[0]


def decide(operation, fields, task, project, me, event):
    if not reviewer(task, project, me):
        raise ValueError("仅任务创建者或项目管理员可验收")
    if not task.get("review_id") or fields.get("expected") != [task["review_id"]]:
        raise ValueError("请先查看最新提交的验收记录")
    stages = project["stages"]
    if operation == "approve":
        ready(task)
        if fields.get("confirm") is not True:
            raise ValueError("请人工核对交付记录并确认验收")
        target = stages[-1]
    else:
        target = return_stage(task, stages)
    event.update(decision=operation, reviewed=task["review_id"])
    return target
