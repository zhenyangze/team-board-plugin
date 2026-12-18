"""Use a stub credential helper. No secrets or host credential stores are accessed."""

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from test_board import SCRIPT

sys.path.insert(0, str(SCRIPT.parent))
import settings  # noqa: E402


class SettingsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        ctx = patch.multiple(
            settings, HOME=self.root, CONFIG=self.root / "settings.json"
        )
        ctx.start()
        self.addCleanup(ctx.stop)
        self.user = dict(branch="codex/team-board", name="lin", email="lin@example.org")

    def test_transport_formats(self):
        for url in (
            "https://host/team/board",
            "https://git@host:9443/team/board.git",
            "git@github.com:org/project.git",
            "work:mygroup/repo",
            "worker@work:/srv/git/repo.git",
            "ssh://user@host:2222/path/to/repo",
            "git+ssh://git@host:443/a/b",
            "ssh+git://work/~/team",
            "git@[::1]:board.git",
            "ssh://git@[::1]:2222/project",
            "git://host/team",
            "http://host:3000/repo",
            "file:///srv/git/project.git",
            "file://localhost/var/test.git",
            "/var/Team Board.git",
            "~/git/team.git",
            "https://host/中文/看板",
        ):
            with self.subTest(url=url):
                clean, auth = settings.split_credentials(url)
                self.assertIsNone(auth)
                self.assertTrue(settings.validate_url(clean))

    def test_refuse_unsafe_inputs(self):
        for url in (
            "ext::helper command",
            "-o:repo",
            "repo",
            "https://u:p%0Akey@host/team",
            "https://u:p@host/repo?token=unsafe",
            "http://u:p@host/repo",
            "ssh://git:p@host/repo",
            "file://u:p@host/repo",
            "https://host:bad/team",
            "https://host/a%00b",
        ):
            with self.subTest(url=url), self.assertRaises(ValueError):
                clean, _ = settings.split_credentials(url)
                settings.validate_url(clean)

    def test_https_route_sanitized_and_scoped(self):
        clean = "https://cnb.cool:443/owner/team/board"
        raw = "https://cnb:FAKE%3A%40token@cnb.cool:443/owner/team/board"
        runner = settings.run
        requests = []

        def fake(*args, **kwargs):
            self.assertNotIn("FAKE", str(args))
            if args[0].startswith("credential-"):
                requests.append(kwargs["data"])
                return b""
            return runner(*args, **kwargs)

        with patch.object(settings, "run", side_effect=fake):
            result = settings.save(dict(self.user, url=f"[{raw}]({raw}) "))
        self.assertEqual(result["url"], clean)
        self.assertEqual(result, json.loads(settings.CONFIG.read_text()))
        self.assertEqual(
            requests,
            [
                b"protocol=https\nhost=cnb.cool:443\npath=owner/team/board\nusername=cnb\npassword=FAKE:@token\n\n"
            ],
        )
        for path in self.root.rglob("*"):
            if path.is_file():
                self.assertNotIn(b"FAKE", path.read_bytes())

    def test_upgrade_keeps_existing_cache_on_rename(self):
        profile = dict(self.user, url="git@host:a/b")
        key = hashlib.sha256(json.dumps(profile, sort_keys=True).encode()).hexdigest()[
            :24
        ]
        cache = self.root / (key + ".git")
        settings.run("init", "--bare", str(cache))
        settings.CONFIG.write_text(json.dumps(profile))
        self.assertEqual(settings.prepare(settings.load()), cache)
        renamed = settings.save(dict(profile, name="新名字"))
        self.assertEqual(settings.directory(renamed), cache)
        self.assertEqual(settings.connection(renamed), key)
        for field, value in [
            ("email", "a@test.org"),
            ("url", "git@host:x/y"),
            ("branch", "test"),
        ]:
            self.assertNotEqual(
                settings.connection(dict(renamed, **{field: value})), key
            )

    def test_credential_error_preserves_settings(self):
        previous = settings.save(dict(self.user, url="git@host:a/b"))
        with (
            patch.object(settings, "prepare", return_value=self.root),
            patch.object(settings, "run", side_effect=ValueError("FAKE")),
        ):
            with self.assertRaises(ValueError) as exc:
                settings.save(dict(self.user, url="https://cnb:FAKE@host/a/b"))
        self.assertNotIn("FAKE", str(exc.exception))
        self.assertEqual(settings.load(), previous)


if __name__ == "__main__":
    unittest.main()
