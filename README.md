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

Analysis checkpoints reuse exact font bytes across runs. Changes to FontTools or the analyzer select new checkpoints. Changes to the target inventory invalidate ranking. Rebuild a decision cache generated with FontTools 4.65.0 before using it with this release. A successful build replaces the output atomically and keeps existing bytes and modification time when the result is identical. Empty input directories are allowed. An empty source tree builds target profiles for later single-face analysis. The output and checkpoints retain empty `.lock` files for coordination.

## Use the Python API

```python
from font_corpus_analyzer import Catalog, analyze_font, decide

source = "./fonts/sources/original.ttf"
print(analyze_font(source).sha256)
catalog = Catalog.load("./font-decision-cache.json.gz")
decision = decide(
    source, "cs-CZ", text="Řekni mi.", size=36, available_faces=(), catalog=catalog
)
print(decision.status, decision.reason)
```

The example supplies no observed replacement faces. For an actual replacement, supply the renderer's exact `sha256:member` inventory and `RendererEvidence` for the authored source and the candidate's style and numeric inline requests. Use `probe` to measure an exact static face and `replay` to verify the sealed Czech receipts. Both need Docker running in Linux container mode with the exact renderer image already installed. See the [API and CLI reference](docs/development/api.md) and [renderer setup](docs/development/renderer-calibration.md).

Coverage describes native scalar mappings. Shaping, synthetic styles, variable or color replacement cuts, cue reflow and readability can require separate evidence or manual review. Preserve authored ScaleX, ScaleY and spacing when applying a replacement.

The project is licensed [AGPL-3.0-only](LICENSE) and includes a [Unicode notice](CLDR-LICENSE.txt). See the [research findings](docs/development/research-findings.md), [qualification](docs/development/qualification.md), [publication inventory](docs/publication.md) and [release notes](CHANGELOG.md).
