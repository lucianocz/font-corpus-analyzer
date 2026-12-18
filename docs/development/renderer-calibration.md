# Renderer calibration

The frozen raster evidence used Linux amd64 image `sha256:ebbe18b02b0100316253a6821949a78f863f834fc5edf98a87477c1a70ec2194`, Debian FFmpeg 5.1.9-0+deb12u1, libass 0.17.1, Fontconfig 2.14.1, HarfBuzz 6.0.0, FriBidi 1.0.8, and a 960 × 540 canvas. The outline measurements used exact FreeType memory faces with explicit Unicode cmap. Their Windows study used FreeType 2.13.2, freetype-py 2.5.1, grayscale outlines, disabled hinting/bitmaps and nominal advances. The pinned FFmpeg/libass path supplies the ASS evidence.

## Replay the released small-Czech probes

The following command works from PowerShell or a Linux shell with Docker pointing at a Linux engine, the exact renderer image already present, and the original audited target bytes in the selected directory. Supply the actual target directory if it differs.

```sh
font-corpus-analyzer replay --replacements ./fonts/replacements
```

The replay mounts the archived worker scripts and only the recorded peers for each target, read-only. It runs with no network, an isolated Fontconfig cache and an empty external font search path. It checks mounted payload hashes and Fontconfig members, then audits family, requested weight and slant, selected digest, index and PostScript for the style and inline samples. Fallback fails the probe. The archived and replayed small-Czech frame hashes must both agree. For example, Arial Black is selected at style weight 700 and explicit inline weight 900, with four other recorded competitors.

Catalog generation works independently of the renderer image. The image is a local prerequisite for the exact replay and the `probe` command. Set `--docker` if Docker is outside `PATH`. Use an accessible local Docker engine with bind-mount access to the project and input paths. `probe --temp-dir` selects an existing directory for short-lived font copies. The package uses the same bundled workers, isolated Fontconfig inventory and 960 × 540 canvas for both. The single-face analyzer can run these probes on the original bytes with explicitly supplied peers. It checks family, weight, slant, PostScript and collection index, then compares style and inline pixels and records grayscale width, height, ink sum and frame hashes. The probes cover the three Latin bridges at ASS 14, 18, 24, 36 and 48 plus a supplied cue. The caller observes whether these are Latin letterforms and verifies the actual track, renderer peers and glyph fallback.

A similar build, an OS font provider, a browser or different peers require their own qualification. The Linux probe used FreeType `2.12.1+dfsg-5+deb12u4`. Exact target bytes may be available only to operators with access to the original files. Complete study data and larger rendered regressions remain local.
