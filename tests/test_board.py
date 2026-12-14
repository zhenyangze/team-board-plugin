"""Exercise the installed command boundary against real, disposable Git repositories."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = (
    Path(__file__).resolve().parents[1]
    / "plugins/git-team-board/skills/team-board/scripts/board.py"
)


class BoardTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.remote = self.root / "team.git"
        self.git("init", "--bare", self.remote)
        self.git("init", "code")
        (self.root / "code" / "pending.txt").write_text("private")
        self.git("-C", "code", "add", "pending.txt")
        for who in ["a", "b", "b2"]:
            self.configure(who, who[0] + "@team.test")
        self.project = self.call(
            "a", "project", "版本发布", "--stages", "计划", "开发", "上线"
        )["id"]
        self.task = self.call(
            "a",
            "create",
            self.project,
            "接入搜索",
            "--owner",
            "b@team.test",
            "--note",
            "验收搜索",
        )["id"]
        self.call("b", "pull")

    def test_immediate_push_and_automatic_reads(self):
        self.assertEqual(
            self.git(
                "--git-dir", self.remote, "rev-parse", "refs/heads/codex/team-board"
            ),
            self.call("a", "show", "--cached")["revision"],
        )
        msg = self.call("a", "message", "--notify", "b@team.test", "--note", "消息")
        self.assertTrue(msg["synced"])
        self.assertEqual(self.call("b", "inbox")[0]["id"], msg["id"])
        self.assertTrue(self.call("b", "read", msg["id"])["synced"])
        self.assertTrue(self.call("b2", "inbox")[0]["read"])
        self.assertFalse(self.call("a", "show")["pending"])

    def test_offline_recovery_never_replays_edit(self):
        offline = self.remote.rename(self.root / "offline.git")
        note = self.call("b", "note", self.task, "--note", "离线记录")
        self.assertFalse(note["synced"])
        self.call("b", "sync", fail=True)
        self.assertTrue(self.call("b", "show", "--cached")["pending"])
        offline.rename(self.remote)
        self.call("a", "note", self.task, "--note", "另一条")
        self.assertTrue(self.call("b", "sync")["synced"])
        self.call("b", "sync")
        history = self.call("a", "show", "--task", self.task)["tasks"][0]["history"]
        self.assertEqual(len(history), 3)
        self.assertEqual([e["id"] for e in history].count(note["id"]), 1)

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.root, text=True).strip()

    def call(self, who, *args, fail=False):
        p = subprocess.run(
            [sys.executable, "-B", str(SCRIPT), *args],
            cwd=self.root / "code",
            env={
                **os.environ,
                "GIT_TEAM_BOARD_HOME": str(self.root / who),
                "GIT_DIR": str(self.root / "code/.git"),
                "GIT_AUTHOR_EMAIL": "wrong@test.invalid",
            },
            text=True,
            capture_output=True,
        )
        if fail:
            self.assertNotEqual(p.returncode, 0)
            return p.stderr
        self.assertEqual(p.returncode, 0, p.stderr)
        return json.loads(p.stdout)

    def configure(self, who, email, url=None, **args):
        return self.call(
            who,
            "configure",
            "--url",
            url or str(self.remote),
            "--name",
            who,
            "--email",
            email,
            **args,
        )

    def test_personal_inbox_and_read_sync(self):
        self.assertEqual(self.call("b", "show", "--mine")["tasks"][0]["id"], self.task)
        self.assertEqual(self.call("a", "show", "--mine")["tasks"], [])
        self.call("a", "message", "--note", "交接提醒", "--notify", "b@team.test")
        self.call("a", "push")
        self.call("b", "pull")
        self.assertEqual(len(self.call("b", "inbox", "--unread")), 2)
        self.call("b", "read", "all")
        self.call(
            "b",
            "change",
            self.task,
            "--stage",
            "上线",
            "--owner",
            "a@team.test",
            "--note",
            "已验证",
        )
        self.call("b", "note", self.task, "--note", "补充文档路径")
        self.call("b", "push")
        self.call("b2", "pull")
        self.assertEqual(self.call("b2", "inbox", "--unread"), [])
        self.call("a", "pull")
        self.assertEqual(len(self.call("a", "inbox", "--unread")), 2)
        self.assertEqual(self.call("a", "show", "--mine")["tasks"][0]["stage"], "上线")

    def test_concurrent_notes_and_conflicting_state(self):
        for who in ("a", "b"):
            self.call(who, "note", self.task, "--note", who)
        self.call("a", "push")
        self.call("b", "push")
        self.call("b", "pull")
        t = self.call("b", "show", "--task", self.task)["tasks"][0]
        self.assertFalse(t["conflict"])
        self.assertEqual({x["note"] for x in t["history"][1:]}, {"a", "b"})
        self.call("b", "push")
        self.call("a", "pull")
        for who, stage in [("a", "开发"), ("b", "上线")]:
            self.call(who, "change", self.task, "--stage", stage, "--note", stage)
        self.call("a", "push")
        self.call("b", "pull")
        self.assertTrue(self.call("b", "show")["tasks"][0]["conflict"])
        self.call("b", "push")
        self.call("a", "pull")
        self.assertTrue(self.call("a", "show")["tasks"][0]["conflict"])
        self.call(
            "b",
            "change",
            self.task,
            "--stage",
            "上线",
            "--note",
            "未选负责人",
            fail=True,
        )
        self.call(
            "b",
            "change",
            self.task,
            "--owner",
            "a@team.test",
            "--stage",
            "上线",
            "--note",
            "确认",
        )
        self.call("b", "push")
        self.call("a", "pull")
        t = self.call("a", "show", "--task", self.task)["tasks"][0]
        self.assertFalse(t["conflict"])
        self.assertEqual(len(t["history"]), 6)

    def test_archive_then_restore_with_concurrent_handoff(self):
        msg = self.call("b", "inbox")[0]["id"]
        self.call("b", "file", msg)
        self.assertFalse(self.call("b", "inbox"))
        self.call("b", "archive", self.task, "--note", "本期结束")
        self.call("a", "note", self.task, "--note", "补充复盘")
        self.call("a", "push")
        self.call("b", "pull")
        self.assertFalse(self.call("b", "show")["tasks"])
        self.assertEqual(self.call("b", "show", "--archived")["tasks"][0]["count"], 3)
        self.call("b", "push")
        self.call("b2", "pull")
        self.assertEqual(self.call("b2", "inbox", "--archived")[0]["id"], msg)
        self.call("b2", "unfile", msg)
        self.call("b2", "restore", self.task, "--note", "下期继续")
        self.call("b2", "push")
        self.call("a", "pull")
        self.assertEqual(
            len(self.call("a", "show", "--task", self.task)["tasks"][0]["history"]), 4
        )
        self.assertFalse(self.call("a", "show", "--archived")["tasks"])

    def test_observer_can_append_but_not_take_over(self):
        self.configure("c", "c@team.test")
        self.call("c", "pull")
        self.call(
            "c",
            "change",
            self.task,
            "--owner",
            "c@team.test",
            "--note",
            "接管",
            fail=True,
        )
        self.call("c", "note", self.task, "--note", "测试反馈")
        free = self.call("a", "create", self.project, "待认领")["id"]
        self.call("a", "push")
        self.call("c", "pull")
        self.call("c", "change", free, "--owner", "c@team.test", "--note", "认领")
        self.assertEqual(self.call("c", "show", "--mine")["tasks"][0]["id"], free)

    def test_isolation_and_validation(self):
        self.assertEqual(
            self.git("-C", "code", "status", "--porcelain"), "A  pending.txt"
        )
        self.assertEqual(
            self.git(
                "--git-dir",
                self.remote,
                "log",
                "-1",
                "--format=%ae",
                "codex/team-board",
            ),
            "a@team.test",
        )
        self.assertNotIn(
            "pending.txt",
            self.git("--git-dir", self.remote, "ls-tree", "codex/team-board"),
        )
        self.configure(
            "a", "a@team.test", "http://user:fake@example.org/team", fail=True
        )
        self.call(
            "a",
            "change",
            self.task,
            "--stage",
            "已完成",
            "--note",
            "错误阶段",
            fail=True,
        )
        self.call("a", "change", self.task, "--stage", "上线", "--note", " ", fail=True)
        self.call("a", "read", self.task, fail=True)
        self.remote.rename(self.root / "offline.git")
        self.call("a", "note", self.task, "--note", "未推送")
        other = self.root / "other.git"
        self.git("init", "--bare", other)
        self.configure("a", "a@team.test", str(other))
        self.assertFalse(self.call("a", "show")["tasks"])
        self.configure("a", "a@team.test")
        self.assertTrue(self.call("a", "show")["pending"])


if __name__ == "__main__":
    unittest.main()
