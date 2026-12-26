import io
import json
import os
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

import artifact_ready as ready


def listing(**changes):
    item = {
        "name": "github-pages-100-2",
        "id": 51,
        "size_in_bytes": 123,
        "expired": False,
        "workflow_run": {"id": 100, "head_sha": "abc"},
    }
    item.update(changes)
    return {"total_count": 1, "artifacts": [item]}


EMPTY = {"total_count": 0, "artifacts": []}


class ArtifactReadyTests(unittest.TestCase):
    def run_poll(self, *events):
        pending = iter(events)
        self.delays = []

        def fetch(run, name):
            self.assertEqual((run, name), (100, "github-pages-100-2"))
            event = next(pending)
            if isinstance(event, Exception):
                raise event
            return event

        return ready.wait_for_upload(
            100, 2, "abc", 51, fetch=fetch, sleep=self.delays.append
        )

    def test_waits_for_visibility_positive_size_and_settling(self):
        self.run_poll(EMPTY, listing(size_in_bytes=0), listing())
        self.assertEqual(self.delays, [5, 2, 4, 6])

    def test_outage_is_bounded(self):
        with self.assertRaisesRegex(TimeoutError, "not listed"):
            self.run_poll(*([EMPTY] * 6))
        self.assertEqual(self.delays, [5, 2, 4, 8, 15, 20])

    def test_transient_only(self):
        def error(status):
            return HTTPError("https://api.github.com/", status, "error", {}, None)

        self.run_poll(error(429), TimeoutError(), error(503), listing())
        with self.assertRaises(HTTPError):
            self.run_poll(error(403))
        self.assertEqual(self.delays, [5])

    def test_rejects_unrelated_expired_and_duplicate_artifacts(self):
        duplicates = listing()
        duplicates["total_count"] = 2
        duplicates["artifacts"] *= 2
        for bad in (
            listing(name="github-pages-100-1"),
            listing(id=52),
            listing(workflow_run={"id": 200, "head_sha": "abc"}),
            listing(workflow_run={"id": 100, "head_sha": "old"}),
            listing(expired=True),
            duplicates,
            dict(EMPTY, total_count=2),
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.run_poll(bad, listing())

    def test_scoped_request(self):
        env = {"GITHUB_REPOSITORY": "docxology/media", "GH_TOKEN": "example"}
        with patch.dict(os.environ, env), patch.object(ready, "urlopen") as http:
            http.return_value = io.BytesIO(json.dumps(listing()).encode())
            self.assertEqual(ready.list_uploads(100, "github-pages-100-2"), listing())
            request = http.call_args.args[0]
            self.assertEqual(
                request.full_url,
                "https://api.github.com/repos/docxology/media/"
                "actions/runs/100/artifacts?name=github-pages-100-2",
            )
            self.assertEqual(http.call_args.kwargs["timeout"], 10)
