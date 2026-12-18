"""Exercise persistent CC lists across distinct clones of one Git board."""

import unittest

import test_directory


class CcTest(unittest.TestCase):
    setUp = test_directory.DirectoryTest.setUp
    cli = test_directory.DirectoryTest.cli
    register = test_directory.DirectoryTest.register

    def messages(self, user):
        return [row["id"] for row in self.cli(user, "inbox", "--project", self.pid)]

    def test_multiple_recipients_follow_task_without_duplicate_assignments(self):
        self.register("qa", "测试")
        self.register("ux", "设计")
        tid = self.cli(
            "pm",
            "create",
            self.pid,
            "结算",
            "--owner",
            "王川",
            "--cc",
            "测试",
            "--cc",
            "设计",
            "--cc",
            "QA@example.org",
            "--cc",
            "dev@example.org",
            "--notify",
            "qa@example.org",
        )["id"]
        card = self.cli("qa", "context", tid)["task"]
        cc = ["dev@example.org", "qa@example.org", "ux@example.org"]
        self.assertEqual(card["cc"], cc)
        self.assertEqual(card["owner"], "dev@example.org")
        self.assertFalse(self.cli("qa", "show", "--mine")["tasks"])
        self.assertEqual(self.messages("dev"), [tid])
        self.assertEqual(self.messages("pm"), [])
        update = self.cli("dev", "progress", tid, "start", "--note", "开发")["id"]
        comment = self.cli("pm", "comment", tid, "--note", "请 @qa@example.org 确认")[
            "id"
        ]
        self.assertEqual(self.messages("dev"), [comment, tid])
        for user in ("qa", "ux"):
            self.assertEqual(self.messages(user), [comment, update, tid])
        archive = self.cli("pm", "archive", tid, "--note", "待定")["id"]
        restore = self.cli("pm", "restore", tid, "--note", "重启")["id"]
        self.assertEqual(self.cli("ux", "context", tid)["task"]["cc"], cc)
        self.assertEqual(self.messages("ux")[:2], [restore, archive])
        self.cli("pm", "handoff", tid, "--to", "测试", "--summary", "请验收")
        self.assertEqual(self.cli("dev", "context", tid)["task"]["cc"], cc)
        self.assertEqual(len(self.messages("qa")), 6)

    def test_replacement_clear_and_stale_cli_writer(self):
        self.register("qa", "测试")
        self.register("ux", "设计")
        tid = self.cli(
            "pm", "create", self.pid, "修改", "--owner", "王川", "--cc", "测试"
        )["id"]
        self.cli("dev", "pull")
        replaced = self.cli("pm", "change", tid, "--cc", "设计")["id"]
        note = self.cli("dev", "note", tid, "--note", "说明")["id"]
        self.cli(
            "dev",
            "change",
            tid,
            "--cc",
            "测试",
            "--expected",
            tid,
            fail="任务状态已更新",
        )
        self.assertEqual(self.messages("qa"), [tid])
        self.assertEqual(self.messages("ux"), [note, replaced])
        self.cli("pm", "change", tid, "--clear-cc")
        self.cli("dev", "change", tid, "--priority", "P1", "--note", "调整")
        self.assertEqual(self.messages("ux"), [note, replaced])
        self.assertEqual(self.cli("dev", "context", tid)["task"]["cc"], [])
        self.cli("pm", "note", tid, "--note", "一次", "--notify", "qa@example.org")
        self.cli("pm", "note", tid, "--note", "正常")
        self.assertEqual(len(self.messages("qa")), 2)

    def test_strict_project_accepts_listed_viewer_without_granting_rights(self):
        self.register("qa", "测试")
        self.cli("pm", "role", self.pid, "qa@example.org", "viewer")
        self.cli("pm", "assignment-mode", self.pid, "strict")
        create = ("pm", "create", self.pid, "只读", "--cc")
        self.cli(*create, "王川", fail="严格模式")
        self.cli(*create, "bad @ email", fail="通知邮箱")
        tid = self.cli(*create, "测试")["id"]
        self.assertEqual(self.messages("qa"), [tid])
        self.cli("qa", "change", tid, "--clear-cc", fail="只读")
        self.cli("pm", "assignment-mode", self.pid, "open")
        self.cli("dev", "change", tid, "--owner", "王川", "--clear-cc", fail="仅创建者")
        self.cli("dev", "claim", tid)
        self.assertEqual(len(self.messages("qa")), 2)
