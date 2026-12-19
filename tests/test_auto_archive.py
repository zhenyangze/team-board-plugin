"""Exercise retention against disposable Git remotes and independent profiles."""

import json
import os
from pathlib import Path
import subprocess
import sys
import time
import unittest

import test_directory
from test_board import SCRIPT


# Start a fresh interpreter with an isolated profile BEFORE importing board.
WORKER = """
import json, os, sys, time
from pathlib import Path
from datetime import timedelta
sys.path.insert(0,sys.argv[1])
import auto_archive, board, settings, storage
assert settings.HOME == Path(os.environ["GIT_TEAM_BOARD_HOME"]).resolve()
board.connect()
pid, op, marker = sys.argv[2:]
if op == "seed":
    board.pull(board.ref(board.LOCAL))
    head = board.ref(board.LOCAL)
    project = board.library.project_for(board.overview(head,board.identity(),False),pid)
    changes = {}
    old = (auto_archive.utc_now()-timedelta(days=8)).isoformat()
    for i in range(52):
        e = dict(id=f"{i:016x}",version=1,kind="create",project=pid,author="pm",by=board.identity(),
            seq=i+1,at=old,stage=project["stages"][-1],owner=board.identity(),title=f"曾经完成 {i}",note="历史记录")
        card = board.make_card([e], project)
        # Legacy cards have only latest.at.
        card.pop("completed_at")
        changes[storage.event_path(e)] = storage.object_id(board.git,e)
        board.write_card(changes,card,None)
    board.publish_archive(head,changes,"seed legacy cards")
else:
    if op != "today":
        moment = auto_archive.utc_now()+timedelta(days=8)
        auto_archive.utc_now=lambda: moment
    if marker:
        original=board.push_commit
        def pause(commit):
            Path(marker).touch()
            for _ in range(600):
                if Path(marker+".go").exists():
                    return original(commit)
                time.sleep(.05)
            raise TimeoutError()
        board.push_commit=pause
    if op == "tick":
        board.scheduled_archive()
    else:
        print(json.dumps(board.action("auto-archive",dict(project=pid,run=True))))
"""


class AutoArchiveTest(unittest.TestCase):
    setUp = test_directory.DirectoryTest.setUp
    cli = test_directory.DirectoryTest.cli
    register = test_directory.DirectoryTest.register

    def worker(self, user, op, marker=""):
        return subprocess.Popen(
            [
                sys.executable,
                "-B",
                "-c",
                WORKER,
                str(SCRIPT.parent),
                self.pid,
                op,
                str(marker),
            ],
            env={**os.environ, "GIT_TEAM_BOARD_HOME": str(self.root / user)},
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )

    def finish(self, proc):
        out, err = proc.communicate(timeout=65)
        self.assertEqual(proc.returncode, 0, err)
        return json.loads(out) if out else {}

    def paused(self, who):
        marker = self.root / who / "ready"
        process = self.worker(who, "future", marker)
        self.addCleanup(lambda: process.poll() is None and process.kill())
        for _ in range(500):
            if marker.exists():
                return process, Path(str(marker) + ".go")
            if process.poll() is not None:
                self.fail(process.communicate())
            time.sleep(0.05)
        self.fail("archive worker did not reach the push")

    def completed(self):
        c = self.cli
        t = c("pm", "create", self.pid, "翻译", "--owner", "王川", "--goal", "fix")[
            "id"
        ]
        c("dev", "context", t)
        submission = c(
            "dev",
            "submit",
            t,
            "--outcome",
            "fixed",
            "--changes",
            "dialog.ts",
            "--summary",
            "已修复",
            "--verification",
            "双向切换通过",
        )
        c("pm", "approve", t, "--expected", submission["id"], "--confirm")
        return t

    def test_competing_admins_publish_only_once(self):
        c = self.cli
        t = self.completed()
        c("pm", "role", self.pid, "dev@example.org", "admin")
        c("pm", "auto-archive", self.pid, "--days", "7")
        self.assertEqual(c("dev", "auto-archive", self.pid)["eligible"], 0)
        mail = c("dev", "inbox")
        one, a = self.paused("pm")
        two, b = self.paused("dev")
        a.touch()
        b.touch()
        self.assertEqual(
            sorted([self.finish(p)["archived"] for p in (one, two)]), [0, 1]
        )
        ctx = c("pm", "context", t)
        self.assertTrue(ctx["task"]["archived"])
        self.assertEqual(
            sum(bool(e.get("automatic_archive")) for e in ctx["history"]), 1
        )
        self.assertEqual(
            [e["id"] for e in c("dev", "inbox")],
            [e["id"] for e in mail],
        )
        self.assertFalse(c("dev", "show")["tasks"])

    def test_reopen_during_push(self):
        c = self.cli
        t = self.completed()
        c("pm", "auto-archive", self.pid, "--days", "7")
        c("dev", "context", t)
        one, resume = self.paused("pm")
        c("dev", "change", t, "--stage", "进行中", "--note", "重开")
        resume.touch()
        self.assertEqual(self.finish(one)["archived"], 0)
        card = c("dev", "context", t)["task"]
        self.assertFalse(card["conflict"] or card["archived"] or card["completed"])

    def test_permissions_offline_and_restore(self):
        c = self.cli
        p = self.pid
        self.assertEqual(c("dev", "auto-archive", p)["days"], 0)
        c("dev", "auto-archive", p, "--days", "7", fail="管理员")
        c("dev", "auto-archive", p, "--run", fail="管理员")
        c("pm", "role", p, "dev@example.org", "admin")
        c("dev", "auto-archive", p, "--days", "7")
        self.finish(self.worker("pm", "seed"))
        preview = c("pm", "auto-archive", p, "--preview")
        self.assertEqual((preview["eligible"], len(preview["items"])), (52, 50))
        before = c("pm", "show")["revision"]
        offline = self.remote.rename(self.root / "offline")
        try:
            c("pm", "auto-archive", p, "--run", fail="联网")
            c("pm", "auto-archive", p, "--days", "0", fail="联网")
        finally:
            offline.rename(self.remote)
        self.assertEqual(c("pm", "show", "--cached")["revision"], before)
        result = c("pm", "auto-archive", p, "--run")
        self.assertEqual((result["archived"], result["more"]), (50, True))
        self.assertEqual(len(c("dev", "show")["tasks"]), 2)
        self.assertEqual(len(c("dev", "show", "--archived")["tasks"]), 50)
        t = preview["items"][0]["id"]
        c("dev", "restore", t, "--note", "恢复")
        self.assertEqual(c("pm", "auto-archive", p)["eligible"], 2)
        self.finish(self.worker("pm", "tick"))
        self.assertTrue(
            (next((self.root / "pm").glob("*.git")) / "archive-check.json").exists()
        )
        self.assertFalse(c("pm", "show")["tasks"])
        after = c("pm", "show")["revision"]
        self.finish(self.worker("pm", "tick"))
        self.assertEqual(c("pm", "show")["revision"], after)
        c("pm", "auto-archive", p, "--days", "0")
        self.assertEqual(c("dev", "auto-archive", p)["days"], 0)

    def test_offline_reopen_wins_after_automatic_archive(self):
        c = self.cli
        t = self.completed()
        c("pm", "auto-archive", self.pid, "--days", "7")
        c("dev", "context", t)
        self.assertEqual(self.finish(self.worker("pm", "future"))["archived"], 1)
        offline = self.remote.rename(self.root / "offline")
        try:
            reopened = c("dev", "change", t, "--stage", "进行中", "--note", "发现遗漏")
            self.assertFalse(reopened["synced"])
            c("dev", "auto-archive", self.pid, "--run", fail="先同步")
        finally:
            offline.rename(self.remote)
        c("dev", "sync")
        card = c("pm", "context", t)["task"]
        self.assertEqual(card["stage"], "进行中")
        self.assertFalse(card["conflict"] or card["archived"])
        self.assertEqual(c("pm", "show", "--archived")["tasks"], [])

    def test_pending_and_unfinished_stay_active(self):
        c = self.cli
        t = c("pm", "create", self.pid, "待验收", "--goal", "report")["id"]
        c(
            "pm",
            "submit",
            t,
            "--summary",
            "报告",
            "--verification",
            "已检查",
            "--outcome",
            "report",
        )
        c("pm", "create", self.pid, "尚未开始")
        c("pm", "auto-archive", self.pid, "--days", "3")
        self.assertEqual(self.finish(self.worker("pm", "future"))["archived"], 0)
        self.assertEqual(len(c("pm", "show")["tasks"]), 2)
        self.assertTrue(c("pm", "context", t)["task"]["review_id"])

    def test_running_service_without_browser(self):
        c = self.cli
        self.finish(self.worker("pm", "seed"))
        c("pm", "auto-archive", self.pid, "--days", "7")
        proc = subprocess.Popen(
            [sys.executable, "-B", str(SCRIPT), "serve"],
            env={**os.environ, "GIT_TEAM_BOARD_HOME": str(self.root / "pm")},
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            for _ in range(60):
                self.assertIsNone(proc.poll())
                time.sleep(2)
                local = subprocess.check_output(
                    [
                        "git",
                        "--git-dir",
                        self.remote,
                        "ls-tree",
                        "-r",
                        "--name-only",
                        "codex/team-board",
                        "archive/",
                    ],
                    text=True,
                )
                if local:
                    self.assertIn(len(local.splitlines()), (50, 52))
                    break
            else:
                self.fail("service did not archive the scheduled batch")
        finally:
            proc.terminate()
            proc.communicate(timeout=10)

    def test_admin_revoked_during_push(self):
        c = self.cli
        t = self.completed()
        c("pm", "role", self.pid, "dev@example.org", "admin")
        c("pm", "auto-archive", self.pid, "--days", "3")
        one, resume = self.paused("dev")
        c("pm", "role", self.pid, "dev@example.org", "member")
        resume.touch()
        output, err = one.communicate(timeout=25)
        self.assertNotEqual(one.returncode, 0, output)
        self.assertIn("管理员", err)
        self.assertFalse(c("pm", "context", t)["task"]["archived"])

    def test_policy_disabled_during_push(self):
        c = self.cli
        t = self.completed()
        c("pm", "role", self.pid, "dev@example.org", "admin")
        c("pm", "auto-archive", self.pid, "--days", "3")
        one, resume = self.paused("dev")
        c("pm", "auto-archive", self.pid, "--days", "0")
        resume.touch()
        self.assertEqual(self.finish(one)["archived"], 0)
        self.assertFalse(c("pm", "context", t)["task"]["archived"])
