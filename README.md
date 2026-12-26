# Docxology paper media

See the [documentation index](docs/README.md) for the interface reference and technical companion.

The [catalog](https://danielarifriedman.com/) owns the original files and
[Pages manifest](https://github.com/docxology/docxology/blob/main/data/pages-artifact-manifest.json).
This site hosts reserved PDFs at their published paths under
https://docxology.github.io/media/. New local PDF paths and current text are
served directly by the catalog. Historical source files stay in Git.

## Capacity and old bookmarks

The assembly checks the length and SHA-256 of each source. The complete
artifact including index and compatibility files must fit in **992 MiB**
(1,040,187,392 bytes): the [1 GiB Pages limit](https://docs.github.com/en/pages/getting-started-with-github-pages/github-pages-limits)
(1,073,741,824 bytes) minus a deliberate 32 MiB safety margin for Pages
service overhead and small future files. An oversized or incomplete build
stops before upload with the current size, overage, and options for freeing
space. Assembly warns when the projected artifact reaches 95% of the ceiling,
and the receipt records the ceiling, artifact bytes, headroom, and any
warning, so space can be freed before the next catalog increment. Free space
by moving a large reserved PDF out of the catalog's `media_plane.files` list
or by converting more legacy text mirrors to pointers. Keep the catalog's
`budget.safety_ceiling_bytes` in step with this ceiling.

[Legacy text routes](legacy-text.json) are the fixed set from
[the last shared deployment](https://github.com/docxology/docxology/blob/a2955626ebdcf9fb3c45cf3c6a4162592128bebd/data/pages-artifact-manifest.json).
Before migrating a path the build fetches its full text from the live main
site and checks the source hash. Texts up to 256 KiB remain mirrored here.
Larger paths return a Markdown link with the original size and digest.
These links require a reader to follow them. Automated clients should resolve
the catalog's full_text_url against https://danielarifriedman.com/ directly.
New texts do not expand the compatibility set.

## Install and run locally

No third-party packages are required; Python 3.11 or newer is the only
prerequisite. Run the test suite with `python3 -m unittest discover -s tests -v`. To build the
site locally, place the source checkout at `source/` and run
`python3 media_site.py` from this directory with no existing `_site/`. The
build checks live text routes.

## Deploy and verify

The deployment runs at 05:17 UTC, on papers-updated, or on manual dispatch.
For a migration, deploy the main site first, then dispatch this workflow
with its exact source_ref. A failed main-site hash check leaves the existing
media deployment in place.

The workflow checks HTTP status, MIME type and length at each deployed path,
then hashes all text files and the smallest file. The
media-verification-receipt.json artifact records the results and byte budget.

### Upload readiness and retries

Each run attempt gets a distinct Pages artifact name. Before requesting a
deployment, the workflow checks the current run's artifact list for that name,
the upload ID, and the workflow commit. Empty listings, zero length, network
errors and transient HTTP failures get bounded retries. An expired, ambiguous
or mismatched upload stops the job. A short delay allows the separate Pages
artifact service to catch up. The job never repeats a deployment request.

The deployment action allows up to 10 minutes inside a 30-minute step. Route checks
make up to five attempts per round. A cached length or digest can survive
those attempts after a successful deployment. The verifier retries stale
responses and 404s at their original URLs after 10, 30, 60, 120, 180 and
210 seconds. This covers a ten-minute cache lifetime. A verified GET body
supersedes a stale HEAD response. The verifier stops starting new rounds and
attempts after 15 minutes, within the 20-minute step. The receipt
records the number of routes checked in each round. A persistent mismatch
fails verification. No retry uploads files or starts another deployment.

Check the run, attempt, upload ID and saved receipt before rerunning a job.
If the upload never appeared or Pages timed out, verify the current
deployment first.

## License

Released under the Apache-2.0 License (see [LICENSE](LICENSE)).

## Citation

Cite this repository using [CITATION.cff](CITATION.cff).
