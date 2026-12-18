"""Check assignment and registration through separate real Git identities."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from test_board import SCRIPT


class DirectoryTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.remote = self.root / "board.git"
        subprocess.run(["git", "init", "-q", "--bare", self.remote], check=True)
        self.register("pm", "项目经理")
        self.pid = self.cli("pm", "project", "首页")["id"]
        self.register("dev", "王川")

    def register(self, user, name, email=None):
        return self.cli(
            user,
            "configure",
            "--url",
            self.remote,
            "--email",
            email or user + "@example.org",
            "--name",
            name,
        )

    def cli(self, user, *args, fail=None):
        p = subprocess.run(
            [sys.executable, "-B", str(SCRIPT), "--lang", "zh-CN", *args],
            env={**os.environ, "GIT_TEAM_BOARD_HOME": str(self.root / user)},
            text=True,
            capture_output=True,
        )
        if fail:
            self.assertNotEqual(p.returncode, 0, p.stdout)
            self.assertIn(fail, p.stderr)
        else:
            self.assertEqual(p.returncode, 0, p.stderr)
            return json.loads(p.stdout)

    def test_profiles_are_per_email_and_names_are_exact(self):
        p = self.pid
        profile = self.cli("pm", "members", p, "--search", "川")["members"]
        self.assertEqual([r["email"] for r in profile], ["dev@example.org"])
        before = self.cli("pm", "show")["revision"]
        self.register("laptop", "另一台电脑", "DEV@example.org")
        self.assertEqual(before, self.cli("pm", "show")["revision"])
        self.cli("pm", "create", p, "错别字", "--owner", "川", fail="未找到该姓名")
        task = self.cli("pm", "create", p, "研发", "--owner", "王川")["id"]
        self.assertEqual(self.cli("dev", "inbox")[0]["id"], task)
        self.register("dev2", "王川")
        self.cli(
            "pm", "change", task, "--owner", "王川", "--note", "改派", fail="姓名重复"
        )
        self.cli(
            "pm", "role", p, "dev2@example.org", "member", "--name", "王川（测试）"
        )
        self.cli("pm", "handoff", task, "--to", "王川（测试）", "--summary", "请复测")
        self.assertEqual(
            self.cli("dev2", "context", task)["task"]["owner"], "dev2@example.org"
        )
        self.cli("pm", "role", p, "dev2@example.org", "inherit")
        self.cli("pm", "create", p, "重名", "--owner", "王川", fail="姓名重复")
        self.cli("pm", "create", p, "普通模式新邮箱", "--owner", "external@example.org")
        paths = subprocess.check_output(
            [
                "git",
                "--git-dir",
                self.remote,
                "ls-tree",
                "-r",
                "--name-only",
                "codex/team-board",
                "directory/people/",
            ],
            text=True,
        )
        self.assertEqual(len(paths.splitlines()), 3)

    def test_rename_is_idempotent_preserves_roles_and_protects_stale_devices(self):
        self.cli("pm", "role", self.pid, "dev@example.org", "admin", "--name", "研发")
        other = self.cli("pm", "project", "第二项目")["id"]
        self.assertEqual(
            self.register("laptop", "另一台电脑", "DEV@example.org")["profile"],
            "different",
        )
        before = self.cli("dev", "show")
        self.assertEqual(self.register("dev", "小川")["profile"], "updated")
        after = self.cli("dev", "show")
        self.assertEqual(before["connection"], after["connection"])
        self.assertNotEqual(before["revision"], after["revision"])
        self.assertEqual(self.register("dev", "小川")["profile"], "unchanged")
        self.assertEqual(
            self.register("laptop", "旧名", "dev@example.org")["profile"], "different"
        )
        self.assertEqual(self.cli("pm", "show")["revision"], after["revision"])
        row = self.cli("pm", "members", self.pid, "--search", "dev@")["members"][0]
        self.assertEqual((row["name"], row["role"]), ("研发", "admin"))
        rows = self.cli("pm", "members", other, "--search", "小川")["members"]
        self.assertEqual([r["email"] for r in rows], ["dev@example.org"])
        self.assertFalse(rows[0]["listed"])

    def test_offline_rename_retries_without_publishing_pending_work(self):
        tid = self.cli("pm", "create", self.pid, "草稿")["id"]
        self.cli("dev", "pull")
        backup = self.remote.rename(self.root / "offline.git")
        try:
            self.assertEqual(self.register("dev", "新名字")["profile"], "failed")
            self.assertEqual(self.cli("dev", "show", "--cached")["tasks"][0]["id"], tid)
            self.cli("dev", "note", tid, "--note", "尚未同步")
        finally:
            backup.rename(self.remote)
        self.assertEqual(self.register("dev", "再次改名")["profile"], "pending")
        self.assertEqual(len(self.cli("pm", "context", tid)["history"]), 1)
        self.cli("dev", "sync")
        self.assertEqual(self.register("dev", "再次改名")["profile"], "updated")
        self.assertEqual(
            self.cli("pm", "show")["directory"]["dev@example.org"], "再次改名"
        )
        self.assertEqual(len(self.cli("pm", "context", tid)["history"]), 2)

    def test_assignment_policy_applies_to_every_owner_transition(self):
        p = self.pid
        old = self.cli("pm", "create", p, "已有任务", "--owner", "王川")["id"]
        free = self.cli("pm", "create", p, "未分配")["id"]
        self.cli("dev", "assignment-mode", p, "strict", fail="仅项目创建者")
        self.cli("pm", "assignment-mode", p, "strict")
        self.cli(
            "dev", "change", old, "--stage", "进行中", "--note", "已有负责人仍可操作"
        )
        for args in [
            ("pm", "create", p, "登记不授予权限", "--owner", "王川"),
            ("pm", "change", free, "--owner", "dev@example.org", "--note", "改派"),
            ("pm", "handoff", free, "--to", "dev@example.org"),
            ("dev", "claim", free),
            ("dev", "progress", free, "start", "--note", "开工"),
        ]:
            self.cli(*args, fail="严格模式")
        self.cli("pm", "role", p, "dev@example.org", "member")
        self.cli("dev", "claim", free)
        self.cli("pm", "role", p, "dev@example.org", "viewer")
        self.cli("pm", "create", p, "只读", "--owner", "王川", fail="只读成员")
        self.assertFalse(
            self.cli("pm", "members", p, "--search", "王川")["members"][0]["assignable"]
        )
        other = self.cli("pm", "project", "另一项目")["id"]
        self.cli("pm", "create", other, "另一项目可用", "--owner", "王川")
        self.cli("pm", "assignment-mode", p, "open")
        self.cli("pm", "create", p, "临时负责人", "--owner", "new@example.org")

    def test_merge_retains_profiles_and_policy(self):
        p = self.pid
        tid = self.cli("pm", "create", p, "离线")["id"]
        self.cli("dev", "pull")
        backup = self.remote.rename(self.root / "offline.git")
        try:
            self.cli("dev", "note", tid, "--note", "离线记录")
        finally:
            backup.rename(self.remote)
        self.register("third", "新同事")
        self.cli("pm", "assignment-mode", p, "strict")
        self.cli("dev", "sync")
        members = self.cli("pm", "members", p, "--search", "新同事")
        self.assertEqual(members["assignment_mode"], "strict")
        self.assertEqual(members["members"][0]["email"], "third@example.org")
        self.assertFalse(members["members"][0]["assignable"])
        self.assertEqual(len(self.cli("pm", "context", tid)["history"]), 2)
