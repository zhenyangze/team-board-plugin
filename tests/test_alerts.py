"""Local alert logic and a detached watcher against a disposable two-person Git board."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from test_board import SCRIPT

sys.path.insert(0, str(SCRIPT.parent))
import alerts  # noqa: E402
import settings  # noqa: E402


class AlertTests(unittest.TestCase):
    def test_quiet_and_categories(self):
        self.assertTrue(alerts.muted("22:00-08:30", "22:00"))
        self.assertTrue(alerts.muted("22:00-08:30", "07:00"))
        self.assertFalse(alerts.muted("22:00-08:30", "08:30"))
        self.assertTrue(alerts.muted("08:00-12:00", "10:00"))
        for changes in [
            {"quiet": "24:00-08:00"},
            {"quiet": "00:00-00:00"},
            {"types": []},
            {"desktop": "on"},
        ]:
            with self.assertRaises(ValueError):
                alerts.preferences({}, changes)
        for expected, props in [
            ("mention", dict(discussion="comment", mentions=["me"])),
            ("assignment", dict(assigned=True, owner="me")),
            ("comment", dict(discussion="comment")),
            ("update", dict(assigned=True, owner="other")),
        ]:
            self.assertEqual(
                alerts.category(dict(kind="note", **props), "me"), expected
            )

    def test_muted_messages_and_shared_cursor(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(settings, "HOME", Path(folder)),
        ):

            def collect(previous, types):
                return dict(count=1, id="new")

            def poll(tree):
                return alerts.scan("device", tree, collect, True, "en")

            self.assertNotIn("notice", poll(""))
            self.assertEqual(poll("one")["notice"]["id"], "new")
            self.assertNotIn("notice", poll("one"))
            with patch.object(alerts, "muted", return_value=True):
                self.assertNotIn("notice", poll("two"))
            self.assertNotIn("notice", poll("two"))
            alerts.configure("device", {"desktop": True})
            background = alerts.scan("device", "three", collect, False, "en")
            self.assertEqual(background["native"], (1, True, False, "en"))
            self.assertNotIn("notice", poll("three"))
            self.assertNotIn(
                "notice", alerts.scan("other", "three", collect, True, "en")
            )

    def test_native_commands_with_no_live_notifications(self):
        for platform, exe, command in [
            ("darwin", None, "osascript"),
            ("linux", None, "notify-send"),
            ("linux", "powershell.exe", "powershell.exe"),
        ]:
            with (
                patch.object(sys, "platform", platform),
                patch.object(alerts.shutil, "which", return_value=exe),
                patch.object(subprocess, "run") as run,
            ):
                alerts.native(17, True, False, "en")
                args = run.call_args.args[0]
                self.assertEqual(Path(args[0]).name, command)
                self.assertIn("17", " ".join(args))
                self.assertFalse(run.call_args.kwargs.get("shell"))
        with (
            patch.object(subprocess, "run", side_effect=OSError()),
            self.assertRaises(ValueError),
        ):
            alerts.native(1, True, False, "zh-CN")

    def test_watcher_pulls_without_browser_and_stops(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            repo = root / "remote.git"
            subprocess.run(["git", "init", "--bare", "-q", repo], check=True)

            def cli(user, *args):
                return json.loads(
                    subprocess.check_output(
                        [sys.executable, "-B", SCRIPT, *args],
                        env={**os.environ, "GIT_TEAM_BOARD_HOME": str(root / user)},
                    )
                )

            def wait(condition):
                for _ in range(100):
                    if condition():
                        return
                    time.sleep(0.1)
                self.fail("Timed out waiting for watcher")

            for name in ("one", "two"):
                cli(
                    name,
                    "configure",
                    "--url",
                    repo,
                    "--name",
                    name,
                    "--email",
                    name + "@test.org",
                )

            def message(text):
                return cli("one", "message", "--notify", "two@test.org", "--note", text)

            message("existing")
            cli("two", "pull")
            home = root / "two"
            key = settings.connection(json.loads((home / "settings.json").read_text()))
            self.assertFalse(cli("two", "alerts")["running"])
            runner = root / "watch.py"
            # Only replace the output adapter, and use shorter polling for the test.
            runner.write_text(f"""import sys,os
from pathlib import Path
sys.path.insert(0,{str(SCRIPT.parent)!r})
import alerts
alerts.INTERVAL=1
def fake(count,desktop,sound,lang):
    with Path("delivered").open("a") as f:
        print(count,desktop,sound,file=f)
alerts.native=fake
Path("started").open("a").write(str(os.getpid())+"\\n")
alerts.loop(sys.argv[1],int(sys.argv[2]))
""")
            output = home / "delivered"
            with (
                patch.object(alerts, "__file__", str(runner)),
                patch.object(settings, "HOME", home),
                patch.dict(os.environ, GIT_TEAM_BOARD_HOME=str(home)),
            ):
                try:
                    alerts.configure(key, {"background": True, "sound": True})
                    wait(lambda: "tree" in alerts.read(key))
                    self.assertTrue(alerts.worker(key, True))
                    self.assertTrue(cli("two", "alerts")["running"])
                    self.assertFalse(output.exists())
                    msg = message("a secret preview")
                    wait(output.exists)
                    self.assertEqual(output.read_text().strip(), "1 True True")
                    self.assertEqual(
                        cli("two", "inbox", "--cached", "--unread")[0]["id"], msg["id"]
                    )
                    self.assertNotIn("secret", alerts.path(key).read_text())
                    cli("two", "alerts", "--types", "assignment")
                    message("filtered")
                    wait(lambda: len(cli("two", "inbox", "--cached")) == 3)
                    self.assertEqual(output.read_text().splitlines(), ["1 True True"])
                    self.assertEqual(
                        len((home / "started").read_text().splitlines()), 1
                    )
                finally:
                    cli("two", "alerts", "--background", "off")
                    wait(lambda: not alerts.worker(key))
