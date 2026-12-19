"""Real Git regression tests for explicit, version-bound acceptance."""

import unittest
import test_directory


class ReviewTest(unittest.TestCase):
    setUp = test_directory.DirectoryTest.setUp
    cli = test_directory.DirectoryTest.cli
    register = test_directory.DirectoryTest.register

    def task(self, *args):
        tid = self.cli(
            "pm", "create", self.pid, "检查插件翻译问题", "--owner", "王川", *args
        )["id"]
        self.cli("dev", "context", tid)
        return tid

    def test_inspection_cannot_close_repair(self):
        tid = self.task()
        c = self.cli
        c("dev", "progress", tid, "start", "--note", "开始排查")
        c("dev", "complete", tid, "--summary", "发现问题", fail="确认交付目标")
        c("dev", "change", tid, "--goal", "report", fail="管理员")
        c("pm", "context", tid)
        c("pm", "change", tid, "--goal", "fix", "--criteria", "切换中英文\n重开弹窗")
        before = c("dev", "context", tid)
        self.assertEqual(before["task"]["goal"], "fix")
        for target in ("待验收", "已完成"):
            c(
                "dev",
                "change",
                tid,
                "--stage",
                target,
                "--note",
                "检查结束",
                fail="提交验收",
            )
        submit = ("dev", "submit", tid, "--summary", "已检查翻译")
        c(*submit, "--outcome", "report", "--verification", "检查完成", fail="相符")
        c(*submit, "--outcome", "fixed", "--changes", "修复", fail="验证记录")
        c(*submit, "--outcome", "fixed", "--verification", "检查完成", fail="改动说明")
        c(
            *submit,
            "--outcome",
            "fixed",
            "--verification",
            "未通过",
            "--remaining",
            "仍有漏译",
            fail="遗留问题",
        )
        self.assertEqual(c("pm", "context", tid)["revision"], before["revision"])
        review = c(
            "dev",
            "complete",
            tid,
            "--summary",
            "已修复弹窗",
            "--outcome",
            "fixed",
            "--changes",
            "dialog.ts 切换后刷新",
            "--verification",
            "双向切换通过",
        )
        self.assertFalse(review["completed"])
        self.assertEqual(review["stage"], "待验收")
        approve = ("approve", tid, "--expected", review["id"], "--confirm")
        c("dev", *approve, fail="管理员")
        c(
            "dev",
            "reject",
            tid,
            "--note",
            "自审",
            "--expected",
            review["id"],
            fail="管理员",
        )
        c("pm", "reject", tid, "--note", "请补充英文设置页", "--expected", review["id"])
        c("pm", *approve, fail="最新提交")
        state = c("dev", "context", tid)["task"]
        self.assertEqual(state["stage"], "进行中")
        self.assertFalse(state["review_id"])
        revised = c(
            "dev",
            "progress",
            tid,
            "review",
            "--summary",
            "修复完成",
            "--verification",
            "回归通过",
            "--commit",
            "abc1234",
            "--outcome",
            "fixed",
        )
        c("pm", *approve, fail="最新提交")
        result = c("pm", "approve", tid, "--confirm", "--expected", revised["id"])
        self.assertTrue(result["synced"])
        final = c("dev", "context", tid)
        self.assertTrue(final["task"]["completed"])
        self.assertEqual(final["last_delivery_id"], revised["id"])
        self.assertEqual(final["history"][-1]["reviewed"], revised["id"])
        self.assertEqual(c("dev", "inbox")[0]["decision"], "approve")

    def test_changed_goal_invalidates_submission_in_two_columns(self):
        self.pid = self.cli("pm", "project", "双列", "--stages", "Open", "Done")["id"]
        tid = self.task("--goal", "report")
        c = self.cli
        review = c(
            "dev",
            "submit",
            tid,
            "--outcome",
            "report",
            "--summary",
            "存在缺失",
            "--verification",
            "附复现步骤",
        )
        self.assertEqual(review["stage"], "Open")
        state = c("pm", "context", tid)["task"]
        self.assertFalse(state["completed"])
        self.assertEqual(state["review_id"], review["id"])
        c("pm", "change", tid, "--goal", "fix")
        c(
            "pm",
            "approve",
            tid,
            "--confirm",
            "--expected",
            review["id"],
            fail="最新提交",
        )
        self.assertFalse(c("dev", "context", tid)["task"]["completed"])

    def test_changed_criteria_return_to_active_but_comments_keep_review(self):
        tid = self.task("--goal", "更新翻译文件")
        c = self.cli
        review = c(
            "dev",
            "submit",
            tid,
            "--outcome",
            "delivered",
            "--summary",
            "更新词条",
            "--verification",
            "双向切换通过",
        )
        c("pm", "context", tid)
        c("pm", "comment", tid, "--note", "我来复核")
        self.assertEqual(c("pm", "context", tid)["task"]["review_id"], review["id"])
        c("pm", "change", tid, "--criteria", "请覆盖移动端")
        card = c("dev", "context", tid)["task"]
        self.assertFalse(card["review_id"])
        self.assertEqual(card["stage"], "进行中")
        c(
            "pm",
            "approve",
            tid,
            "--expected",
            review["id"],
            "--confirm",
            fail="最新提交",
        )

    def test_admin_approval_requires_fresh_remote(self):
        self.register("qa", "验收")
        self.cli("pm", "role", self.pid, "qa@example.org", "admin")
        tid = self.task("--goal", "fix")
        review = self.cli(
            "dev",
            "submit",
            tid,
            "--outcome",
            "not-reproduced",
            "--summary",
            "未复现",
            "--verification",
            "中英文弹窗双向切换，无异常",
        )
        approve = ("qa", "approve", tid, "--confirm", "--expected", review["id"])
        self.cli("qa", "context", tid)
        offline = self.remote.rename(self.root / "offline.git")
        try:
            self.cli(*approve, fail="联网后重试")
        finally:
            offline.rename(self.remote)
        self.assertFalse(self.cli("qa", "context", tid)["task"]["completed"])
        self.assertTrue(self.cli(*approve)["completed"])
