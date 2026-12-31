# Changelog

All notable changes to `media` are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and
[Calendar Versioning](https://calver.org/).

## [Unreleased]

### Fixed

- The local launcher, guides and compliance profile use the same unittest
  discovery command as CI. Discovery now includes the required documentation
  and manuscript configuration checks.
- Align `codemeta.json`, `CITATION.cff` and the README license statement with
  the MIT `LICENSE`.

## [2026.12.29] (planned)

### Changed

- Adopt calendar versions for development and preserve earlier release identifiers.

## [0.1.0] - 2026-12-26

### Added

- Docxology public-repository standard surfaces: `docs/`, `docs/manuscript/`,
  `docs/api/`, `docs/guides/`, verification notes, citation metadata, tests/CI
  baseline, and version alignment.
