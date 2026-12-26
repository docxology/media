# Testing

Tests live under `tests/` and run with:

```bash
python3 -m unittest discover -s tests -v
```

The push/pull-request CI workflow `.github/workflows/ci.yml` invokes the same
suite. Keep tests deterministic, offline, and based on real files or crafted
temporary fixtures.
