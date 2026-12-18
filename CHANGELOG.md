# Release notes

## 0.1.0 — proposed

- Generate a local schema 4 decision cache and reuse its target profiles for single-face analysis. The engine covers six static Latin ASS repertoires and binds replacements to exact renderer observations.
- Build with explicit, repeatable source and replacement paths and user-selected output and checkpoint locations. Inspect exact face metrics with `probe` and verify the sealed Czech renderer receipts with `replay`.
- Pin FontTools 4.69.1 for TrueType faces with empty format 2 `post` name arrays. Rebuild decision caches generated with the previous pin. The schema remains 4 and multilingual analysis checkpoints use version 3.
- The public test matrix uses generated fonts on Windows and Linux with CPython 3.12–3.14. The private corpus and exact renderer are separately qualified. See the [qualification record](docs/development/qualification.md).
- The source and wheel include the AGPL-3.0-only license and the Unicode notice. Build caches, generated catalogs, font files and the renderer image remain local.
