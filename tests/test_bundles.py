"""Historical uploads, portable ZIP entries and task-local decisions."""

import sys
import unittest
import zipfile
from unittest.mock import patch

from test_board import SCRIPT

sys.path.insert(0, str(SCRIPT.parent))
import bundles  # noqa: E402


class BundleTest(unittest.TestCase):
    def test_old_uploads_and_delivery_compare_by_original_name(self):
        a, b, c = "a" * 16, "b" * 16, "c" * 16
        history = [
            {"id": a, "attachments": [a, c]},
            {"id": c, "discussion": "comment", "attachments": [c]},
            {"id": b, "delivery": {"attachments": [b]}},
        ]
        resources = [
            dict(id=a, name="index.html", sha256="x"),
            dict(id=b, name="bbbbbbbb-index.html", sha256="y"),
            dict(id=c, name="styles.css"),
        ]
        versions = bundles.batches(history, resources)
        self.assertEqual([v["id"] for v in versions], [a, b])
        self.assertEqual(
            versions[1]["files"], [dict(id=b, path="index.html", change="changed")]
        )
        self.assertEqual(versions[1]["removed"], ["styles.css"])
        ctx = dict(
            project={"id": "p"}, batches=versions, task={"baseline": a}, revision="rev"
        )
        with patch.object(bundles.library, "download", return_value=b"content"):
            with bundles.archive(
                ctx, [dict(r, project="p") for r in resources], "latest", None
            ) as stream:
                with zipfile.ZipFile(stream) as z:
                    self.assertEqual(z.namelist(), ["index.html"])
            with self.assertRaises(ValueError):
                bundles.archive(
                    ctx, [dict(r, project="other") for r in resources], b, None
                )

    def test_unsafe_or_ambiguous_zip_entries(self):
        for name in (
            "",
            "..",
            "a/../../root",
            "a/./b",
            "/abs",
            r"c:\root",
            "a/.git/config",
            "a/CON",
            "file\x00bad",
        ):
            with self.subTest(name=name), self.assertRaises(ValueError):
                bundles.path_for(name)
        rows = [dict(id="a", project="p"), dict(id="b", project="p")]
        with patch.object(bundles.library, "download", return_value=b"content"):
            for path in ("INDEX.HTML", "index.html/sub"):
                ctx = dict(
                    project={"id": "p"},
                    revision="rev",
                    batches=[
                        dict(
                            id="v",
                            files=[
                                dict(id="a", path="index.html"),
                                dict(id="b", path=path),
                            ],
                        )
                    ],
                )
                with self.assertRaises(ValueError):
                    bundles.archive(ctx, rows, "v", None)

    def test_divergent_approvals_do_not_silently_pick_a_winner(self):
        a = dict(owner="dev", baseline="a", adopted="a")
        b = dict(a, baseline="b")
        self.assertEqual(bundles.fold(dict(owner="dev"), [a, b]), {"adopted": "a"})
        self.assertEqual(bundles.fold(dict(owner="peer"), [a]), {"baseline": "a"})
