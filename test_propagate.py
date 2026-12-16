import unittest

from propagate import DELAYS, verify_routes


class PropagationTests(unittest.TestCase):
    def setUp(self):
        self.pdf = {"path": "paper.pdf", "bytes": 500000, "kind": "pdf"}
        self.small = {"path": "pointer.md", "bytes": 190, "kind": "text"}
        self.text = {"path": "full_text.md", "bytes": 127055, "kind": "text"}
        self.entries = [self.pdf, self.small, self.text]
        self.waits = []
        self.checked = []
        self.hashed = []

    def head(self, entry):
        self.checked.append(entry["path"])

    def digest(self, entry):
        self.hashed.append(entry["path"])
        return {"ok": True, "path": entry["path"]}

    def verify(self, head=None, digest=None):
        return verify_routes(
            self.entries, head or self.head, digest or self.digest, 2,
            sleep=self.waits.append, clock=lambda: sum(self.waits),
        )

    def test_current_media_needs_one_pass_and_hashes_each_text(self):
        failures, sample, rounds = self.verify()
        self.assertEqual((failures, rounds, self.waits), ({}, [3], []))
        self.assertTrue(sample["ok"])
        self.assertCountEqual(self.hashed, ["pointer.md", "full_text.md"])

    def test_stale_fourcast_length_rechecks_only_changed_url(self):
        def head(entry):
            self.head(entry)
            if entry == self.text and sum(self.waits) < 600:
                return "content-length 61637 (manifest 127055)"

        failures, _, rounds = self.verify(head=head)
        self.assertEqual(failures, {})
        self.assertEqual(rounds, [3] + [1] * len(DELAYS))
        self.assertGreater(sum(self.waits), 600)
        self.assertEqual(self.checked.count("paper.pdf"), 1)
        self.assertEqual(self.hashed.count("pointer.md"), 1)

    def test_equal_size_stale_text_still_requires_new_hash(self):
        def digest(entry):
            if entry == self.text and not self.waits:
                return {"ok": False, "reason": "sha256 old (manifest current)"}
            return self.digest(entry)

        failures, _, rounds = self.verify(digest=digest)
        self.assertEqual((failures, rounds), ({}, [3, 1]))

    def test_persistently_wrong_sample_and_other_errors_are_not_cleared(self):
        def head(entry):
            if entry == self.pdf:
                return "HTTP 403"

        def digest(entry):
            if entry == self.small:
                return {"ok": False, "reason": "sha256 wrong (manifest expected)"}
            return self.digest(entry)

        failures, sample, rounds = self.verify(head, digest)
        self.assertEqual(set(failures), {"pointer.md", "paper.pdf"})
        self.assertFalse(sample["ok"])
        self.assertEqual(rounds, [3] + [1] * len(DELAYS))
        self.assertLess(sum(self.waits), 900)

    def test_current_head_with_cached_get_404(self):
        def digest(entry):
            if entry == self.text and not self.waits:
                return {"ok": False, "reason": "HTTP 404"}
            return self.digest(entry)

        failures, _, rounds = self.verify(digest=digest)
        self.assertEqual((failures, rounds), ({}, [3, 1]))
        self.assertEqual(self.checked.count("full_text.md"), 2)
        self.assertEqual(self.checked.count("paper.pdf"), 1)

    def test_no_wait_past_retry_budget(self):
        times = iter([0, 899])
        failures, _, rounds = verify_routes(
            self.entries, lambda entry: "HTTP 404", self.digest, 1,
            sleep=self.waits.append, clock=lambda: next(times),
        )
        self.assertEqual((len(failures), rounds, self.waits), (3, [3], []))

    def test_pdf_only_still_hashes_smallest_pdf(self):
        self.entries = [self.pdf]
        failures, sample, _ = self.verify()
        self.assertFalse(failures)
        self.assertEqual(sample["path"], "paper.pdf")
        self.assertEqual(self.hashed, ["paper.pdf"])
