# Release notes

## 0.1.1 — candidate

- Match a single exact face against a language repertoire with a reusable catalog or target profiles. Font-level replacements carry predicted confidence. An optional exact target inventory limits matching.
- Accept positive fractional ASS sizes. Replacement sizing uses the fixed ratio and floors only the final scaled size. Preserve the authored size for compatible faces.
- Treat an exact recorded pictogram face as unresolved even when its native map covers the language repertoire.
- Keep cue-specific coverage checks, renderer verification, probes and historical receipts available. Verify the actual selectors using the existing evidence contract.
- Regenerate earlier schema 4 caches with 0.1.1. The schema, font dependency, ranker and native repertoires use their existing formats and policy.

## 0.1.0

- Generate a local schema 4 decision cache and reuse its target profiles for single-face analysis. The engine covers six static Latin ASS repertoires and binds replacements to exact renderer observations.
- Build with explicit, repeatable source and replacement paths and user-selected output and checkpoint locations. Inspect exact face metrics with `probe` and verify the sealed Czech renderer receipts with `replay`.
- Pin FontTools 4.69.1 for TrueType faces with empty format 2 `post` name arrays. Rebuild decision caches generated with the previous pin. The schema remains 4 and multilingual analysis checkpoints use version 3.
- The public test matrix uses generated fonts on Windows and Linux with CPython 3.12–3.14. The private corpus and exact renderer are separately qualified. See the [qualification record](docs/development/qualification.md).
- The source and wheel include the AGPL-3.0-only license and the Unicode notice. Build caches, generated catalogs, font files and the renderer image remain local.
