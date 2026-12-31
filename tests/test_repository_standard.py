"""Repository-standard sanity tests for media."""

import json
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

    def test_license_metadata_matches_license_file(self) -> None:
        license_text = (ROOT / "LICENSE").read_text(encoding="utf-8")
        self.assertTrue(license_text.startswith("MIT License\n"))
        self.assertIn("Permission is hereby granted, free of charge", license_text)

        codemeta = json.loads((ROOT / "codemeta.json").read_text(encoding="utf-8"))
        self.assertEqual(codemeta["license"], "https://spdx.org/licenses/MIT")

        citation = (ROOT / "CITATION.cff").read_text(encoding="utf-8")
        citation_license = [
            line.partition(":")[2].strip().strip("\"'")
            for line in citation.splitlines()
            if line.startswith("license:")
        ]
        self.assertEqual(citation_license, ["MIT"])

        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        license_section = readme.split("## License", 1)[1].split("\n## ", 1)[0]
        self.assertIn("MIT License", license_section)
        self.assertNotIn("Apache", license_section)
