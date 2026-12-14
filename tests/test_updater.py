"""Real disposable Git remotes. The Codex boundary is exercised in update_smoke.py."""

import fcntl
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from test_board import SCRIPT

sys.path.insert(0, str(SCRIPT.parent))
import updater as u  # noqa: E402


class UpdateTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        market = self.root / "market"
        live = market / "plugins" / u.PLUGIN
        self.source = self.root / "source"
        self.remote = self.source / "plugins" / u.PLUGIN
        shutil.copytree(u.PACKAGE, live, ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copytree(live, self.remote)
        ctx = patch.multiple(
            u,
            MARKET=market,
            LIVE=live,
            PACKAGE=live,
            MARKER=market / "marker",
            STATE=market / "state.json",
            SOURCE=str(self.source),
        )
        ctx.start()
        self.addCleanup(ctx.stop)
        host = patch.object(u, "codex")
        self.codex = host.start()
        self.addCleanup(host.stop)
        u.MARKER.touch()
        u.save(dict(version=u.validate(live), enabled=True, digest=u.digest(live)))
        u.git(self.source, "init", "-b", "main")
        self.commit()

    def commit(self):
        u.git(self.source, "add", "-A")
        u.git(
            self.source,
            "-c",
            "user.name=Test",
            "-c",
            "user.email=dev@example.org",
            "commit",
            "-m",
            "Change",
        )
        return u.git(self.source, "rev-parse", "HEAD").decode().strip()

    def test_same_version_check_install_and_docs_only(self):
        (self.remote / "new.txt").write_text("next")
        (self.remote / "assets/board.svg").write_text("new logo")
        (u.LIVE / "obsolete.txt").write_text("old")
        u.save(dict(u.state(), digest=u.digest(u.LIVE)))
        (self.source / "install.sh").write_text("exit 1")
        first = self.commit()
        self.assertEqual(u.run("check")["result"], "available")
        self.assertFalse((u.LIVE / "new.txt").exists())
        self.codex.assert_not_called()
        self.assertEqual(u.run("apply")["revision"], first)
        self.assertEqual((u.LIVE / "new.txt").read_text(), "next")
        self.assertFalse((u.LIVE / "obsolete.txt").exists())
        self.assertFalse((u.MARKET / "install.sh").exists())
        self.codex.assert_called_once_with("add", u.SELECTOR)
        (self.source / "README.md").write_text("docs")
        tip = self.commit()
        current = u.run("apply")
        self.assertEqual(current["result"], "current")
        self.assertEqual(current["revision"], tip)
        self.assertEqual(self.codex.call_count, 1)
        with patch.object(u, "fetch") as fetch:
            u.run("check")
            fetch.assert_not_called()

    def test_isolated_git_keeps_only_the_selected_proxy(self):
        url = "https://github.com/example/plugin.git"
        proxy = b"http://127.0.0.1:1234"
        with (
            patch.object(u, "SOURCE", url),
            patch.object(u.subprocess, "run") as command,
        ):
            command.return_value = subprocess.CompletedProcess([], 0, stdout=proxy)
            u.git(self.root, "ls-remote", url, u.REF)
            query, remote = command.call_args_list
            self.assertEqual(query.args[0][-2:], ["http.proxy", url])
            env = remote.kwargs["env"]
            self.assertEqual(env["GIT_CONFIG_GLOBAL"], u.os.devnull)
            self.assertEqual(env["GIT_CONFIG_KEY_0"], "http.proxy")
            self.assertEqual(env["GIT_CONFIG_VALUE_0"], proxy.decode())
            self.assertNotIn(proxy.decode(), remote.args[0])

    def test_automatic_schedule_and_lock(self):
        with patch.object(u.subprocess, "Popen") as spawn:
            u.schedule()
            spawn.assert_called_once()
            self.assertEqual(spawn.call_args.args[0][-1], "auto")
            u.run("disable")
            u.schedule()
            u.run("auto")
            spawn.assert_called_once()
        u.run("enable")
        with (u.MARKET / ".update.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            with self.assertRaisesRegex(ValueError, "正在更新"):
                u.run("apply")
        u.run("auto")
        with patch.object(u, "git") as g:
            u.run("auto")
            g.assert_not_called()
        with patch.object(u.time, "time", return_value=u.state()["attempt"] + 86401):
            self.assertTrue(u.due(u.state()))

    def test_network_and_registration_failures_preserve_old_files(self):
        original = u.digest(u.LIVE)
        with patch.object(u, "SOURCE", str(self.root / "missing")):
            with self.assertRaises(ValueError):
                u.run("auto")
        self.assertEqual(u.state()["result"], "failed")
        (self.remote / "new.txt").write_text("v2")
        self.commit()
        self.codex.side_effect = [subprocess.CalledProcessError(1, "codex"), None]
        with self.assertRaises(ValueError):
            u.run("apply")
        self.assertEqual(u.digest(u.LIVE), original)
        self.assertEqual(self.codex.call_count, 2)
        self.assertNotIn("revision", u.state())
        self.assertTrue(u.state()["enabled"])

    def test_reject_unsafe_or_invalid_packages_and_local_edits(self):
        original = u.digest(u.LIVE)
        link = self.remote / "shortcut"
        link.symlink_to("plugin.json")
        self.commit()
        with self.assertRaises(ValueError):
            u.run("apply")
        link.unlink()
        (self.remote / u.SCRIPTS / "board.py").write_text("bad syntax")
        self.commit()
        with self.assertRaises(ValueError):
            u.run("apply")
        self.assertEqual(u.digest(u.LIVE), original)
        (u.LIVE / "notes.txt").write_text("mine")
        with self.assertRaisesRegex(ValueError, "本地修改"):
            u.run("apply")
        self.assertEqual((u.LIVE / "notes.txt").read_text(), "mine")
        self.codex.assert_not_called()

    def test_no_downgrade_or_changed_remote(self):
        with self.assertRaises(u.OlderVersion):
            u.validate(u.LIVE, "1000.0.0")
        with self.assertRaisesRegex(ValueError, "远端已变化"):
            u.fetch(self.root, self.root / "stage", "0" * 40)
        self.codex.assert_not_called()
