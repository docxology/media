import copy
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

import verify_site as vs

PAGE_URL = "https://docxology.github.io/media"


def entry(path, body, kind):
    return {
        "path": path,
        "bytes": len(body),
        "sha256": hashlib.sha256(body).hexdigest(),
        "kind": kind,
    }


class FakeResponse:
    def __init__(self, status=200, headers=None, body=b""):
        self.status = status
        self.headers = headers or {}
        self.body = body
        self.offset = 0

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self, size=-1):
        end = None if size is None or size < 0 else self.offset + size
        chunk = self.body[self.offset:end]
        self.offset += len(chunk)
        return chunk


def make_document():
    return {
        "media_plane": {
            "base_url": PAGE_URL,
            "files": [entry("papers/alpha/paper.pdf", b"%PDF", "pdf")],
            "text_files": [entry("papers/alpha/full_text.md", b"text", "text")],
        },
        "compatibility": {"bytes": 10, "ceiling": 100},
        "generated_at": "2026-12-23T00:00:00Z",
        "source_commit_at_generation": "abc123",
    }


class VerifySiteTests(unittest.TestCase):
    def test_validate_manifest_accepts_valid_document(self):
        entries = vs.validate_manifest(make_document(), PAGE_URL)
        self.assertEqual(
            [item["path"] for item in entries],
            ["papers/alpha/paper.pdf", "papers/alpha/full_text.md"],
        )
        self.assertEqual([item["kind"] for item in entries], ["pdf", "text"])

    def test_validate_manifest_rejects_drift_and_bad_values(self):
        cases = []
        document = make_document()
        document["media_plane"]["base_url"] = PAGE_URL + "/"
        cases.append(("trailing slash origin", document))
        document = make_document()
        document["media_plane"]["base_url"] = "http://docxology.github.io/media"
        cases.append(("insecure origin", document))
        document = make_document()
        document["media_plane"]["files"][0]["path"] = "papers/paper.pdf"
        cases.append(("shallow pdf", document))
        document = make_document()
        document["media_plane"]["text_files"][0]["path"] = "papers/alpha/notes.md"
        cases.append(("wrong text name", document))
        document = make_document()
        document["media_plane"]["text_files"][0]["path"] = (
            "papers/alpha/nested/full_text.md"
        )
        cases.append(("nested text path", document))
        document = make_document()
        document["media_plane"]["text_files"][0]["path"] = (
            "papers/alpha/full_text.md\n"
        )
        cases.append(("newline path", document))
        document = make_document()
        document["media_plane"]["files"].append(
            dict(document["media_plane"]["files"][0])
        )
        cases.append(("duplicate path", document))
        document = make_document()
        document["media_plane"]["files"][0]["bytes"] = 0
        cases.append(("zero bytes", document))
        document = make_document()
        document["media_plane"]["files"][0]["bytes"] = True
        cases.append(("boolean bytes", document))
        document = make_document()
        document["media_plane"]["files"][0]["sha256"] = "0" * 63
        cases.append(("short digest", document))
        document = make_document()
        document["media_plane"]["files"] = []
        cases.append(("empty file list", document))
        document = make_document()
        del document["media_plane"]
        cases.append(("missing media plane", document))
        document = make_document()
        del document["compatibility"]
        cases.append(("missing compatibility", document))
        document = make_document()
        document["compatibility"] = []
        cases.append(("invalid compatibility", document))
        for label, candidate in cases:
            with self.subTest(label=label), self.assertRaises(ValueError):
                vs.validate_manifest(candidate, PAGE_URL)

    def test_header_reason(self):
        pdf = {"kind": "pdf", "bytes": 4}
        text = {"kind": "text", "bytes": 4}
        self.assertIsNone(
            vs.header_reason(
                {"content-type": "application/pdf", "content-length": "4"}, pdf
            )
        )
        self.assertIsNone(
            vs.header_reason(
                {"content-type": "text/markdown; charset=utf-8", "content-length": "4"},
                text,
            )
        )
        self.assertEqual(
            vs.header_reason({"content-type": "text/plain", "content-length": "4"}, pdf),
            "content-type text/plain (expected application/pdf)",
        )
        self.assertEqual(
            vs.header_reason({"content-length": "4"}, pdf),
            "content-type <missing> (expected application/pdf)",
        )
        self.assertEqual(
            vs.header_reason({"content-type": "application/pdf"}, pdf),
            "content-length missing",
        )
        self.assertEqual(
            vs.header_reason(
                {"content-type": "application/pdf", "content-length": "x"}, pdf
            ),
            "content-length 'x' is not a byte count",
        )
        self.assertEqual(
            vs.header_reason(
                {"content-type": "application/pdf", "content-length": "5"}, pdf
            ),
            "content-length 5 (manifest 4)",
        )

    def test_check_route_success_url_and_retries(self):
        pdf = entry("papers/a/paper.pdf", b"%PDF", "pdf")
        headers = {"Content-Type": "application/pdf", "Content-Length": "4"}
        calls = []

        def fake_request(url, method, *, timeout):
            calls.append((url, method, timeout))
            return FakeResponse(200, headers)

        with patch.object(vs, "request", side_effect=fake_request):
            self.assertIsNone(vs.check_route(pdf, page_url=PAGE_URL, timeout=7))
        self.assertEqual(
            calls, [(PAGE_URL + "/papers/a/paper.pdf", "HEAD", 7)]
        )

        calls.clear()
        sleeps = []

        def retry_request(url, method, *, timeout):
            calls.append(method)
            if len(calls) == 1:
                raise HTTPError(url, 503, "unavailable", {}, None)
            return FakeResponse(200, headers)

        with patch.object(vs, "request", side_effect=retry_request):
            self.assertIsNone(
                vs.check_route(
                    pdf, page_url=PAGE_URL, attempts=3, sleep=sleeps.append
                )
            )
        self.assertEqual(sleeps, [1])

        sleeps = []

        def fail(url, method, *, timeout):
            raise HTTPError(url, 404, "missing", {}, None)

        with patch.object(vs, "request", side_effect=fail):
            reason = vs.check_route(
                pdf, page_url=PAGE_URL, attempts=3, sleep=sleeps.append
            )
        self.assertEqual(reason, "HTTP 404")
        self.assertEqual(sleeps, [1, 2])

    def test_check_route_deadline_caps_attempts(self):
        pdf = entry("papers/a/paper.pdf", b"%PDF", "pdf")
        now = [0.0]
        calls = []

        def clock():
            return now[0]

        def sleep(delay):
            now[0] += delay

        def fail(url, method, *, timeout):
            calls.append(now[0])
            now[0] += 3
            raise HTTPError(url, 503, "unavailable", {}, None)

        with patch.object(vs, "request", side_effect=fail):
            reason = vs.check_route(
                pdf,
                page_url=PAGE_URL,
                attempts=5,
                sleep=sleep,
                clock=clock,
                deadline=5,
            )
        self.assertEqual(reason, "verification deadline reached")
        self.assertEqual(len(calls), 2)

    def test_hash_sample_success_and_failures(self):
        body = b"# text"
        text = entry("papers/a/full_text.md", body, "text")
        headers = {
            "Content-Type": "text/markdown; charset=utf-8",
            "Content-Length": str(len(body)),
        }
        with patch.object(
            vs, "request", return_value=FakeResponse(200, headers, body)
        ):
            result = vs.hash_sample(text, page_url=PAGE_URL)
        self.assertEqual(
            result,
            {
                "ok": True,
                "path": text["path"],
                "bytes": len(body),
                "sha256": text["sha256"],
            },
        )

        with patch.object(
            vs, "request", return_value=FakeResponse(200, headers, b"# texX")
        ):
            result = vs.hash_sample(text, page_url=PAGE_URL, attempts=1)
        self.assertFalse(result["ok"])
        self.assertIn("sha256", result["reason"])

        with patch.object(
            vs, "request", return_value=FakeResponse(200, headers, b"short")
        ):
            result = vs.hash_sample(text, page_url=PAGE_URL, attempts=1)
        self.assertEqual(result["reason"], "downloaded 5 bytes (manifest 6)")

        bad_headers = {
            "Content-Type": "application/pdf",
            "Content-Length": str(len(body)),
        }
        with patch.object(
            vs, "request", return_value=FakeResponse(200, bad_headers, body)
        ):
            result = vs.hash_sample(text, page_url=PAGE_URL, attempts=1)
        self.assertIn("expected text/markdown or text/plain", result["reason"])

    def test_hash_sample_retries_and_deadline(self):
        body = b"# text"
        text = entry("papers/a/full_text.md", body, "text")
        headers = {
            "Content-Type": "text/markdown; charset=utf-8",
            "Content-Length": str(len(body)),
        }
        calls = []

        def retry_request(url, method, *, timeout):
            calls.append(method)
            if len(calls) == 1:
                raise HTTPError(url, 404, "missing", {}, None)
            return FakeResponse(200, headers, body)

        sleeps = []
        with patch.object(vs, "request", side_effect=retry_request):
            result = vs.hash_sample(
                text, page_url=PAGE_URL, attempts=3, sleep=sleeps.append
            )
        self.assertTrue(result["ok"])
        self.assertEqual(sleeps, [1])

        now = [0.0]

        def clock():
            return now[0]

        def fail(url, method, *, timeout):
            now[0] += 3
            raise HTTPError(url, 503, "unavailable", {}, None)

        with patch.object(vs, "request", side_effect=fail):
            result = vs.hash_sample(
                text,
                page_url=PAGE_URL,
                attempts=5,
                sleep=lambda delay: now.__setitem__(0, now[0] + delay),
                clock=clock,
                deadline=5,
            )
        self.assertEqual(result["reason"], "verification deadline reached")

    def test_run_routes_orders_entries_and_passes_deadline(self):
        entries = [
            entry("papers/b/full_text.md", b"bb", "text"),
            entry("papers/a/full_text.md", b"a", "text"),
        ]
        seen = []

        def check(entry, **kwargs):
            seen.append(kwargs)
            return None

        def sample_hash(entry, **kwargs):
            return {
                "ok": True,
                "path": entry["path"],
                "bytes": entry["bytes"],
                "sha256": entry["sha256"],
            }

        ordered, (failures, sample, rounds) = vs.run_routes(
            entries,
            PAGE_URL,
            workers=1,
            check=check,
            sample_hash=sample_hash,
            clock=lambda: 0,
        )
        self.assertEqual(
            [item["path"] for item in ordered],
            ["papers/a/full_text.md", "papers/b/full_text.md"],
        )
        self.assertTrue(seen)
        self.assertTrue(all("deadline" in kwargs for kwargs in seen))
        self.assertEqual(failures, {})
        self.assertEqual(rounds, [2])
        self.assertTrue(sample["ok"])

    def test_receipt_contents(self):
        document = make_document()
        entries = vs.validate_manifest(document, PAGE_URL)
        failures = {"papers/alpha/paper.pdf": "HTTP 404"}
        receipt = vs.verification_receipt(
            document,
            PAGE_URL,
            "deployed-manifest.json",
            entries,
            failures,
            {
                "ok": False,
                "path": "papers/alpha/full_text.md",
                "reason": "sha256 mismatch",
            },
            [2, 1],
            source_sha="abc123",
            artifact_id=51,
            verified_at="2026-12-23T00:00:00Z",
        )
        self.assertEqual(receipt["schema_version"], "1.0")
        self.assertFalse(receipt["ok"])
        self.assertEqual(receipt["verified_at"], "2026-12-23T00:00:00Z")
        self.assertEqual(receipt["page_url"], PAGE_URL)
        self.assertEqual(receipt["manifest"], "deployed-manifest.json")
        self.assertEqual(receipt["manifest_generated_at"], "2026-12-23T00:00:00Z")
        self.assertEqual(receipt["source_commit_at_generation"], "abc123")
        self.assertEqual(receipt["source_sha"], "abc123")
        self.assertEqual(receipt["artifact_id"], 51)
        self.assertEqual(receipt["compatibility"], {"bytes": 10, "ceiling": 100})
        self.assertEqual(receipt["declared"], 2)
        self.assertEqual(receipt["declared_pdfs"], 1)
        self.assertEqual(receipt["declared_text_files"], 1)
        self.assertEqual(receipt["checked"], 2)
        self.assertEqual(receipt["passed"], 1)
        self.assertEqual(receipt["failed"], 1)
        self.assertEqual(
            receipt["failures"],
            [{"path": "papers/alpha/paper.pdf", "reason": "HTTP 404"}],
        )
        self.assertEqual(receipt["route_checks_per_round"], [2, 1])
        self.assertEqual(receipt["text_hashes_attempted"], 1)

    def test_write_receipt_and_manifest_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            receipt_path = Path(tmp) / "nested" / "receipt.json"
            receipt = vs.manifest_error_receipt(
                PAGE_URL,
                "manifest.json",
                ValueError("bad"),
                verified_at="2026-12-23T00:00:00Z",
            )
            vs.write_receipt(receipt_path, receipt)
            raw = receipt_path.read_text(encoding="utf-8")
            self.assertTrue(raw.endswith("\n"))
            loaded = json.loads(raw)
        self.assertEqual(loaded["error"], "ValueError: bad")
        self.assertFalse(loaded["ok"])
        self.assertEqual(loaded["page_url"], PAGE_URL)
        self.assertEqual(loaded["manifest"], "manifest.json")

    def test_main_fails_before_network_and_writes_receipt(self):
        with tempfile.TemporaryDirectory() as tmp:
            manifest = Path(tmp) / "deployed-manifest.json"
            receipt = Path(tmp) / "receipt.json"
            manifest.write_text(json.dumps(make_document()), encoding="utf-8")
            base = {
                "PAGE_URL": PAGE_URL,
                "MANIFEST_PATH": str(manifest),
                "RECEIPT_PATH": str(receipt),
                "SOURCE_SHA": "abc123",
                "UPLOADED_ARTIFACT_ID": "51",
            }
            cases = [
                ("missing page url", {**base, "PAGE_URL": ""}, "PAGE_URL"),
                ("missing source sha", {**base, "SOURCE_SHA": ""}, "SOURCE_SHA"),
                (
                    "missing artifact id",
                    {**base, "UPLOADED_ARTIFACT_ID": ""},
                    "UPLOADED_ARTIFACT_ID",
                ),
                (
                    "non numeric artifact id",
                    {**base, "UPLOADED_ARTIFACT_ID": "abc"},
                    "UPLOADED_ARTIFACT_ID",
                ),
            ]
            for label, environ, expected in cases:
                with self.subTest(label=label):
                    receipt.unlink(missing_ok=True)
                    with patch.object(
                        vs, "run_routes", side_effect=AssertionError("network")
                    ):
                        self.assertEqual(vs.main(environ), 1)
                    loaded = json.loads(receipt.read_text(encoding="utf-8"))
                    self.assertFalse(loaded["ok"])
                    self.assertIn(expected, loaded["error"])

            document = make_document()
            del document["compatibility"]
            manifest.write_text(json.dumps(document), encoding="utf-8")
            receipt.unlink(missing_ok=True)
            with patch.object(
                vs, "run_routes", side_effect=AssertionError("network")
            ):
                self.assertEqual(vs.main(base), 1)
            loaded = json.loads(receipt.read_text(encoding="utf-8"))
            self.assertFalse(loaded["ok"])
            self.assertIn("compatibility", loaded["error"])

    def test_main_success_writes_receipt(self):
        with tempfile.TemporaryDirectory() as tmp:
            manifest = Path(tmp) / "deployed-manifest.json"
            receipt = Path(tmp) / "receipt.json"
            manifest.write_text(json.dumps(make_document()), encoding="utf-8")
            environ = {
                "PAGE_URL": PAGE_URL,
                "MANIFEST_PATH": str(manifest),
                "RECEIPT_PATH": str(receipt),
                "SOURCE_SHA": "abc123",
                "UPLOADED_ARTIFACT_ID": "51",
                "VERIFY_CONCURRENCY": "2",
                "VERIFY_ATTEMPTS": "1",
                "VERIFY_TIMEOUT_SECONDS": "5",
            }
            entries = vs.validate_manifest(make_document(), PAGE_URL)
            with patch.object(
                vs, "run_routes", return_value=(entries, ({}, None, [2]))
            ) as run:
                self.assertEqual(vs.main(environ), 0)
            run.assert_called_once()
            loaded = json.loads(receipt.read_text(encoding="utf-8"))
            self.assertTrue(loaded["ok"])
            self.assertEqual(loaded["source_sha"], "abc123")
            self.assertEqual(loaded["artifact_id"], 51)
            self.assertEqual(
                loaded["compatibility"], {"bytes": 10, "ceiling": 100}
            )

    def test_validate_manifest_does_not_mutate_document(self):
        document = copy.deepcopy(make_document())
        vs.validate_manifest(document, PAGE_URL)
        self.assertEqual(document, make_document())
