# Python API and CLI

Install the base package for Python calls. Install the `cli` extra to generate deterministic gzip with the pinned encoder. The Python matching path and the installed CLI use the same pinned FontTools dependency.

```sh
font-corpus-analyzer build --sources ./fonts/sources --replacements ./fonts/replacements --output ./font-decision-cache.json.gz --cache-dir ./.font-cache
```

All four paths are required and relative paths resolve from the caller's working directory. Repeat `--sources` or `--replacements` to add inputs. Specify separate directory trees, or explicitly list an individual font file in both roles. The output parent must exist. The generator creates the selected cache directory and writes temporary files next to their destinations for atomic replacement. The reusable `update_catalog.py` accepts the same inputs and writes schema 3 by default. Pass `--runtime-cache` for schema 4. `--historical-v1` selects the archived lookup recipe.

PowerShell callers can use `run.ps1 -Sources ./fonts/sources -Replacements ./fonts/replacements -OutputPath ./font-decision-cache.json.gz -CacheDir ./.font-cache`. Set `-Python` to the interpreter with the development dependencies installed.

## Request and result

```python
decide(
    font: bytes | str | Path | None,
    locale: str,
    *,
    available_faces: Iterable[str] | None = None,
    face_index: int | None = None,
    style: AssStyle | None = None,
    size: float | None = None,
    text: str | None = None,
    catalog: Catalog | None = None,
    target_profiles: TargetProfiles | None = None,
    renderer: RendererEvidence | None = None,
) -> Decision
```

For a font-level decision, pass the original bytes or path and a language such as `"cs-CZ"`. Pass the exact member index for TTC/OTC input. Standalone faces default to index `0`. Reuse `Catalog.load(path)` across requests. A catalog with only target profiles also supports matching. Pass `target_profiles=TargetProfiles.from_fonts(fonts)` to use an independently prepared inventory. A current catalog reuses cached decisions for known faces. An uncached face is analyzed from its bytes against current target profiles.

Set `style=AssStyle(family, bold, italic, weight=None)` to supply authored context. Bold and Italic use ASS style flags `0` or `-1`. If known, `weight` supplies the exact numeric source weight from 1 through 1000. The source bytes and member define the intrinsic cut. The library checks the supplied family alias, slant and exact numeric weight against it. A font-level Bold request requires an intrinsic weight of at least 600. A historical pair can additionally bind the authored Bold flag. The style fields alone cannot identify the original face or establish how a renderer resolved its selectors.

Omit `available_faces` to consider all configured target profiles. Supply exact `sha256:member` identities to restrict that inventory, or an empty iterable to exclude all replacements. The matcher uses only configured profiles that have the required native mappings and applicable geometry or an exact historical pair. The catalog is an intended inventory. Renderer availability and selection are separate observations.

- `preserve` retains the authored fields, with ratio `1` and the authored size when supplied. Font-level preservation requires all native required characters, including digits and common punctuation. Missing preferred characters are advisory. A known exact pictogram face stays unresolved even when its scalar map covers the repertoire.
- `replace` includes `target_family`, `target_face`, `style_bold`, `style_italic`, `inline_b`, `inline_i`, `ratio_milli`, `ratio` and `applied_size`. The ordinary result has `evidence.confidence == "predicted"` and contains the exact intended face. The predicted ASS style flags come from the match; `inline_b` carries the exact numeric weight for `\b`, and `inline_i` is the `0` or `1` argument for `\i`. For positive, finite integer or fractional input, the applied size is `max(1, floor(size * ratio_milli / 1000))`. Float input uses its decimal spelling. With no size, use the fixed ratio and expect `applied_size=None`.
- `unresolved` leaves the authored fields in place. `reason` and `evidence` distinguish missing source bytes, unknown native coverage, unsupported locales or faces, incompatible style evidence, stale profiles and an empty or unsuitable target selection.

Retain authored ScaleX, ScaleY and spacing. Review readability and layout at the actual size. The API covers static faces and native scalar mappings. Dynamic ASS state, synthetic cuts and mixed-script shaping require separate evidence.

## Optional cue and renderer qualification

Pass explicit `text` (including `""`) or `renderer` to use the cue-specific verification path. Use actual visible text with ASS tags and structural separators removed. This path retains the earlier cue semantics. It preserves a natively covered cue when the only required repertoire gaps are support characters. If the source covers the required repertoire but misses literal characters, it returns an unresolved cue. Target candidates must cover both the required repertoire and the literal cue. A replacement without applicable renderer observations stays unresolved and exposes its prediction as `evidence.proposal`.

```python
from font_corpus_analyzer import AssStyle, Catalog, RendererEvidence, decide

catalog = Catalog.load("font-decision-cache.json.gz")
request = dict(
    available_faces=available,  # Exact identities observed in this renderer
    style=AssStyle("Original Family", 0, 0),
    face_index=0,
    size=36,
    text="Řekni mi, až budeš u dveří.",
    catalog=catalog,
)
pending = decide("original.ttf", "cs-CZ", **request)
if pending.evidence.proposal is not None:
    # Observe the authored source and the candidate's style and numeric inline
    # selectors with the actual competitors and localized cue loaded.
    observed = RendererEvidence(
        provider=renderer_image_id,
        canvas=(960, 540),
        source=source_selection,
        targets=(style_selection, inline_selection),
        available_faces=frozenset(available),
        text=request["text"],
        size=request["size"],
    )
    decision = decide("original.ttf", "cs-CZ", **request, renderer=observed)
```

`Selection` carries `provider`, `mode`, `family`, `bold`, `italic`, `face`, `synthetic_bold`, `synthetic_italic`, `latin_text` and `fallback_free`. Source observations use style mode and the authored flags. Target observations carry exact unsynthesized selection, observed Latin letterforms and absence of glyph fallback. Style and inline observations use their respective ASS flag encodings. A successful check has `evidence.confidence == "renderer_verified"` for the supplied cue, renderer, inventory and authored size. An omitted size requests ratio verification and leaves the applied size unset. Historical dispositions report the recorded decision. The historical-context flag describes matching fixture peers and representative size.

## Inspect a face or collect raster evidence

`analyze_font(font, *, face_index=None, raster=None) -> FontAnalysis` accepts the same byte or path input. `faces` records exact geometry and native Unicode ranges by member index. `sha256` identifies the original container. Use `RasterRequest(family, bold, italic, text="", size=24, peers=())` for exact ASS raster measurement with the separately supplied pinned Docker renderer. `FontAnalysis.raster` contains identity, observed peers, PostScript name, pixel widths, heights, summed grayscale ink and frame hashes. `RasterProfile.selections(latin_text=...)` converts style and inline probes into observations after the caller reviews the rendered letterforms. Probe a source with native bridge text and a target with its literal translated text at the proposed applied size.

```sh
font-corpus-analyzer probe fonts/replacements/example.ttf --family 'Example' --size 24 --text 'Řekni mi.'
font-corpus-analyzer replay --replacements fonts/replacements
```

Repeat `--peer` for the relevant competing font files in a probe and `--replacements` to supply multiple replay inputs. Pass `--docker` to either command to select the Docker executable. Pass `--temp-dir` to `probe` to stage disposable copies under an existing directory. Python callers can set the same paths via the `docker` and `temp_dir` keyword fields of `RasterRequest`. `replay` checks the nine sealed Czech style and inline frame pairs. The [calibration reference](renderer-calibration.md) identifies the required environment. Catalog building and cache-miss fitting can run with precollected renderer observations.
