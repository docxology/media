"""Repository-standard sanity tests for media."""

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class RepositoryStandardTests(unittest.TestCase):
    def test_required_docs_exist(self) -> None:
        for rel in (
            "docs/README.md",
            "docs/repository-standard.md",
            "docs/documentation-index.md",
            "docs/verification.md",
            "docs/manuscript/config.yaml",
            "docs/manuscript/references.bib",
            "docs/api/README.md",
        ):
            with self.subTest(path=rel):
                self.assertTrue((ROOT / rel).is_file(), rel)

    def test_manuscript_sections_exist(self) -> None:
        text = (ROOT / "docs/manuscript/config.yaml").read_text(encoding="utf-8")
        self.assertIn("files:", text.splitlines())

    def test_local_checks_use_unittest_discovery(self) -> None:
        command = "python3 -m unittest discover -s tests -v"
        for rel in (
            "run.sh",
            "docs/verification.md",
            "docs/guides/getting-started.md",
            "compliance_profile.yaml",
        ):
            with self.subTest(path=rel):
                text = (ROOT / rel).read_text(encoding="utf-8")
                self.assertIn(command, text)
                self.assertNotIn("pytest", text)
