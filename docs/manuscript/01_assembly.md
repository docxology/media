# Content and compatibility

The builder reads the catalog's manifest, verifies its media origin and source
inventory, and checks source size and digest. It handles a fixed set of legacy
text paths. For a migrated path, it verifies that the matching text is live on
the main site before switching the compatibility route.

Small legacy texts are mirrored. Larger ones return a Markdown pointer including
the original size and digest. This keeps old reader links useful within the
artifact's byte budget. Automated consumers can resolve the full-text URL from
the catalog directly.

The complete artifact must fit in 992 MiB: the 1 GiB GitHub Pages limit minus
a 32 MiB safety margin. Assembly warns at 95% of that ceiling and records the
headroom in its compatibility report, so capacity can be freed before a
catalog increment fails the build.
