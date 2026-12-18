"""Exercise field merges, stale edits, and competing claims in disposable Git repos."""

from concurrent.futures import ThreadPoolExecutor
import json
import os
import subprocess
import sys
import threading
import unittest

import test_board


class ParallelEdits(unittest.TestCase):
    setUp = test_board.BoardTest.setUp
    call = test_board.BoardTest.call
    configure = test_board.BoardTest.configure
    git = test_board.BoardTest.git

    def race(self, left, right):
        ready = threading.Barrier(2)

        def run(who, args):
            ready.wait()
            return subprocess.run(
                [sys.executable, "-B", test_board.SCRIPT, "--lang", "zh-CN", *args],
                env={**os.environ, "GIT_TEAM_BOARD_HOME": str(self.root / who)},
                capture_output=True,
                text=True,
                timeout=60,
            )

        with ThreadPoolExecutor(2) as pool:
            jobs = [
                pool.submit(run, who, args) for who, args in zip("ab", [left, right])
            ]
            return [j.result() for j in jobs]

    def test_simultaneous_create_change_and_claim(self):
        create = ("create", self.project, "同名任务")
        results = self.race(create, create)
        for r in results:
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertTrue(json.loads(r.stdout)["synced"])
        ids = [json.loads(r.stdout)["id"] for r in results]
        self.assertNotEqual(*ids)
        for who in "ab":
            self.assertEqual(
                {t["id"] for t in self.call(who, "show")["tasks"]}, {self.task, *ids}
            )
        args = ("change", self.task, "--note", "并行编辑")
        results = self.race((*args, "--priority", "P0"), (*args, "--stage", "开发"))
        for r in results:
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertTrue(json.loads(r.stdout)["synced"])
        for who in "ab":
            t = self.call(who, "context", self.task)["task"]
            self.assertFalse(t["conflict"])
            self.assertEqual((t["stage"], t["priority"]), ("开发", "P0"))
        for tid, op in zip(ids, ("claim", "progress")):
            args = (op, tid) if op == "claim" else (op, tid, "start", "--note", "认领")
            results = self.race(args, args)
            self.assertEqual(sorted(r.returncode for r in results), [0, 1], results)
            winner = "a" if results[0].returncode == 0 else "b"
            for who in "ab":
                self.call(who, "sync")
                ctx = self.call(who, "context", tid)
                self.assertFalse(ctx["task"]["conflict"])
                self.assertEqual(ctx["task"]["owner"], winner + "@team.test")
                self.assertEqual(len(ctx["history"]), 2)

    def test_parallel_claims_on_unrelated_tasks(self):
        a, b = [
            self.call("a", "create", self.project, title)["id"] for title in ("A", "B")
        ]
        self.call("b", "pull")
        for result in self.race(("claim", a), ("claim", b)):
            self.assertEqual(result.returncode, 0, result.stderr)
        for who, tid in zip("ab", (a, b)):
            ctx = self.call("a", "context", tid)
            self.assertEqual(ctx["task"]["owner"], who + "@team.test")
            self.assertEqual(len(ctx["history"]), 2)

    def test_rejected_claim_does_not_replay(self):
        tid = self.call("a", "create", self.project, "先到先得")["id"]
        hook = self.remote / "hooks" / "pre-receive"
        hook.write_text("#!/bin/sh\nexit 1\n")
        hook.chmod(0o755)
        self.call("b", "claim", tid, fail=True)
        self.assertFalse(self.call("b", "context", tid, "--cached")["task"]["owner"])
        hook.unlink()
        self.call("a", "claim", tid)
        self.call("b", "sync")
        ctx = self.call("b", "context", tid)
        self.assertEqual(ctx["task"]["owner"], "a@team.test")
        self.assertFalse(ctx["task"]["conflict"])
        self.assertEqual(len(ctx["history"]), 2)

    def test_text_and_plan_survive_future_replay(self):
        tid = self.task
        offline = self.remote.rename(self.root / "offline.git")
        self.call("a", "change", tid, "--title", "新标题", "--priority", "P1")
        self.call("b", "change", tid, "--description", "新说明", "--stage", "开发")
        offline.rename(self.remote)
        for who in "ab":
            self.call(who, "sync")
        for who in "ab":
            ctx = self.call(who, "context", tid)
            t = ctx["task"]
            self.assertFalse(t["conflict"])
            self.assertEqual(len(t["heads"]), 2)
            self.assertEqual(
                (t["title"], ctx["description"], t["priority"], t["stage"]),
                ("新标题", "新说明", "P1", "开发"),
            )
        self.call("a", "note", tid, "--note", "新记录")
        self.call("a", "change", tid, "--due", "2027-02-01", "--note", "延期")
        self.call("b", "archive", tid, "--note", "归档")
        self.call("a", "restore", tid, "--note", "恢复")
        ctx = self.call("b", "context", tid)
        self.assertEqual(
            (ctx["task"]["title"], ctx["description"]), ("新标题", "新说明")
        )
        self.assertEqual(len(ctx["history"]), 7)
        self.assertNotIn("新说明", json.dumps(ctx["task"], ensure_ascii=False))

    def test_only_divergent_fields_need_resolution(self):
        tid = self.task
        offline = self.remote.rename(self.root / "offline.git")
        self.call(
            "a",
            "change",
            tid,
            "--priority",
            "P1",
            "--due",
            "2027-03-04",
            "--description",
            "内容一",
        )
        self.call(
            "b",
            "change",
            tid,
            "--stage",
            "开发",
            "--due",
            "2027-03-05",
            "--description",
            "内容二",
        )
        offline.rename(self.remote)
        for who in "ab":
            self.call(who, "sync")
        ctx = self.call("a", "context", tid)
        self.assertEqual(set(ctx["task"]["conflict_fields"]), {"description", "due"})
        self.assertEqual(
            {(h["priority"], h["stage"]) for h in ctx["task"]["heads"]},
            {("P1", "开发")},
        )
        self.call(
            "a",
            "change",
            tid,
            "--owner",
            "b@team.test",
            "--stage",
            "开发",
            "--due",
            "2027-03-04",
            "--description",
            "内容二",
            "--note",
            "合并",
        )
        final = self.call("b", "context", tid)
        self.assertEqual(final["task"]["priority"], "P1")
        self.assertFalse(final["task"]["conflict"])
        self.assertEqual(len(final["history"][-1]["parents"]), 2)

    def test_three_branches_and_strict_expected(self):
        tid = self.task
        self.call("b2", "pull")
        self.call("a", "change", tid, "--priority", "P0", "--note", "提级")
        self.call("b", "change", tid, "--stage", "开发", "--note", "开工")
        self.call("b2", "change", tid, "--due", "2027-05-01", "--note", "排期")
        t = self.call("a", "context", tid)["task"]
        self.assertEqual(
            (t["priority"], t["stage"], t["due"]), ("P0", "开发", "2027-05-01")
        )
        self.assertFalse(t["conflict"])
        self.call("a", "change", tid, "--title", "旧版本", "--expected", tid, fail=True)
        self.call("a", "change", tid, "--title", "新标题")
        # An implicit CLI text edit may safely rebase across a different field.
        self.call("b", "change", tid, "--description", "说明")
        ctx = self.call("b2", "context", tid)
        self.assertEqual(ctx["task"]["title"], "新标题")
        self.assertEqual(ctx["description"], "说明")
        self.assertFalse(ctx["task"]["conflict"])
