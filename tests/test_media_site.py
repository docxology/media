import hashlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import media_site as ms


class MediaTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.root = self.base / "source"
        self.site = self.base / "site"
        self.index = self.base / "index.html"
        self.index.write_bytes(b"index")
        (self.root / "data").mkdir(parents=True)
        self.pdf = self.file("papers/old/old.pdf", b"%PDF")
        self.small = self.file("papers/old/full_text.md", b"small")
        self.large = self.file("papers/another one/full_text.md", b"x" * (ms.MIRROR_LIMIT + 1))
        self.fresh = self.file("papers/new/full_text.md", b"new")
        self.legacy = [self.small["path"], self.large["path"]]
        self.plane = {"files": [self.pdf], "text_files": [], "base_url": ms.ORIGIN}
        self.doc = {"media_plane": self.plane,
                    "included_files": [self.small, self.large, self.fresh]}
        self.seen = []

    def file(self, name, content):
        f = self.root / name
        f.parent.mkdir(exist_ok=True, parents=True)
        f.write_bytes(content)
        return {"path": name, "bytes": len(content), "sha256": hashlib.sha256(content).hexdigest()}

    def build(self, verify=None):
        (self.root / "data/pages-artifact-manifest.json").write_text(json.dumps(self.doc))
        return ms.assemble(self.root, self.site, self.index, self.legacy, verify or self.seen.append)

    def test_compatibility_and_new_paths(self):
        self.file("papers/old/withdrawn.pdf", b"archive")
        report = self.build()
        self.assertCountEqual(self.seen, [self.small, self.large])
        self.assertEqual((self.site / self.small["path"]).read_bytes(), b"small")
        self.assertFalse((self.site / self.fresh["path"]).exists())
        self.assertFalse((self.site / "papers/old/withdrawn.pdf").exists())
        content = (self.site / self.large["path"]).read_bytes()
        self.assertIn(b"https://danielarifriedman.com/papers/another%20one/full_text.md", content)
        self.assertIn(self.large["sha256"].encode(), content)
        self.assertEqual(hashlib.sha256(content).hexdigest(), report["media_plane"]["text_files"][1]["sha256"])

    def test_limit_includes_shell_before_network_or_copy(self):
        self.plane["text_files"] = self.doc["included_files"]
        self.doc["included_files"] = []
        exact = self.index.stat().st_size + sum(
            row["bytes"] for row in self.plane["files"] + self.plane["text_files"]
        )
        with patch.object(ms, "LIMIT", exact - 1), self.assertRaisesRegex(ValueError, "ceiling"):
            self.build()
        self.assertFalse(self.site.exists())
        self.assertFalse(self.seen)
        with patch.object(ms, "LIMIT", exact):
            self.assertEqual(self.build()["compatibility"]["bytes"], exact)

    def test_headroom_and_near_ceiling_warning(self):
        self.plane["text_files"] = self.doc["included_files"]
        self.doc["included_files"] = []
        self.legacy = [self.small["path"]]
        size = self.index.stat().st_size + sum(
            row["bytes"] for row in self.plane["files"] + self.plane["text_files"]
        )
        quiet_limit = int(size / ms.WARN_FRACTION) + 100
        with patch.object(ms, "LIMIT", quiet_limit):
            report = self.build()["compatibility"]
        self.assertEqual(report["headroom"], quiet_limit - size)
        self.assertEqual(
            report["warning_threshold"], int(quiet_limit * ms.WARN_FRACTION)
        )
        self.assertEqual(report["warnings"], [])

        warn_limit = max(size, int(size / ms.WARN_FRACTION) - 1)
        self.site = self.base / "warn-site"
        with patch.object(ms, "LIMIT", warn_limit), patch(
            "sys.stderr", new_callable=io.StringIO
        ) as stderr:
            report = self.build()["compatibility"]
        self.assertEqual(report["headroom"], warn_limit - size)
        self.assertTrue(report["warnings"])
        self.assertIn("within", report["warnings"][0])
        self.assertIn("WARNING", stderr.getvalue())

    def test_live_digest_and_destination(self):
        expected = ms.text_url(self.small["path"])

        class Response(io.BytesIO):
            status = 200

            def geturl(self):
                return self.url

        def response(body, url=expected):
            result = Response(body)
            result.url = url
            return result

        with patch.object(ms.time, "sleep"), patch.object(ms, "urlopen") as fetch:
            fetch.side_effect = [response(b"wrong"), response(b"small", "https://example.com"),
                                 response(b"small")]
            ms.verify_main(self.small)
            self.assertEqual(fetch.call_count, 3)
            fetch.side_effect = [response(b"wrong") for _ in range(3)]
            with self.assertRaisesRegex(ValueError, "not live"):
                ms.verify_main(self.small)

    def test_original_text_routing(self):
        self.plane["text_files"] = self.doc.pop("included_files")
        self.doc["included_files"] = []
        self.build()
        self.assertFalse(self.seen)
        self.assertEqual((self.site / self.large["path"]).stat().st_size, self.large["bytes"])

    def test_corrupt_source(self):
        (self.root / self.pdf["path"]).write_bytes(b"xxxx")
        with self.assertRaisesRegex(ValueError, "Hash mismatch"):
            self.build()

    def test_missing_text_declaration(self):
        self.doc["included_files"].pop()
        with self.assertRaisesRegex(ValueError, "inventory"):
            self.build()

    def test_duplicate(self):
        self.plane["files"].append(self.pdf)
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            self.build()

    def test_not_live(self):
        def fail(entry):
            raise ValueError("not live")
        with self.assertRaisesRegex(ValueError, "not live"):
            self.build(fail)
        self.assertFalse(self.site.exists())

    def test_exact_media_origin(self):
        self.plane["base_url"] = ms.ORIGIN + "/"
        with self.assertRaisesRegex(ValueError, "base_url"):
            self.build()

    def test_unsafe(self):
        for name in ("papers/../x.pdf", "/etc/test.pdf", "papers/a//x.pdf", "papers/a/x.pdf#y"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                ms.validate_name(name, "pdf")
