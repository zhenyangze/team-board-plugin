"""Portability checks with no dependency on the current profile or network."""

import hashlib
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from test_board import SCRIPT

sys.path.insert(0, str(SCRIPT.parent))
import delivery  # noqa: E402
import library  # noqa: E402


class PortableInputs(unittest.TestCase):
    def test_capture_before_network_or_lock(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict("os.environ", HOME=tmp):
            root = Path(tmp)
            original = root / "input.txt"
            original.write_text("frozen")
            folder = root / "secure"
            folder.mkdir()
            fields = delivery.capture_inputs(
                dict(
                    files=[Path("~/input.txt")],
                    note="Review ~/input.txt and ~/input.txt.bak",
                ),
                folder,
            )
            original.unlink()
            self.assertEqual(fields["files"][0].read_text(), "frozen")
            self.assertEqual(fields["note"], "Review input.txt and ~/input.txt.bak")

    def test_corrupt_and_legacy_content(self):
        rid = "0123456789abcdef"
        upload = dict(
            id=rid, kind="upload", name="spec", project="f" * 16, size=4, blob="b" * 40
        )

        def git(cmd, *args, **kwargs):
            if cmd in ("rev-parse", "hash-object"):
                return upload["blob"].encode()
            return b"4" if "-s" in args else b"spec"

        self.assertEqual(library.download("HEAD", [upload], rid, git), b"spec")
        upload["sha256"] = hashlib.sha256(b"xxxx").hexdigest()
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "output"
            with self.assertRaisesRegex(ValueError, "校验失败"):
                delivery.export("HEAD", [upload], [dict(upload)], target, "t", git)
            self.assertFalse(target.exists())
