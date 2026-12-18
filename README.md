# Font Corpus Analyzer

Build a local decision cache for static Latin ASS subtitles, or evaluate an individual font in Python. Decisions use the original file’s SHA-256, collection member, native Unicode coverage and measured font geometry. The supported repertoires are Czech, Slovak, Polish, German, Hungarian and English.

## Install and build a catalog

Use CPython 3.12–3.14. The package pins FontTools 4.69.1. For API use alone, install `.` from a source checkout. The `cli` extra supplies the pinned deterministic gzip encoder for `build`. Place font files you have permission to use in the two example folders, or substitute your own paths.

Windows PowerShell

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install '.[cli]'
.\.venv\Scripts\font-corpus-analyzer.exe build `
  --sources ./fonts/sources --replacements ./fonts/replacements `
  --output ./font-decision-cache.json.gz --cache-dir ./.font-cache
```

Linux

```sh
python3 -m venv .venv
.venv/bin/python -m pip install '.[cli]'
.venv/bin/font-corpus-analyzer build \
  --sources ./fonts/sources --replacements ./fonts/replacements \
  --output ./font-decision-cache.json.gz --cache-dir ./.font-cache
```

Repeat either input option to add a TTF, OTF, TTC, OTC or WOFF file or search a directory recursively. Source and replacement trees must be separate. Put the output and cache outside both trees and create the output's parent directory first. Quote paths containing spaces. The generator reads original font files and never edits them.

Analysis checkpoints reuse exact font bytes across runs. Changes to FontTools or the analyzer select new checkpoints. Changes to the target inventory invalidate ranking. Rebuild earlier decision caches with 0.1.1 to get current cache and profile identities. A successful build replaces the output atomically and keeps existing bytes and modification time when the result is identical. Empty input directories are allowed. An empty source tree builds target profiles for later single-face analysis. The output and checkpoints retain empty `.lock` files for coordination.

## Use the Python API

```python
from font_corpus_analyzer import Catalog, decide

catalog = Catalog.load("./font-decision-cache.json.gz")
decision = decide("./fonts/sources/original.ttf", "cs-CZ", catalog=catalog, size=36.5)
print(decision.status, decision.reason, decision.evidence.confidence)
if decision.status == "replace":
    print(
        decision.target_family, decision.inline_b, decision.ratio, decision.applied_size
    )
```

Reuse the loaded catalog across requests. Pass a path or the original font bytes, and supply `face_index` for a collection. The result can preserve a natively compatible face, predict a replacement from the intended target inventory, or leave the request unresolved. Pass `available_faces` to constrain matching to specific `sha256:member` targets. The catalog describes intended targets. Installed availability and actual font selection depend on the renderer.

Optional cue and renderer qualification uses `RendererEvidence`. Use `probe` for raster diagnostics and `replay` to check the sealed Czech receipts. Those commands require the pinned Linux Docker image. See the [API and CLI reference](docs/development/api.md) and [renderer setup](docs/development/renderer-calibration.md).

Coverage describes native scalar mappings. Shaping, synthetic styles, variable or color replacement cuts, cue reflow and readability can require separate evidence or manual review. Preserve authored ScaleX, ScaleY and spacing when applying a replacement.

The project is licensed [AGPL-3.0-only](LICENSE) and includes a [Unicode notice](CLDR-LICENSE.txt). See the [research findings](docs/development/research-findings.md), [qualification](docs/development/qualification.md), [publication inventory](docs/publication.md) and [release notes](CHANGELOG.md).
