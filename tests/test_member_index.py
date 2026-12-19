"""Reproduce incomplete directories on disposable bare repositories."""

import json
import subprocess
import unittest

import test_directory


class IndexTest(unittest.TestCase):
    setUp = test_directory.DirectoryTest.setUp
    cli = test_directory.DirectoryTest.cli
    register = test_directory.DirectoryTest.register

    def git(self, *args, data=None):
        return subprocess.check_output(
            ["git", "--git-dir", self.remote, *args], input=data
        )

    def fixture(self, rows):
        head = self.git("rev-parse", "codex/team-board").strip()
        stream = (
            b"commit refs/heads/codex/team-board\ncommitter Old <old@example.org> 1797219685 +0000\ndata 6\nlegacy\nfrom "
            + head
            + b"\n"
            + rows
            + b"\n"
        )
        self.git("fast-import", "--quiet", data=stream)
        return self.git("rev-parse", "codex/team-board").decode().strip()

    def projections(self):
        return self.git(
            "ls-tree", "-r", "codex/team-board", "directory/people/"
        ).splitlines()

    def test_read_recovers_missing_registration_without_writing(self):
        c = self.cli
        self.register("dev", "小川")
        c("pm", "role", self.pid, "dev@example.org", "member", "--name", "研发")
        originals = self.projections()
        self.assertEqual(len(originals), 3)
        bad = self.fixture(b"D directory/people\n")
        self.assertFalse(self.projections())
        view = c("pm", "show")
        self.assertEqual(view["revision"], bad)
        self.assertEqual(view["directory"]["dev@example.org"], "小川")
        row = c("pm", "members", self.pid, "--search", "小川")["members"][0]
        self.assertEqual((row["name"], row["role"]), ("研发", "member"))
        self.assertFalse(self.projections())
        # The next ordinary write restores the original Git objects exactly.
        c("pm", "create", self.pid, "确认回填")
        self.assertEqual(self.projections(), originals)
        self.assertEqual(self.register("dev", "新姓名")["profile"], "updated")
        self.assertEqual(c("pm", "show")["directory"]["dev@example.org"], "新姓名")

    def test_repair_both_sides_of_merge(self):
        c = self.cli
        t = c("pm", "create", self.pid, "并发修改")["id"]
        c("dev", "pull")
        offline = self.remote.rename(self.root / "offline.git")
        try:
            self.assertFalse(c("dev", "note", t, "--note", "本地进度")["synced"])
        finally:
            offline.rename(self.remote)
        self.register("other", "新同事")
        profiles = self.projections()
        self.fixture(b"D directory/people\n")
        self.assertTrue(c("dev", "sync")["synced"])
        self.assertEqual(self.projections(), profiles)
        self.assertEqual(c("pm", "show")["directory"]["other@example.org"], "新同事")

    def test_incremental_archived_participants_are_project_scoped(self):
        c = self.cli
        other = c("pm", "project", "其他项目")["id"]
        t = c(
            "pm",
            "create",
            self.pid,
            "历史上下文",
            "--owner",
            "first@example.org",
            "--cc",
            "copy@example.org",
        )["id"]
        c(
            "pm",
            "change",
            t,
            "--owner",
            "dev@example.org",
            "--clear-cc",
            "--note",
            "转交",
        )
        c("pm", "archive", t, "--note", "已归档")
        c("pm", "assignment-mode", self.pid, "strict")
        c("pm", "members", self.pid)
        # Old clients could post and upload without a profile. Keep task text
        # and arbitrary direct-message recipients out of the directory.
        stream = bytearray()
        for idx, record in enumerate(
            [
                dict(
                    kind="note",
                    task=t,
                    author="过往参与者",
                    by="writer@example.org",
                    mentions=["ping@example.org"],
                ),
                dict(
                    kind="upload",
                    project=self.pid,
                    author="上传者",
                    by="files@example.org",
                ),
                dict(
                    kind="message",
                    author="其他人",
                    by="direct@example.org",
                    to=["recipient@example.org"],
                ),
            ]
        ):
            key = f"{idx + 30:016x}"
            row = dict(
                id=key,
                version=1,
                seq=idx + 2,
                at="2026-12-14T01:00:00+00:00",
                note="NON_INDEXED_TEXT",
                **record,
            )
            group = record.get("task", key)
            encoded = json.dumps(row).encode()
            stream.extend(
                f"M 100644 inline history/{group[:2]}/{group}/2026-12/{key}.json\ndata {len(encoded)}\n".encode()
                + encoded
                + b"\n"
            )
        self.fixture(bytes(stream))
        rows = c("pm", "members", self.pid)["members"]
        people = {r["email"]: r for r in rows if r["historical"]}
        self.assertEqual(
            set(people),
            {x + "@example.org" for x in ("first", "copy", "writer", "files", "ping")},
        )
        self.assertEqual(people["writer@example.org"]["name"], "过往参与者")
        self.assertTrue(
            all(not r["assignable"] and not r["listed"] for r in people.values())
        )
        self.assertFalse(c("pm", "members", other, "--search", "writer")["members"])
        c("pm", "create", self.pid, "应拒绝", "--owner", "过往参与者", fail="严格模式")
        index = next((self.root / "pm").glob("*.git/participants-v1.json"))
        self.assertNotIn("NON_INDEXED_TEXT", index.read_text())
        for content in (
            "invalid",
            json.dumps(
                dict(json.loads(index.read_text()), projects={self.pid: {"bad": []}})
            ),
        ):
            index.write_text(content)
            self.assertEqual(c("pm", "members", self.pid, "--cached")["members"], rows)
        self.register("writer", "正式登记")
        renamed = c("pm", "members", self.pid, "--search", "writer@")["members"]
        self.assertEqual(len(renamed), 1)
        self.assertEqual(renamed[0]["name"], "正式登记")
        self.assertFalse(renamed[0]["historical"])
