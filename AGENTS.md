# AGENTS.md — Paper media

Start with the [repository overview](README.md) and
[documentation index](docs/README.md).

- Keep the catalog as the source of truth for original files and current text.
- Preserve reserved PDF paths and the fixed [legacy text set](legacy-text.json).
  Check the manifest, route compatibility, and Pages artifact limits before
  changing deployment behavior.
- Run `python3 -m unittest` to verify local changes. Building the deployment
  artifact may check live main-site routes. Publishing is a workflow action.
