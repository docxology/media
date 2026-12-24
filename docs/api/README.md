# Paper media interfaces

| Boundary | Contract |
| --- | --- |
| Static media routes | Reserved PDFs and legacy text paths are served under [the media origin](https://docxology.github.io/media/). A legacy text response may be a Markdown pointer. Resolve the catalog's `full_text_url` for current text. |
| Source manifest | The catalog's [Pages manifest](https://github.com/docxology/docxology/blob/main/data/pages-artifact-manifest.json) declares the media origin, file lists, byte lengths, and SHA-256 digests. [The assembler](../../media_site.py) verifies those inputs before writing the Pages artifact. |
| Legacy routes | [The checked-in route list](../../legacy-text.json) fixes the set of compatibility paths. Assembly verifies their coverage, main-site availability for migrated text, and the deployment size budget. |
| Verification | [Route verification](../../propagate.py) checks propagation with bounded retries, and [site verification](../../verify_site.py) validates the deployed manifest and writes the receipt. [Artifact readiness](../../artifact_ready.py) checks the current run's named upload. The [Pages workflow](../../.github/workflows/pages.yml) owns deployment. |

These surfaces provide static responses and workflow inputs. The
[repository overview](../../README.md) documents build prerequisites and
operational side effects.
