# docxology media plane

Static PDF media for the public catalog at <https://danielarifriedman.com/>.
The workflow deploys the `papers/**/*.pdf` files from the canonical
[`docxology/docxology`](https://github.com/docxology/docxology) repository to
`https://docxology.github.io/media/`; it does not duplicate the PDFs in this
repository. The main site keeps HTML, metadata, covers, and Scholar alias PDFs
and links paper PDFs here.

The deployment runs daily at 05:17 UTC, on manual dispatch, and on the
`papers-updated` repository-dispatch event. It sparse-checks out the PDFs plus
the source repository's `data/pages-artifact-manifest.json`, assembles only the
declared `media_plane.files` paths, and fails closed if the checkout and the
manifest disagree.

After deployment, the workflow verifies every declared entry against the live
site with bounded concurrency: exact path, HTTP 200, `application/pdf`, and a
content length equal to the manifest byte count. It also hashes one
deterministic sample (the smallest declared PDF) with SHA-256. A failure prints
the failed count and per-path reasons and retains
`media-verification-receipt.json` as a workflow artifact.
