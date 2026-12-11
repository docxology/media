# docxology media plane

Static media for the public catalog at <https://danielarifriedman.com/>.
The workflow deploys the paper PDFs (`papers/**/*.pdf`) and their source full
text (`papers/<folder>/full_text.md`) from the canonical
[`docxology/docxology`](https://github.com/docxology/docxology) repository to
`https://docxology.github.io/media/`; it does not duplicate the PDF or text
bytes in this repository. The main site keeps HTML, metadata, covers, and
Scholar alias PDFs and links paper PDFs and full text here.

The deployment runs daily at 05:17 UTC, on manual dispatch, and on the
`papers-updated` repository-dispatch event. It sparse-checks out both file
sets plus the source repository's `data/pages-artifact-manifest.json`,
assembles only the declared `media_plane.files` (PDFs) and
`media_plane.text_files` (`full_text.md`) paths, and fails closed if the
checkout and the manifest disagree, reporting missing, size-mismatched,
duplicate, and undeclared entries with counts.

After deployment, the workflow verifies every declared entry against the live
site with bounded concurrency: exact path, HTTP 200, an exact content length
equal to the manifest byte count, and a content type match (`application/pdf`
for PDFs; `text/markdown` or `text/plain` for text files). It also hashes one
deterministic sample (the smallest declared file across both lists) with
SHA-256. A failure prints the failed count and per-path reasons and retains
`media-verification-receipt.json` as a workflow artifact.
