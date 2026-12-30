# Verification — media

Use Python 3.11 or newer from a clean checkout. Run `./run.sh` or invoke
the standard library test runner directly.

```bash
python3 -m unittest discover -s tests -v
```

| Surface | Verified by |
| --- | --- |
| Tests | `python3 -m unittest discover -s tests -v` |
| Manuscript sources | files listed in `docs/manuscript/config.yaml` exist, are non-empty, and contain no unresolved placeholders |
| Documentation | `docs/` pages and local links resolve |
| Versioning | check that `2026.12.29` is consistent across metadata files |

## Expected results

Tests pass and the repository satisfies the required checks of
`docs/repository-standard.md`. Record exact command output when changing
results, figures, or manuscript claims.
