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
    available_faces: Iterable[str],
    face_index: int | None = None,
    style: AssStyle | None = None,
    size: int | None = None,
    text: str = "",
    catalog: Catalog | None = None,
    target_profiles: TargetProfiles | None = None,
    renderer: RendererEvidence | None = None,
) -> Decision
```

Pass the original container bytes or path and the renderer-selected TTC/OTC index. Standalone faces default to index `0`. Set `style=AssStyle(family, bold, italic)` using ASS style fields `0` or `-1`. If `style` is omitted, the source observation in `RendererEvidence` supplies the authored variant. Supply the visible cue after removing ASS tags and structural separators. The locale is resolved against the six versioned repertoires. `available_faces` contains actual exact `sha256:member` target identities. Reuse a `Catalog.load(path)` or a `TargetProfiles` instance across requests. Obtain profiles from `catalog.target_profiles` or construct them once with `TargetProfiles.from_fonts(fonts)`.

- `preserve` retains the authored fields, with ratio `1` and the authored size when supplied.
- `replace` includes `target_family`, `target_face`, `style_bold`, `style_italic`, `inline_b`, `inline_i`, `ratio_milli`, `ratio` and `applied_size`. Use `inline_b` as the explicit numeric `\b` value and `inline_i` as the `0` or `1` `\i` argument. The applied size is `max(1, size * ratio_milli // 1000)`. With no size, the result gives the fixed ratio and leaves `applied_size` unset.
- `unresolved` retains authored fields. `reason` and `evidence` distinguish missing inputs, uncovered text, unsupported faces, stale profiles and unavailable renderer evidence. `evidence.proposal` can identify a predicted face and selector candidates for verification.

Apply the returned replacement fields while retaining authored ScaleX, ScaleY and spacing. Read the resulting cue for line breaks, clashes and readability. The API covers a static source style and a static replacement. Dynamic ASS state, synthetic source cuts, mixed-script shaping and other renderer configurations require separate evidence.

## Verify and apply a proposal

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

`Selection` carries `provider`, `mode`, `family`, `bold`, `italic`, `face`, `synthetic_bold`, `synthetic_italic`, `latin_text` and `fallback_free`. Source observations use style mode and the authored flags. Target observations carry exact unsynthesized selection, observed Latin letterforms and absence of glyph fallback. Style and inline observations use their respective ASS flag encodings. Each receipt applies only to its observed inventory, text and authored size. An omitted size requests ratio verification from the supplied observations. Re-observe the actual size before applying a ratio to a different cue.

## Inspect a face or collect raster evidence

`analyze_font(font, *, face_index=None, raster=None) -> FontAnalysis` accepts the same byte or path input. `faces` records exact geometry and native Unicode ranges by member index. `sha256` identifies the original container. Use `RasterRequest(family, bold, italic, text="", size=24, peers=())` for exact ASS raster measurement with the separately supplied pinned Docker renderer. `FontAnalysis.raster` contains identity, observed peers, PostScript name, pixel widths, heights, summed grayscale ink and frame hashes. `RasterProfile.selections(latin_text=...)` converts style and inline probes into observations after the caller reviews the rendered letterforms. Probe a source with native bridge text and a target with its literal translated text at the proposed applied size.

```sh
font-corpus-analyzer probe fonts/replacements/example.ttf --family 'Example' --size 24 --text 'Řekni mi.'
font-corpus-analyzer replay --replacements fonts/replacements
```

Repeat `--peer` for the relevant competing font files in a probe and `--replacements` to supply multiple replay inputs. Pass `--docker` to either command to select the Docker executable. Pass `--temp-dir` to `probe` to stage disposable copies under an existing directory. Python callers can set the same paths via the `docker` and `temp_dir` keyword fields of `RasterRequest`. `replay` checks the nine sealed Czech style and inline frame pairs. The [calibration reference](renderer-calibration.md) identifies the required environment. Catalog building and cache-miss fitting can run with precollected renderer observations.
