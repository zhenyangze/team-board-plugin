"""Exercise the installed command boundary against real, disposable Git repositories."""

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile
from datetime import date, timedelta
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
            "a", "project", "版本发布", "--stages", "计划", "开发", "联调", "上线"
        )["id"]
        self.task = self.call(
            "a",
            "create",
            self.project,
            "接入搜索",
            "--goal",
            "fix",
            "--owner",
            "b@team.test",
            "--note",
            "验收搜索",
        )["id"]
        self.call("b", "pull")

    def test_multiline_cli_round_trip(self):
        def cli(*args, data=b"", fail=False):
            result = subprocess.run(
                [sys.executable, "-B", SCRIPT, "--lang", "en", *args],
                input=data,
                capture_output=True,
                cwd=self.root,
                env={**os.environ, "GIT_TEAM_BOARD_HOME": str(self.root / "a")},
            )
            self.assertEqual(result.returncode != 0, fail, result.stderr)
            return result.stderr if fail else result.stdout

        raw = "    if x < 3:\r\n\tprint('`$ & <tag> 🐝')  \r\n".encode()
        source = self.root / "my code.py"
        source.write_bytes(raw)
        create = ("create", self.project, "code")
        tid = json.loads(cli(*create, "--note-file", source))["id"]
        self.assertEqual(cli("context", tid, "--description"), raw)
        self.assertEqual(self.call("b", "context", tid)["description"].encode(), raw)
        revision = json.loads(
            cli("change", tid, "--description-stdin", data=b"  second\n")
        )["id"]
        self.assertEqual(cli("context", tid, "--description"), b"  second\n")
        self.assertEqual(cli("context", tid, "--original-description"), raw)
        self.assertIn(b"second", cli("context", tid, "--prompt"))
        cli("change", tid, "--description-stdin", "--note-stdin", data=raw, fail=True)
        cli("comment", tid, "--note-stdin", data=raw)
        self.assertEqual(self.call("b", "comments", tid)[0]["text"].encode(), raw)
        huge = ("🐝" * 30000 + "tail").encode()
        head = self.git("--git-dir", self.remote, "rev-parse", "codex/team-board")
        err = cli(*create, "--note-file", "-", data=huge, fail=True)
        self.assertIn(b"30004", err)
        self.assertIn(b"--note-as-attachment", err)
        for value in (b"", b"\xff", b"bad\0input", b"api_key=ignored"):
            cli(*create, "--note-stdin", data=value, fail=True)
        cli(*create, "--note", "abc", "--note-stdin", data=raw, fail=True)
        cli(*create, "--note-as-attachment", fail=True)
        self.assertEqual(
            self.git("--git-dir", self.remote, "rev-parse", "codex/team-board"), head
        )
        result = json.loads(
            cli(
                *create,
                "--note-stdin",
                "--note-as-attachment",
                "--file",
                source,
                "--file-root",
                self.root,
                data=huge,
            )
        )
        self.assertTrue(result["synced"])
        self.assertEqual(len(result["attachments"]), 2)
        target = self.root / "note.txt"
        self.call("b", "download", result["attachments"][-1], "--output", target)
        self.assertEqual(target.read_bytes(), huge)
        updated = json.loads(
            cli(
                "change",
                tid,
                "--expected",
                revision,
                "--note-file",
                "-",
                "--note-as-attachment",
                data=raw,
            )
        )
        self.assertTrue(updated["synced"])
        self.assertEqual(len(updated["attachments"]), 1)

    def test_edit_task_text_and_history(self):
        tid = self.task
        self.configure("c", "c@team.test")
        self.call("c", "change", tid, "--title", "denied", fail=True)
        text = "    <label> & description\r\n" + "🧩" * 24000 + "\n"
        file = self.root / "input.md"
        file.write_bytes(text.encode())
        self.call("a", "change", tid, "--description", "x" * 30001, fail=True)
        self.call("a", "change", tid, "--title", " ", fail=True)
        update = self.call(
            "a",
            "change",
            tid,
            "--title",
            "搜索 v2",
            "--description-file",
            file,
            "--priority",
            "P1",
        )
        self.assertTrue(update["synced"])
        self.assertIn(
            "任务状态已更新",
            self.call(
                "b", "--lang", "zh-CN", "change", tid, "--title", "stale", fail=True
            ),
        )
        mail = self.call("b", "inbox")[0]
        self.assertEqual(mail["id"], update["id"])
        self.assertNotIn("description", mail)
        self.assertEqual(mail["task_title"], "搜索 v2")
        self.call("b", "change", tid, "--title", "搜索 v3")
        self.call("b", "change", tid, "--due", "2027-12-11", "--note", "跟进")
        ctx = self.call("a", "context", tid)
        self.assertEqual(ctx["task"]["title"], "搜索 v3")
        self.assertEqual(ctx["task"]["priority"], "P1")
        self.assertEqual(ctx["description"], text)
        self.assertNotIn("🧩", json.dumps(ctx["task"], ensure_ascii=False))
        self.assertEqual(ctx["history"][0]["title"], "接入搜索")
        self.assertEqual(ctx["history"][0]["note"], "验收搜索")
        self.assertEqual(ctx["history"][1]["description"], text)
        self.assertNotIn("description", ctx["history"][2])
        self.call("a", "change", tid, "--clear-description")
        self.assertEqual(self.call("b", "context", tid)["description"], "")
        self.call("a", "role", self.project, "b@team.test", "viewer")
        self.call("b", "change", tid, "--title", "denied", fail=True)
        self.call("a", "role", self.project, "c@team.test", "admin")
        self.call("c", "context", tid)
        self.call("c", "change", tid, "--description", "管理员补充")
        self.call("a", "context", tid)
        self.call("a", "archive", tid, "--note", "归档")
        self.call("a", "restore", tid, "--note", "恢复")
        self.assertEqual(self.call("c", "context", tid)["description"], "管理员补充")

    def test_offline_text_conflict_requires_explicit_merge(self):
        tid = self.task
        offline = self.remote.rename(self.root / "offline.git")
        for who in ("a", "b"):
            pending = self.call(who, "change", tid, "--description", who)
            self.assertFalse(pending["synced"])
        offline.rename(self.remote)
        self.call("a", "sync")
        self.call("b", "sync")
        ctx = self.call("a", "context", tid)
        self.assertTrue(ctx["task"]["conflict"])
        self.assertEqual({e["description"] for e in ctx["history"][1:]}, {"a", "b"})
        args = (
            "change",
            tid,
            "--owner",
            "b@team.test",
            "--stage",
            "计划",
            "--note",
            "合并",
        )
        self.call("a", *args, fail=True)
        self.call("a", *args, "--description", "a+b")
        ctx = self.call("b", "context", tid)
        self.assertEqual(ctx["description"], "a+b")
        self.assertFalse(ctx["task"]["conflict"])
        self.assertEqual(len(ctx["history"][-1]["parents"]), 2)

    def test_incremental_file_versions_and_removal(self):
        folder = self.root / "demo"
        (folder / "css").mkdir(parents=True)
        index = folder / "index.html"
        index.write_text('<link rel="stylesheet" href="css/theme.css">')
        css = folder / "css/theme.css"
        css.write_text("body{color:red}")
        original = self.call(
            "a",
            "create",
            self.project,
            "Demo",
            "--owner",
            "b@team.test",
            "--file-root",
            folder,
            "--file",
            index,
            "--file",
            css,
        )
        tid = original["id"]
        html, old = original["attachments"]
        self.call("a", "baseline", tid, tid, "--expected", tid)
        base = self.call("b", "context", tid)
        self.call("b", "adopt", tid, tid, "--expected", base["task"]["heads"][0]["id"])
        self.call("a", "pull")
        renamed = folder / "edited.css"
        renamed.write_text("body{color:blue}")
        for bad in (css, index):
            self.call(
                "a", "update-file", tid, old, "--batch", tid, "--file", bad, fail=True
            )
        new = self.call(
            "a",
            "update-file",
            tid,
            old,
            "--batch",
            tid,
            "--file",
            renamed,
            "--note",
            "Apply " + str(renamed),
        )
        self.assertTrue(new["synced"])
        self.assertEqual(new["attachments"], [html, new["replacement"]])
        self.assertEqual(new["path"], "css/theme.css")
        self.call(
            "b", "update-file", tid, old, "--batch", tid, "--file", renamed, fail=True
        )
        ctx = self.call("b", "context", tid, "--verify-files")
        self.assertEqual(ctx["task"]["adopted"], tid)
        self.assertEqual(ctx["task"]["baseline"], tid)
        self.assertNotIn(str(folder), json.dumps(ctx))
        self.assertEqual(
            [f["change"] for f in ctx["batches"][-1]["files"]], ["same", "changed"]
        )
        self.assertEqual(set(ctx["verified_files"]), {old, html, new["replacement"]})
        self.assertEqual(set(ctx["task"]["resources"]), set(new["attachments"]))
        self.call("b", "unlink-file", tid, html, "--batch", tid, fail=True)
        self.call("b", "unlink-file", tid, old, "--batch", new["id"], fail=True)
        self.call("b", "bundle", tid, "--output", self.root / "all.zip")
        with zipfile.ZipFile(self.root / "all.zip") as archive:
            self.assertEqual(len(archive.namelist()), 4)
            for version, style in [(1, css), (2, renamed)]:
                self.assertEqual(
                    archive.read(f"V{version}/index.html"), index.read_bytes()
                )
                self.assertEqual(
                    archive.read(f"V{version}/css/theme.css"), style.read_bytes()
                )
        unlinked = self.call(
            "b", "unlink-file", tid, new["replacement"], "--batch", new["id"]
        )
        self.assertEqual(unlinked["attachments"], [html])
        final = self.call("b", "unlink-file", tid, html, "--batch", unlinked["id"])
        ctx = self.call("a", "context", tid, "--verify-files")
        self.assertEqual(ctx["task"]["resources"], [])
        self.assertEqual(ctx["batches"][-1]["files"], [])
        self.assertEqual(ctx["task"]["latest_batch"], final["id"])
        self.assertEqual(ctx["task"]["adopted"], tid)
        self.call(
            "a", "baseline", tid, final["id"], "--expected", final["id"], fail=True
        )
        self.assertEqual(len(ctx["verified_files"]), 3)
        self.assertEqual(len(self.call("a", "library", self.project)), 3)

    def test_one_of_twenty_adds_only_one_blob(self):
        source = self.root / "prototype"
        source.mkdir()
        files = [
            source / name
            for name in [
                "index.html",
                "theme.css",
                *(f"step-{n}.js" for n in range(18)),
            ]
        ]
        for path in files:
            path.write_text("/* " + path.name + " */")
        initial = self.call(
            "a",
            "create",
            self.project,
            "20 files",
            *[arg for path in files for arg in ("--file", path)],
        )
        tid = initial["id"]
        files[1].write_text("body{color:navy}")
        revised = self.call(
            "a",
            "update-file",
            tid,
            initial["attachments"][1],
            "--batch",
            tid,
            "--file",
            files[1],
        )
        self.assertTrue(revised["synced"])
        changes = self.git(
            "--git-dir",
            str(self.remote),
            "diff",
            "--name-only",
            initial["revision"],
            revised["revision"],
            "--",
            "library/",
        ).splitlines()
        self.assertEqual(
            changes, [f"library/{self.project}/{revised['replacement']}.blob"]
        )
        self.assertEqual(
            len(set(revised["attachments"]) & set(initial["attachments"])), 19
        )
        target = self.root / "latest.zip"
        self.call("b", "bundle", tid, "--batch", "latest", "--output", target)
        with zipfile.ZipFile(target) as archive:
            self.assertEqual(len(archive.namelist()), 20)
            for path in files:
                self.assertEqual(archive.read(path.name), path.read_bytes())

    def test_update_file_enforces_role_and_head(self):
        src = self.root / "file.md"
        src.write_text("draft")
        created = self.call("a", "create", self.project, "Document", "--file", src)
        tid = created["id"]
        src.write_text("edited")
        args = [
            "update-file",
            tid,
            created["attachments"][0],
            "--batch",
            tid,
            "--file",
            src,
        ]
        self.call("b", *args, fail=True)
        self.call("a", "role", self.project, "b@team.test", "viewer")
        self.call("b", *args, fail=True)
        self.call("a", "change", tid, "--note", "Stage", "--stage", "开发")
        self.call("a", *args, "--expected", tid, fail=True)
        self.assertEqual(len(self.call("a", "context", tid)["batches"]), 1)

    def test_portable_task_inputs_after_move_and_new_machine(self):
        source = self.root / "client data"
        source.mkdir()
        brief = source / "报价 清单.csv"
        draft = self.root / "code" / "spec.md"
        brief.write_bytes(b"item,amount\nA,10")
        draft.write_bytes(b"first version")
        originals = {p.name: p.read_bytes() for p in [brief, draft]}
        saved = self.call(
            "a",
            "create",
            self.project,
            "Check " + str(brief),
            "--note",
            f"Use {brief.as_uri()} and {draft}.",
            "--file",
            brief,
            "--file",
            "spec.md",
            "--owner",
            "b@team.test",
        )
        self.assertTrue(saved["synced"])
        self.assertEqual(
            [f["sha256"] for f in saved["files"]],
            [hashlib.sha256(data).hexdigest() for data in originals.values()],
        )
        source.rename(self.root / "moved")
        draft.write_bytes(b"other version")
        self.configure("fresh", "b@team.test")
        tid = saved["id"]
        result = self.call("fresh", "context", tid, "--verify-files")
        self.assertEqual(result["description"], "Use 报价 清单.csv and spec.md.")
        self.assertEqual(result["task"]["title"], "Check 报价 清单.csv")
        self.assertNotIn(str(self.root), json.dumps(result, ensure_ascii=False))
        self.assertEqual(set(result["verified_files"]), set(saved["attachments"]))
        self.assertEqual(result["missing_resources"], [])
        self.assertTrue(
            all(i["verified"] and "path" not in i for i in result["resources"])
        )
        output = self.root / "restored"
        view = self.call(
            "fresh", "context", tid, "--cached", "--with-files", "--output", output
        )
        self.assertEqual(
            {r["name"]: Path(r["path"]).read_bytes() for r in view["resources"]},
            originals,
        )
        self.assertEqual(draft.read_bytes(), b"other version")

    def test_create_task_files_and_repair(self):
        image = SCRIPT.parents[5] / "docs/screenshots/zh-CN/board-light.png"
        brief = self.root / "需求说明.txt"
        brief.write_text("check sidebar height")
        folder = self.call("a", "mkdir", self.project, "设计")["id"]
        prior = self.call("a", "context", self.task)["revision"]
        saved = self.call(
            "a",
            "create",
            self.project,
            "Fix menu",
            "--parent",
            self.task,
            "--owner",
            "b@team.test",
            "--resource",
            folder,
            "--file",
            image,
            "--file",
            brief,
        )
        self.assertTrue(saved["synced"])
        self.assertEqual(saved["id"], saved["task"])
        self.assertEqual(
            self.git("--git-dir", self.remote, "rev-parse", saved["revision"] + "^"),
            prior,
        )
        self.assertEqual([r["name"] for r in saved["files"]], [image.name, brief.name])
        tid = saved["id"]
        view = self.call(
            "b", "context", tid, "--with-files", "--output", self.root / "received"
        )
        self.assertEqual(view["last_delivery_id"], "")
        self.assertEqual(view["task"]["stage"], "计划")
        self.assertEqual(view["task"]["parent"], self.task)
        self.assertEqual(view["history"][0]["attachments"], saved["attachments"])
        self.assertEqual(
            set(view["task"]["resources"]), {folder, *saved["attachments"]}
        )
        self.assertNotIn(str(self.root), json.dumps(view["history"]))
        self.assertEqual(
            {
                r["name"]: Path(r["path"]).read_bytes()
                for r in view["resources"]
                if "path" in r
            },
            {image.name: image.read_bytes(), brief.name: brief.read_bytes()},
        )
        self.assertEqual(len(self.call("b", "library", self.project, "--task", tid)), 3)
        brief.write_text("additional notes")
        repair = self.call(
            "a", "change", tid, "--expected", tid, "--file", brief, "--note", "补充附件"
        )
        self.assertTrue(repair["synced"])
        self.assertNotEqual(repair["files"][0]["name"], brief.name)
        self.call(
            "a",
            "change",
            tid,
            "--expected",
            tid,
            "--file",
            brief,
            "--note",
            "stale",
            fail=True,
        )
        after = self.call("b", "context", tid)
        self.assertEqual(after["last_delivery_id"], "")
        self.assertEqual(len(after["resources"]), 4)
        for field in (
            "stage",
            "owner",
            "parent",
            "title",
            "priority",
            "due",
            "depends_on",
        ):
            self.assertEqual(view["task"][field], after["task"][field])

    def test_create_task_files_fail_together_or_sync_once(self):
        valid = self.root / "brief.md"
        valid.write_text("qa")
        secret = self.root / ".env"
        secret.write_text("do not share")
        before = self.call("a", "context", self.task)["revision"]
        for args in [
            ("--file", secret),
            ("--file", self.root / "missing.txt"),
            ("--resource", "0" * 16),
        ]:
            self.call(
                "a", "create", self.project, "bad", "--file", valid, *args, fail=True
            )
        self.assertEqual(self.call("b", "context", self.task)["revision"], before)
        self.assertEqual(self.call("a", "library", self.project), [])
        offline = self.root / "offline"
        self.remote.rename(offline)
        saved = self.call("a", "create", self.project, "offline", "--file", valid)
        self.assertFalse(saved["synced"])
        valid.unlink()
        offline.rename(self.remote)
        self.assertTrue(self.call("a", "sync")["synced"])
        current = self.call("b", "context", saved["id"])
        self.assertEqual([r["id"] for r in current["resources"]], saved["attachments"])
        self.assertEqual(len(current["history"]), 1)

    def approve(self, task, submission):
        return self.call(
            "a", "approve", task, "--expected", submission["id"], "--confirm"
        )

    def finish(self, task, who="a"):
        self.call(who, "context", task)
        delivery = self.call(
            who,
            "submit",
            task,
            "--summary",
            "完成修改",
            "--verification",
            "已复测",
            "--outcome",
            "fixed",
            "--changes",
            "修改测试文件",
        )
        return self.approve(task, delivery)

    def test_progress_review_and_completion(self):
        project = self.call(
            "a",
            "project",
            "Search",
            "--stages",
            "Open",
            "In Progress",
            "Blocked",
            "In review",
            "Done",
        )["id"]
        t = self.call("a", "create", project, "Search", "--goal", "fix")["id"]
        view = self.call("b", "context", t)
        self.assertEqual(view["me"], "b@team.test")
        self.assertEqual(view["workflow"]["review"], "In review")
        started = self.call(
            "b", "progress", t, "start", "--note", "Indexing", "--expected", t
        )
        self.assertTrue(started["synced"])
        self.assertEqual(
            (started["owner"], started["stage"]), ("b@team.test", "In Progress")
        )
        self.call("a", "progress", t, "start", "--note", "take over", fail=True)
        self.call(
            "b",
            "progress",
            t,
            "milestone",
            "--note",
            "stale",
            "--expected",
            t,
            fail=True,
        )
        update = self.call(
            "b",
            "progress",
            t,
            "milestone",
            "--note",
            "Index built",
            "--expected",
            started["id"],
        )
        self.assertFalse(update["stage_changed"])
        current = self.call("a", "context", t)
        self.assertEqual(current["task"]["heads"][0]["id"], started["id"])
        self.assertEqual(current["last_delivery_id"], "")
        self.assertEqual(current["history"][-1]["progress"], "milestone")
        self.assertEqual(current["history"][-1]["kind"], "note")
        for event, stage in (("blocked", "Blocked"), ("resume", "In Progress")):
            result = self.call("b", "progress", t, event, "--note", "Test service")
            self.assertEqual(result["stage"], stage)
        file = self.root / "qa.txt"
        file.write_text("QA evidence")
        review = self.call(
            "b",
            "--lang",
            "en",
            "progress",
            t,
            "review",
            "--summary",
            "Search ready",
            "--outcome",
            "fixed",
            "--verification",
            "2 passed",
            "--commit",
            "abc1234",
            "--file",
            file,
            "--expected",
            result["id"],
        )
        self.assertEqual(review["stage"], "In review")
        self.assertTrue(review["synced"])
        viewed = self.call(
            "a", "context", t, "--with-files", "--output", self.root / "review"
        )
        self.assertFalse(viewed["task"]["completed"])
        self.assertEqual(viewed["last_delivery_id"], review["id"])
        self.assertEqual(viewed["history"][-1]["delivery"]["type"], "review")
        self.assertEqual(viewed["history"][-1]["delivery"]["verification"], "2 passed")
        self.assertEqual(viewed["history"][-1]["delivery"]["commits"], ["abc1234"])
        self.assertIn("Ready for review", viewed["history"][-1]["note"])
        self.assertEqual(
            Path(viewed["resources"][0]["path"]).read_bytes(), file.read_bytes()
        )
        self.call("b", "approve", t, "--confirm", "--expected", review["id"], fail=True)
        self.approve(t, review)
        self.assertTrue(self.call("a", "context", t)["task"]["completed"])
        self.call("b", "progress", t, "start", "--note", "oops", fail=True)

    def test_progress_default_stages_and_stale_claim(self):
        project = self.call("a", "project", "默认")["id"]
        t = self.call("a", "create", project, "任务", "--goal", "report")["id"]
        self.call("b", "context", t)
        self.call("a", "change", t, "--note", "调整范围", "--priority", "P0")
        self.call("b", "progress", t, "start", "--note", "stale", fail=True)
        current = self.call("b", "context", t)
        started = self.call(
            "b",
            "progress",
            t,
            "start",
            "--note",
            "调研",
            "--expected",
            current["task"]["heads"][0]["id"],
        )
        self.assertEqual(started["stage"], "进行中")
        held = self.call("b", "progress", t, "blocked", "--note", "等待服务")
        self.assertEqual(held["stage"], "进行中")
        reviewed = self.call(
            "b",
            "progress",
            t,
            "review",
            "--note",
            "待用户确认",
            "--verification",
            "checked",
            "--outcome",
            "report",
        )
        self.assertEqual(reviewed["stage"], "待验收")
        self.call("a", "archive", t, "--note", "搁置")
        self.call("b", "progress", t, "resume", "--note", "no", fail=True)

    def test_progress_custom_columns(self):
        for columns in (
            ("排队", "上线"),
            ("Open", "Development", "Doing", "核对", "Done"),
        ):
            project = self.call("a", "project", columns[0], "--stages", *columns)["id"]
            t = self.call("a", "create", project, "Task", "--goal", "report")["id"]
            self.assertIsNone(self.call("b", "context", t)["workflow"]["active"])
            result = self.call("b", "progress", t, "start", "--note", "work")
            self.assertEqual(result["stage"], columns[0])
            self.assertEqual(result["owner"], "b@team.test")
            for stage in (columns[0], columns[-1], "missing"):
                self.call(
                    "b",
                    "progress",
                    t,
                    "review",
                    "--note",
                    "oops",
                    "--stage",
                    stage,
                    fail=True,
                )
            review = self.call(
                "b",
                "progress",
                t,
                "review",
                "--note",
                "manual check",
                "--verification",
                "checked",
                "--outcome",
                "report",
            )
            self.assertEqual(review["stage"], columns[0])
            self.assertFalse(self.call("a", "context", t)["task"]["completed"])
            if len(columns) > 2:
                self.call(
                    "a", "reject", t, "--expected", review["id"], "--note", "再查"
                )
                self.call("b", "pull")
                custom = self.call(
                    "b",
                    "progress",
                    t,
                    "review",
                    "--note",
                    "check",
                    "--stage",
                    "核对",
                    "--verification",
                    "checked",
                    "--outcome",
                    "report",
                )
                self.assertEqual(custom["stage"], "核对")

    def test_progress_guards(self):
        t = self.task
        self.call("a", "role", self.project, "b@team.test", "viewer")
        self.call("b", "progress", t, "start", "--note", "no", fail=True)
        self.call("a", "role", self.project, "b@team.test", "member")
        dep = self.call("a", "create", self.project, "Prepare", "--goal", "fix")["id"]
        self.call("a", "change", t, "--depends-on", dep, "--note", "wait")
        before = self.call("b", "context", t)
        for event in ("start", "resume", "review"):
            self.call("b", "progress", t, event, "--note", "no", fail=True)
        self.assertEqual(self.call("a", "context", t)["revision"], before["revision"])
        blocked = self.call(
            "b", "progress", t, "blocked", "--note", "waiting for setup"
        )
        self.assertEqual(blocked["stage"], "计划")
        self.finish(dep)
        started = self.call("b", "progress", t, "resume", "--note", "ready")
        self.assertEqual(started["stage"], "开发")
        self.call("a", "create", self.project, "child", "--parent", t)
        self.call("b", "progress", t, "review", "--note", "early", fail=True)
        self.call(
            "b", "progress", t, "milestone", "--note", "password=secret", fail=True
        )
        self.remote.rename(self.root / "offline")
        self.call("b", "progress", t, "milestone", "--note", "offline", fail=True)
        self.assertEqual(
            self.call("b", "context", t, "--cached")["task"]["heads"][0]["id"],
            started["id"],
        )

    def test_approved_batch_is_stable_until_explicit_adoption(self):
        import zipfile

        root = self.root / "proto"
        assets = root / "styles"
        assets.mkdir(parents=True)
        html, css = root / "index.html", assets / "app.css"
        html.write_text('<link rel="stylesheet" href="styles/app.css">')
        css.write_text("body{color:red}")
        args = ["--file", html, "--file", css, "--file-root", root]
        tid = self.call(
            "a", "create", self.project, "原型", "--owner", "b@team.test", *args
        )["id"]
        self.call("b", "baseline", tid, tid, "--expected", tid, fail=True)
        approved = self.call("a", "baseline", tid, tid, "--expected", tid)["id"]
        self.call("a", "adopt", tid, tid, "--expected", approved, fail=True)
        adopted = self.call("b", "adopt", tid, tid, "--expected", approved)["id"]
        css.write_text("body{color:green}")
        newer = self.call(
            "a", "change", tid, "--expected", adopted, "--note", "新稿", *args
        )["id"]
        ctx = self.call("b", "context", tid)
        self.assertEqual(ctx["task"]["baseline"], tid)
        self.assertEqual(ctx["task"]["adopted"], tid)
        self.assertEqual(
            [f["change"] for f in ctx["batches"][-1]["files"]], ["same", "changed"]
        )
        self.call("b", "adopt", tid, newer, "--expected", newer, fail=True)
        self.call("a", "baseline", tid, newer, "--expected", adopted, fail=True)
        for selector, names in [
            ("baseline", {"styles/app.css": "red"}),
            (newer, {"styles/app.css": "green"}),
            ("all", {"V1/styles/app.css": "red", "V2/styles/app.css": "green"}),
        ]:
            target = self.root / (selector + ".zip")
            cmd = ["bundle", tid, "--batch", selector, "--output", target]
            self.call("b", *cmd)
            self.call("b", *cmd, fail=True)
            with zipfile.ZipFile(target) as z:
                self.assertEqual(len(z.namelist()), len(names) * 2)
                for path, color in names.items():
                    self.assertIn(color, z.read(path).decode())
        changed = self.call("a", "baseline", tid, newer, "--expected", newer)["id"]
        self.assertEqual(self.call("b", "context", tid)["task"]["adopted"], tid)
        self.call("b", "adopt", tid, newer, "--expected", changed)
        result = self.call("a", "context", tid)
        self.assertEqual(result["task"]["adopted"], newer)
        self.assertEqual(len(result["batches"]), 2)
        self.call("a", "change", tid, "--owner", "a@team.test", "--note", "重新指派")
        self.assertFalse(self.call("a", "context", tid)["task"].get("adopted"))

    def test_portable_agent_prompt(self):
        folder = self.call("a", "mkdir", self.project, "接口说明")["id"]
        child = self.call(
            "a", "create", self.project, "补充单测", "--parent", self.task
        )["id"]
        dependency = self.call("a", "create", self.project, "核对接口")["id"]
        self.call(
            "a",
            "change",
            self.task,
            "--depends-on",
            dependency,
            "--resource",
            folder,
            "--note",
            "接口未就绪",
            "--priority",
            "P1",
            "--due",
            "2027-05-03",
        )
        path = self.root / "验收.md"
        path.write_text("only in original")
        first = self.call(
            "a", "comment", self.task, "--note", "旧意见", "--file", path
        )["id"]
        self.call("a", "edit-comment", self.task, first, "--note", "保留新意见")
        second = self.call("a", "comment", self.task, "--note", "已撤销的文字")["id"]
        self.call("a", "withdraw", self.task, second)
        self.call("a", "note", self.task, "--note", "access_token=private_fixture")
        before = self.call("a", "context", self.task)

        def read(lang):
            return subprocess.check_output(
                [
                    sys.executable,
                    "-B",
                    SCRIPT,
                    "--lang",
                    lang,
                    "context",
                    self.task,
                    "--prompt",
                    "--cached",
                ],
                env={**os.environ, "GIT_TEAM_BOARD_HOME": str(self.root / "a")},
                text=True,
            )

        prompt = read("zh-CN")
        for term in (
            self.task,
            self.project,
            "验收搜索",
            "P1",
            "2027-05-03",
            "受阻",
            child,
            dependency,
            folder,
            "接口说明",
            "验收.md",
            "保留新意见",
            "接口未就绪",
            "b@team.test",
        ):
            self.assertIn(term, prompt)
        for term in (
            "已撤销的文字",
            "旧意见",
            "only in original",
            "private_fixture",
            str(self.root),
        ):
            self.assertNotIn(term, prompt)
        self.assertIn("Assignee", read("en"))
        self.assertEqual(
            before["revision"], self.call("a", "show", "--cached")["revision"]
        )
        self.call("a", "archive", self.task, "--note", "验收历史")
        self.assertIn("已归档", read("zh-CN"))

    def test_delivery_and_recovery(self):
        t = self.task
        self.git(
            "-C",
            "code",
            "-c",
            "user.name=Dev",
            "-c",
            "user.email=dev@team.test",
            "commit",
            "-m",
            "Implement",
        )
        oid = self.git("-C", "code", "rev-parse", "HEAD")
        context = self.root / "context.md"
        context.write_text("验收标准和执行过程")
        report = self.root / "report.txt"
        report.write_text("all passed")
        second = self.root / "test.bin"
        second.write_bytes(bytes(range(256)))
        rid = self.call("a", "upload", self.project, context)["id"]
        self.call("a", "change", t, "--resource", rid, "--note", "原始链接")
        self.call("b", "pull")
        old = self.call("b", "context", t)
        head = old["revision"]
        result = self.call(
            "b",
            "complete",
            t,
            "--expected",
            old["task"]["heads"][0]["id"],
            "--summary",
            "完成搜索",
            "--outcome",
            "fixed",
            "--verification",
            "2 passed",
            "--decisions",
            "选择索引",
            "--context",
            context,
            "--file",
            report,
            "--file",
            second,
            "--code-repo",
            self.root / "code",
        )
        self.assertTrue(result["synced"])
        self.assertEqual(
            self.git("--git-dir", self.remote, "rev-parse", result["revision"] + "^"),
            head,
        )
        target = self.root / "delivered"
        view = self.call("a", "context", t, "--with-files", "--output", target)
        self.assertNotEqual(view["task"]["stage"], "上线")
        self.assertFalse(view["task"]["completed"])
        delivery = view["history"][-1]["delivery"]
        self.assertEqual(delivery["commits"], [oid])
        self.assertEqual(delivery["changed_files"], ["pending.txt"])
        self.assertEqual(delivery["repository"], "code")
        self.assertEqual(delivery["verification"], "2 passed")
        self.assertEqual(delivery["context"], context.read_text())
        self.assertEqual(len(delivery["attachments"]), 2)
        self.assertEqual(result["attachments"], delivery["attachments"])
        self.assertEqual(view["last_delivery_id"], result["id"])
        self.assertIn(rid, view["task"]["resources"])
        self.assertEqual(
            {r["name"]: Path(r["path"]).read_bytes() for r in view["resources"]},
            {f.name: f.read_bytes() for f in [context, report, second]},
        )
        self.assertEqual(self.call("a", "inbox")[0]["id"], result["id"])
        self.call("a", "context", t, "--with-files", "--output", target, fail=True)
        self.call("b", "complete", t, "--summary", "重复", fail=True)
        self.assertEqual(self.call("b", "context", t)["revision"], view["revision"])
        self.approve(t, result)
        self.assertTrue(self.call("a", "context", t)["task"]["completed"])
        self.call("a", "archive", t, "--note", "已上线")
        self.assertEqual(len(self.call("b", "context", t)["resources"]), 3)

    def test_handoff_stale_cli(self):
        # Project owner still has write access after reassignment.
        self.call("b", "handoff", self.task, "--to", "c@team.test")
        self.call("a", "complete", self.task, "--summary", "stale", fail=True)
        current = self.call("a", "context", self.task)
        self.assertEqual(current["task"]["owner"], "c@team.test")
        self.assertFalse(current["task"]["completed"])

    def test_atomic_delivery_failure(self):
        t = self.task
        f = self.root / "report.md"
        f.write_text("proof")
        secret = self.root / ".env"
        secret.write_text("config")
        before = self.call("b", "context", t)["revision"]
        for extra in [
            ("--file", secret),
            ("--file", self.root / "missing"),
            ("--commit", "bad-id"),
            ("--expected", "old"),
            ("--context", secret),
            ("--verification", "password=example"),
        ]:
            self.call(
                "b",
                "complete",
                t,
                "--summary",
                "done",
                "--outcome",
                "fixed",
                "--changes",
                "修改文件",
                "--verification",
                "已复测",
                "--file",
                f,
                *extra,
                fail=True,
            )
        self.assertEqual(self.call("b", "context", t)["revision"], before)
        self.assertEqual(self.call("a", "library", self.project), [])
        self.call("a", "create", self.project, "未完成", "--parent", t)
        self.call(
            "b",
            "complete",
            t,
            "--summary",
            "done",
            "--outcome",
            "fixed",
            "--changes",
            "修改文件",
            "--verification",
            "已复测",
            "--file",
            f,
            fail=True,
        )
        self.assertEqual(self.call("a", "library", self.project), [])
        self.assertFalse(self.call("a", "context", t)["task"]["completed"])
        self.call("a", "role", self.project, "b@team.test", "viewer")
        self.call("b", "complete", t, "--summary", "blocked", fail=True)
        self.call("b", "handoff", t, "--to", "a@team.test", fail=True)

    def test_handoff_context_and_offline_sync(self):
        t = self.task
        self.configure("c", "c@team.test")
        file = self.root / "check.md"
        file.write_text("# Work")
        self.call("a", "comment", t, "--note", "参考", "--file", file)
        sent = self.call(
            "b",
            "handoff",
            t,
            "--to",
            "c@team.test",
            "--summary",
            "待复测",
            "--file",
            file,
            "--remaining",
            "移动端",
            "--next-steps",
            "复测",
            "--commit",
            "abc1234",
        )
        self.assertTrue(sent["synced"])
        view = self.call("c", "context", t)
        self.assertEqual(len(view["resources"]), 2)
        self.assertEqual(view["task"]["stage"], "计划")
        self.assertEqual(view["task"]["handoff"]["id"], sent["id"])
        self.assertEqual(self.call("c", "inbox")[0]["id"], sent["id"])
        self.assertEqual(view["history"][-1]["delivery"]["commits"], ["abc1234"])
        self.assertFalse(view["task"]["pending_acceptance"])
        self.assertTrue(view["history"][-1]["assigned"])
        self.assertNotIn("request_acceptance", view["history"][-1])
        self.assertFalse(any(e.get("accepts") for e in view["history"]))
        offline = self.remote.rename(self.root / "offline.git")
        try:
            result = self.call(
                "c",
                "complete",
                t,
                "--summary",
                "离线交付",
                "--outcome",
                "fixed",
                "--changes",
                "修改文件",
                "--verification",
                "已复测",
                "--file",
                file,
            )
            self.assertFalse(result["synced"])
        finally:
            offline.rename(self.remote)
        self.call("a", "note", t, "--note", "补充说明")
        self.assertTrue(self.call("c", "sync")["synced"])
        view = self.call("a", "context", t, "--with-files")
        self.assertFalse(view["task"]["completed"])
        self.approve(t, result)
        self.assertEqual(len(view["resources"]), 3)
        self.assertEqual(
            len([e for e in view["history"] if e["id"] == result["id"]]), 1
        )

    def test_post_and_reply(self):
        task = self.task
        self.configure("c", "c@team.test")
        f = self.root / "demo.md"
        f.write_text("# Sample")
        first = self.call(
            "b",
            "comment",
            task,
            "--note",
            "请@c@team.test 核对 `@a@other.test`",
            "--file",
            f,
        )
        self.assertTrue(first["synced"])
        msg = self.call("c", "inbox")[0]
        self.assertEqual(msg["mentions"], ["c@team.test"])
        self.assertEqual(msg["note"], "")
        comment = self.call("c", "comments", task)[0]
        self.assertEqual(comment["id"], first["id"])
        self.assertEqual(
            self.call("a", "library", self.project)[0]["id"], comment["attachments"][0]
        )
        self.assertEqual(
            self.call("a", "library", self.project, "--task", task)[0]["id"],
            comment["attachments"][0],
        )
        reply = self.call(
            "c", "comment", task, "--note", "收到", "--reply-to", first["id"]
        )["id"]
        self.call("a", "comment", task, "--note", "好的", "--reply-to", reply)
        self.assertEqual(self.call("c", "inbox")[0]["reply_to"], reply)
        self.call("a", "edit-comment", task, reply, "--note", "篡改", fail=True)
        self.call("a", "withdraw", task, reply, fail=True)
        self.call("b", "react", task, reply, "👍")
        self.assertEqual(
            self.call("c", "comments", task)[1]["reactions"], {"👍": ["b@team.test"]}
        )
        self.call("b", "react", task, reply, "👍", "--remove")
        version = self.call(
            "c", "edit-comment", task, reply, "--note", "已看过", "--version", reply
        )["id"]
        self.call("c", "withdraw", task, reply, "--version", reply, fail=True)
        self.call("c", "withdraw", task, reply, "--version", version)
        self.call(
            "b", "comment", task, "--note", "继续", "--reply-to", reply, fail=True
        )
        card = self.call("b", "show", "--task", task)["tasks"][0]
        self.assertNotIn("已看过", json.dumps(card, ensure_ascii=False))
        self.assertTrue(card["comments"][1]["withdrawn"])
        self.assertEqual(card["comment_count"], 2)
        self.assertEqual(card["latest"]["note"], "验收搜索")
        self.assertEqual(card["count"], 1)
        totals = self.call("a", "report", self.project)["totals"]
        self.assertEqual(totals["comments"], 3)
        self.assertEqual(totals["notes"], 0)
        self.call("a", "role", self.project, "b@team.test", "viewer")
        self.call("b", "comment", task, "--note", "无法发送", fail=True)
        self.call("b", "react", task, first["id"], "👍", fail=True)

    def test_concurrent_discussion_and_handoff(self):
        offline = self.remote.rename(self.root / "offline.git")
        try:
            saved = self.call("b", "comment", self.task, "--note", "离线讨论")
            self.assertFalse(saved["synced"])
        finally:
            offline.rename(self.remote)
        self.call("a", "comment", self.task, "--note", "另一条")
        self.call("a", "change", self.task, "--stage", "开发", "--note", "交接进度")
        self.assertTrue(self.call("b", "sync")["synced"])
        card = self.call("a", "show", "--task", self.task)["tasks"][0]
        self.assertFalse(card["conflict"])
        self.assertEqual(card["stage"], "开发")
        self.assertEqual(card["latest"]["note"], "交接进度")
        self.assertEqual(card["comment_count"], 2)
        self.assertCountEqual(
            [c["text"] for c in card["comments"]], ["离线讨论", "另一条"]
        )

    def test_task_tree(self):
        parent = self.task
        child = self.call("b", "create", self.project, "二级", "--parent", parent)["id"]
        grandchild = self.call("b", "create", self.project, "三级", "--parent", child)[
            "id"
        ]
        rows = self.call("a", "tree", parent)
        self.assertEqual(
            [(r["id"], r["depth"]) for r in rows],
            [(parent, 0), (child, 1), (grandchild, 2)],
        )
        self.call("b", "comment", child, "--note", "归档前")
        self.call("b", "archive", grandchild, "--note", "暂缓", "--allow-blocking")
        self.call("b", "comment", grandchild, "--note", "归档后", fail=True)
        self.assertTrue(self.call("a", "tree", parent)[-1]["archived"])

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
            "联调",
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
        self.assertEqual(self.call("a", "show", "--mine")["tasks"][0]["stage"], "联调")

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
        for who, stage in [("a", "开发"), ("b", "联调")]:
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
            "联调",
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
            "联调",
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

    def test_links_and_schedule(self):
        p, t = self.project, self.task

        def create(title, *args):
            return self.call("a", "create", p, title, "--goal", "fix", *args)["id"]

        first = create("准备")
        child = create(
            "分析",
            "--parent",
            t,
            "--due",
            "2020-01-02",
            "--priority",
            "p0",
            "--depends-on",
            first,
        )
        self.assertEqual(
            self.call(
                "b", "show", "--parent", t, "--overdue", "--priority", "P0", "--blocked"
            )["tasks"][0]["id"],
            child,
        )

        def change(task, *args, **opts):
            return self.call("a", "change", task, "--note", "说明", *args, **opts)

        change(child, "--stage", "开发", fail=True)
        change(first, "--depends-on", t, fail=True)
        change(first, "--parent", first, fail=True)
        change(first, "--due", "2026-02-30", fail=True)
        self.finish(first)
        self.call("a", "archive", first, "--note", "完成")
        change(child, "--stage", "开发")
        change(t, "--stage", "上线", fail=True)
        change(child, "--clear-due")
        self.finish(child)
        self.finish(t, "b")
        result = self.call("b", "show", "--task", t)["tasks"][0]
        self.assertEqual(result["children_done"], 1)
        self.assertTrue(result["completed"])
        change(child, "--clear-parent", "--clear-dependencies")
        self.assertEqual(self.call("b", "show", "--parent", t)["tasks"], [])

    def test_assignment_is_immediate_and_optional_receipt_is_distinct_from_read(self):
        p, tid = self.project, self.task
        self.call("b", "read", tid)
        incoming = self.call("b", "focus", "--project", p, "--filter", "incoming")
        self.assertEqual(incoming["unread"], 0)
        self.assertEqual(incoming["tasks"][0]["handoff"]["id"], tid)
        self.assertFalse(incoming["tasks"][0]["pending_acceptance"])
        self.assertEqual(self.call("a", "focus")["tasks"], [])
        self.assertEqual(self.call("b", "show", "--mine")["tasks"][0]["id"], tid)
        self.assertEqual(self.call("a", "report", p)["totals"]["accepted"], 0)
        self.call("a", "accept", tid, fail=True)
        self.call("a", "change", tid, "--priority", "P0", "--note", "urgent")
        self.call("b", "accept", tid, "--assignment", tid, "--note", "接手")
        self.call("b2", "accept", tid, fail=True)
        receipt = self.call("a", "inbox", "--project", p)[0]
        self.assertEqual(receipt["accepts"], tid)
        self.assertNotIn("waiting", self.call("a", "focus")["counts"])
        totals = self.call("a", "report", p)["totals"]
        self.assertEqual((totals["accepted"], totals["notes"]), (1, 0))
        self.call("a", "change", tid, "--owner", "a@team.test", "--note", "接回")
        self.call("a", "change", tid, "--owner", "b@team.test", "--note", "新交接")
        self.call("b", "accept", tid, "--assignment", tid, fail=True)
        self.assertEqual(self.call("b", "focus")["counts"]["incoming"], 1)

    def test_focus_dates_claim_and_viewer_assignment(self):
        p = self.project
        first = self.call("a", "create", p, "等待认领")["id"]
        self.call("b", "claim", first)
        self.call("a", "claim", first, fail=True)
        self.call("a", "role", p, "v@team.test", "viewer")
        self.call("a", "create", p, "只读", "--owner", "v@team.test", fail=True)
        for days in (-1, 0, 3, 4):
            self.call(
                "a",
                "create",
                p,
                str(days),
                "--owner",
                "b@team.test",
                "--due",
                (date.today() + timedelta(days=days)).isoformat(),
                "--depends-on",
                first,
            )
        focus = self.call("b", "focus")
        self.assertEqual(
            [focus["counts"][k] for k in ("overdue", "today", "soon", "blocked")],
            [1, 1, 1, 4],
        )
        self.assertEqual(len(focus["tasks"]), 5)
        self.assertEqual(
            self.call("b", "focus", "--filter", "overdue")["tasks"][0]["blocked_by"],
            [first],
        )

    def test_project_receipt_scope_and_archived_notification(self):
        other = self.call("a", "project", "其他项目")["id"]
        self.call("a", "create", other, "跨项目", "--owner", "b@team.test")
        self.call("a", "archive", self.task, "--note", "结束")
        messages = self.call("b", "inbox", "--project", self.project)
        self.assertTrue(messages[0]["task_archived"])
        self.assertEqual(messages[0]["task_title"], "接入搜索")
        self.call("b", "read", "all", "--project", self.project)
        self.assertEqual(
            [e["project"] for e in self.call("b", "inbox", "--unread")], [other]
        )
        self.assertFalse(self.call("b", "focus", "--project", self.project)["tasks"])

    def test_archive_impact_uses_latest_links_and_preserves_blocking(self):
        dependent = self.call(
            "b", "create", self.project, "联调", "--depends-on", self.task
        )["id"]
        self.assertIn(
            dependent, self.call("a", "archive", self.task, "--note", "暂缓", fail=True)
        )
        self.call("a", "archive", self.task, "--note", "暂缓", "--allow-blocking")
        card = self.call("b", "show", "--task", dependent)["tasks"][0]
        self.assertEqual(card["blocked_by"], [self.task])
        self.assertEqual(card["archived_links"][self.task], "接入搜索")
        self.call("a", "restore", self.task, "--note", "恢复")
        self.assertIn(
            dependent,
            self.call("a", "show", "--task", self.task)["tasks"][0]["archive_impact"],
        )

    def test_role_rules(self):
        self.call("a", "role", self.project, "*", "viewer")
        self.call("b", "pull")
        self.call("b", "note", self.task, "--note", "只读", fail=True)
        self.call(
            "b", "change", self.task, "--stage", "开发", "--note", "测试", fail=True
        )
        self.call("b", "mkdir", self.project, "数据", fail=True)
        self.call("a", "role", self.project, "b@team.test", "admin")
        free = self.call("a", "create", self.project, "测试")["id"]
        self.call("b", "pull")
        self.call("b", "change", free, "--stage", "开发", "--note", "管理员更新")
        self.call("b", "role", self.project, "*", "member", fail=True)
        self.call("a", "role", self.project, "b@team.test", "inherit")
        self.assertEqual(self.call("b", "show")["projects"][0]["role"], "viewer")

    def test_cli_effective_roles_and_library_guards(self):
        p = self.project
        self.assertEqual(self.call("a", "roles", p)["role"], "owner")
        self.call("a", "role", p, "*", "viewer")
        self.call("b", "mkdir", p, "只读", fail=True)
        self.assertEqual(self.call("b", "roles", p, "--cached")["role"], "viewer")
        self.call("a", "role", p, "b@team.test", "member")
        self.call("b", "mkdir", p, "成员目录")
        roles = self.call("a", "roles", p, "--email", "B@TEAM.TEST")
        self.assertEqual(roles["members"], {"b@team.test": "member"})
        self.assertEqual(roles["role"], "member")
        self.assertEqual(roles["default_role"], "viewer")
        self.call("a", "role", p, "b@team.test", "inherit")
        self.assertEqual(self.call("b", "roles", p)["role"], "viewer")
        self.call("a", "roles", p, "--email", "invalid", fail=True)

    def test_library_and_concurrent_attachment(self):
        p = self.project
        folder = self.call("a", "mkdir", p, "文档")["id"]
        nested = self.call("a", "mkdir", p, "图片", "--folder", folder)["id"]
        path = self.root / "test.bin"
        path.write_bytes(bytes(range(256)) * 32)
        rid = self.call("a", "upload", p, str(path), "--folder", nested)["id"]
        self.call("b", "note", self.task, "--note", "同步前并发追加")
        self.assertEqual(self.call("b", "library", p, "--folder", nested)[0]["id"], rid)
        dest = self.root / "copy"
        self.call("b", "download", rid, "--output", str(dest))
        self.assertEqual(dest.read_bytes(), path.read_bytes())
        self.call("b", "download", rid, "--output", str(dest), fail=True)
        self.call(
            "b",
            "change",
            self.task,
            "--resource",
            folder,
            "--resource",
            rid,
            "--note",
            "资料",
        )
        task = self.call("a", "show", "--task", self.task)["tasks"][0]
        self.assertEqual(set(task["resources"]), {rid, folder})
        linked = self.call("a", "library", p, "--task", self.task)
        self.assertEqual({e["id"] for e in linked}, {rid, folder})
        self.call("a", "library", p, "--folder", rid, fail=True)
        other = self.call("a", "project", "其他")["id"]
        self.call("a", "library", other, "--task", self.task, fail=True)
        self.call("a", "create", other, "越界", "--resource", rid, fail=True)
        self.call("a", "change", self.task, "--clear-resources", "--note", "解除")
        self.assertFalse(
            self.call("b", "show", "--task", self.task)["tasks"][0]["resources"]
        )

    def test_concurrent_planning_conflict(self):
        for who, d in [("a", "2027-01-01"), ("b", "2027-01-02")]:
            self.call(who, "change", self.task, "--due", d, "--note", "更新日期")
        task = self.call("a", "show", "--task", self.task)["tasks"][0]
        self.assertTrue(task["conflict"])
        self.assertEqual(len({h["due"] for h in task["heads"]}), 2)
        self.call(
            "a",
            "change",
            self.task,
            "--owner",
            "a@team.test",
            "--stage",
            "计划",
            "--due",
            "2027-01-03",
            "--note",
            "解决",
        )
        self.assertFalse(self.call("b", "show")["tasks"][0]["conflict"])

    def test_reports_use_actor_and_current_owner_separately(self):
        self.finish(self.task, "b")
        self.call("b", "pull")
        self.call(
            "b",
            "change",
            self.task,
            "--owner",
            "a@team.test",
            "--note",
            "已转交",
        )
        self.call("b", "note", self.task, "--note", "记录")
        report = self.call("a", "report", self.project)
        rows = {r["email"]: r for r in report["rows"]}
        self.assertEqual(rows["a@team.test"]["completed"], 1)
        self.assertEqual(rows["a@team.test"]["created"], 1)
        self.assertEqual(rows["b@team.test"]["finished"], 1)
        self.assertEqual(rows["b@team.test"]["handoffs"], 1)
        self.assertEqual(rows["b@team.test"]["notes"], 1)
        self.assertEqual(rows["b@team.test"]["assigned"], 0)
        before = self.call("a", "report", self.project, "--until", "2000-01-01")
        self.assertEqual(before["totals"]["finished"], 0)
        self.assertEqual(before["totals"]["completed"], 1)
        self.call("a", "archive", self.task, "--note", "归档")
        old = self.call("a", "report", self.project)
        self.assertEqual(old["totals"]["assigned"], 0)
        self.assertEqual(old["totals"]["finished"], 1)

    def test_density_is_local_to_profile(self):
        old = self.call("a", "show", "--cached")
        self.assertEqual(old["density"], "compact")
        self.call("a", "density", "standard")
        new = self.call("a", "show", "--cached")
        self.assertEqual(new["density"], "standard")
        self.assertEqual(old["revision"], new["revision"])
        self.assertEqual(old["language"], new["language"])
        self.assertEqual(self.call("b", "show", "--cached")["density"], "compact")
        self.call("a", "density", "compact")
        self.assertEqual(self.call("a", "show", "--cached")["density"], "compact")

    def test_language_does_not_change_git(self):
        old = self.call("a", "show", "--cached")
        self.call("a", "language", "en")
        new = self.call("a", "show", "--cached")
        self.assertEqual(old["revision"], new["revision"])
        self.assertEqual(old["connection"], new["connection"])
        self.assertEqual(new["language"], "en")
        self.assertIn(
            "valid YYYY-MM-DD",
            self.call(
                "a", "change", self.task, "--due", "bad", "--note", "test", fail=True
            ),
        )
        self.call("a", "language", "zh-CN")
        self.assertIn(
            "有效",
            self.call(
                "a", "change", self.task, "--due", "bad", "--note", "test", fail=True
            ),
        )

    def test_concurrent_cycle_is_reported_and_repairable(self):
        other = self.call("a", "create", self.project, "测试")["id"]
        self.call("b", "pull")
        self.call("a", "change", other, "--depends-on", self.task, "--note", "1")
        self.call("b", "change", self.task, "--depends-on", other, "--note", "2")
        self.assertTrue(
            all(t["relation_issue"] for t in self.call("a", "show")["tasks"])
        )
        self.call("a", "change", other, "--clear-dependencies", "--note", "解除")
        self.assertFalse(
            any(t["relation_issue"] for t in self.call("b", "show")["tasks"])
        )


if __name__ == "__main__":
    unittest.main()
