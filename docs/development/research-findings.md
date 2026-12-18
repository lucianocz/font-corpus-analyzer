# Research findings

## Compact Latin catalog

The schema 3 corpus has 3,752 source faces and 166 replacement faces. Its 2,092 fixed pairs and 2,124 native Unicode range tables occupy 2,512,376 gzip bytes and 8,835,310 decoded bytes. The ranked schema 2 comparison held 216,653 ranking rows, 1,992 coverage tables, 4,348,134 gzip bytes and 12,503,476 decoded bytes. Gzip shrank by 42.2% while the Unicode evidence expanded. Replay used the same font-input membership.

| Locale | Preserve | Replace proposals | Unresolved | Compatible rankable targets |
| --- | ---: | ---: | ---: | ---: |
| cs | 1,397 | 2,001 | 354 | 113 |
| sk | 1,380 | 2,020 | 352 | 113 |
| pl | 1,430 | 1,971 | 351 | 113 |
| de | 3,011 | 450 | 291 | 148 |
| hu | 1,474 | 1,931 | 347 | 113 |
| en | 3,326 | 161 | 265 | 150 |

The 8,534 replacement decisions count source/repertoire combinations. English proposals all have support-character gaps. An available authored source still preserves its covered literal cue when those characters are unused. The counts omit actual cue text and renderer availability.

### Czech evidence recovery

| Prior reason | Faces | Actual evidence and disposition |
| --- | ---: | --- |
| Inconclusive native cmap | 299 | 238 recovered with exact native scalar-set agreement in the pinned FreeType renderer. Forty-five preserve Czech, 178 have a replacement proposal and 15 retain profile or fit blockers. |
| Missing Latin bridges | 189 | 133 lack the ASCII bridge letters, six have incomplete letters and 50 lack at least one bridge support character such as a digit, period or space. Existing bridge scoring and the covered-cue support-gap rule still apply. |
| Missing outline evidence | 58 | Thirty-five CID faces inherited a standard matrix and 11 used rounded standard scale. All 46 recovered faces have a Czech proposal. Independently measured native FreeType bounds and advances for H, n, o, x and W agree to within 0.12 design units. One explicit CID matrix, one unreadable glyf outline path and ten zero-advance or unusable ink cases remain unresolved. |
| Profiled without a suitable candidate | 37 | All 37 remain unresolved under the existing width, body, stem and variant evidence guards, including with the recovered target inventory. |
| Indeterminate pitch | 28 | Twenty-two sampled as fixed with proportional metadata and six sampled as proportional with fixed metadata. These disagreements remain unresolved for Czech. |
| Implausible bridge advance | 6 | Outlier advance exceeds the normalized source metric bound. |
| Unusable ASS Win height | 5 | Win metrics exceed the supported normalization range. |
| Observed non-text glyphs | 1 | The pictogram face remains outside Latin matching. |

The recovered cmaps include 129 standalone U+FFFF sentinel segments with unused offsets, 56 valid large format 4 tables and 53 valid large format 12 tables. The current reader validates table length and interior ranges and uses the same mapping for coverage and outline probes. Of the 61 still inconclusive, 12 have an ineligible or absent Unicode cmap. The 49 unreadable faces include 25 interior offset failures, 13 nonzero language fields on Unicode records, seven overlapping segment sequences, three unreadable glyph-name tables and one invalid subtable length. There is no cross-subtable rescue. [OpenType cmap specification](https://learn.microsoft.com/en-us/typography/opentype/spec/cmap) · [FreeType character mapping](https://freetype.org/freetype2/docs/reference/ft2-character_mapping.html)

### Size and fallback tradeoff

Across all six locales, compare the fixed pair with the first compatible schema 2 proposal using the previous size floor and historical eligibility. Measure median absolute outline ink width/advance drift and ink height drift per source/repertoire, then summarize across rows with evidence on both sides. Each pair uses its own integer applied size and the same three Latin bridges.

| Authored ASS | Comparable rows | Ranked median width | Fixed median width | Ranked median height | Fixed median height |
| --- | ---: | ---: | ---: | ---: | ---: |
| 24 | 7,164 | 1.76% | 1.71% | 8.08% | 8.11% |
| 36 | 7,553 | 1.48% | 1.46% | 8.46% | 8.45% |
| 48 | 7,553 | 1.40% | 1.38% | 8.46% | 8.49% |

At ASS 24, height p90 moved from 23.04% to 23.36%. At ASS 36 it was about 24.9% in both formats. At ASS 36 the largest per-row increase was 2.88 percentage points for width and 10.36 points for height. Compared with schema 2 at ASS 36, its own first pair changed for 780 of the compared replacement requests at ASS 24, 47 at 26 and nine at 28. At ASS 24 the new pair produced 1,300 outputs below ASS 20. The fixed pair's p90 deviation from its continuous scaled size was 7.24% at authored 14, 3.69% at 24 and 2.23% at 48. A ratio is fixed across all sizes.

The generation screen holds for all 8,525 ordinary proposals at the smallest comparison size. The nine bound Czech pairs carry their original evidence. At authored ASS 24, the fitted target-to-source lowercase body ratio ranged from 0.45 to 1.93, with a median of 0.96. In 603 decisions it fell outside 0.70 to 1.40. That spread and the small-size rounding residuals inform translator review.

With the fixed target withheld independently for each request at ASS 36, the ranked baseline could still offer an alternative in 7,406 of 8,534 fixed replacement decisions. The new reader returns unresolved. Among those decisions, 4,363 fixed targets lack U+2011 where the old list had a compatible option, and 1,709 lack U+2010 under the same test. These are one-character coverage probes in addition to the required repertoire. The tradeoff includes alternative glyph support and renderer availability, as well as geometry.

### Rendered controls

The pinned renderer exercised 24 source/style cases. Fourteen repeat the earlier cohort. Nine were drawn before rendering from new size, locale and recovered-source strata. One separately identifies the historical Headliner recipe. The final rerender retained all frozen source identities and cue texts. All resolved the single selected face in style and numeric inline probes. Each case used three Latin bridges at authored ASS 14, 18, 24, 36 and 48 and included localized small marks and a narrow cue. Measurements compare rendered ink extents. The ranked comparator uses its first compatible target at each of its allowed sizes.

| Authored ASS | Comparable bridges | Ranked median width | Fixed median width | Ranked median height | Fixed median height |
| --- | ---: | ---: | ---: | ---: | ---: |
| 24 | 60 | 2.40% | 2.30% | 7.14% | 8.89% |
| 36 | 63 | 2.03% | 1.90% | 9.09% | 9.09% |
| 48 | 63 | 1.85% | 1.86% | 9.30% | 9.30% |

Across 72 fixed bridges per size, at authored ASS 14 the median width and height drifts were 2.86% and 9.09%. At ASS 18 they were 2.95% and 9.09%. In the localized panels the smallest applied size was ASS 10 and narrow cues covered one to three apparent lines. Birmingham retained a 21.1% maximum width deviation and a changed small-cap design. Small English bars and Hungarian marks warrant cue-level review. The new Headliner Czech panel uses a current cue, with the original Latin bridges serving as geometry controls. Its pixels do not substitute for the bound historical Czech frame or establish matched original Czech fidelity.

## Why the rule changed

An earlier x-height-oriented size rule contracted some lettering too far. With the same Latin text at ASS 40, Lauren C. Brown rendered 371 × 37 px. Comic Sans MS at the earlier recommendation of 27.222 rendered 258 × 21 px, down 30.5% in width and 43.2% in height. Rendering at the authored size gave 380 × 31 px and added a line in the narrow dialogue. On 26 paired pilot bridges the earlier sizing had 21.7% median absolute width and 27.8% height drift. Authored size had 10.1% and 9.8%, with one added line break. A body-height proxy can screen tiny text. It cannot balance width, readable marks or letter weight by itself.

The horizontal-scale experiment improved some widths. Overlock → Calibri Bold Italic with 0.950× authored ScaleX reduced p90 width drift from 8.55% to 3.16% and removed a margin overrun. The independently graded small Czech sample was marginal with the correction and clear at authored ScaleX. The 0.85× ladder also visibly compressed the small Consolas letters, particularly with authored ScaleX 86. The seven-face frozen horizontal-scale qualification produced zero candidates that passed both numeric and blind checks. The integer rule retains authored ScaleX, ScaleY and spacing and accepts measurable width and layout residuals for manual correction.

## Paired rendered width

The same valid single-line bridges were used within each comparison. Percentages are median and p90 absolute drift.

| Comparison | Families / cues | Reference | Integer rule |
| --- | ---: | ---: | ---: |
| Historical width-first rule at fractional sizes | 4 / 35 | 1.27% / 3.55% | 0.99% / 2.84% |
| Historical width-first rule with integer floor | 4 / 35 | 2.77% / 6.05% | 0.99% / 2.84% |
| Earlier family choice at authored size | 6 / 52 | 12.80% / 32.19% | 1.94% / 9.71% |
| Integer rule family choice at authored size | 6 / 51 | 11.68% / 29.05% | 1.87% / 9.86% |
| Recovered families against own authored-size controls | 3 / 27 | 6.51% / 13.40% | 2.17% / 6.28% |

Across the common 35 bridges, median absolute measured stroke drift fell from 4.59% to 3.22%, and median absolute ink area per ink width drift fell from 6.72% to 5.60%. In the 52-cue comparison with the earlier authored-size family, median absolute stroke drift fell from 54.66% to 5.36%. These are raster proxies for weight. The recovered cohort’s median absolute height drift rose from 5.26% at authored size to 8.11% at selected size.

Astloch’s size-36 all-caps bridge narrowed 25.78%. Every tested Times New Roman size from 24 to 42 left at least one of the three size-36 bridges more than 16% off. Three original Czech dialogues and SweetLove exceeded the three-line fixture budget. Headliner’s Impact at ASS 19 had an 11 px lowercase x body and a 3.36 px stroke, which passed the numeric floor while missing the independent diacritic readability concern.

## Letterform and positioned signs

For Cooper Black at 36, the Hnx0 stroke measured 3.981 px. Georgia Bold at 35 measured 2.602 px, Cambria Bold at 42 measured 3.072 px and Arial Black at 42 measured 4.058 px. All three had small width errors on the shared strings. The serif choices retained letterform class, while Arial Black came closest in stroke. In the general-rule positioned pair, Arial Black at 41/34 overlapped by 36 pixels, up from seven in the previous rule. At 39/32 the same target removed contact and the first word was 6.7% narrower. Cooper Black remains a historical diagnostic. Bitstream Vera Sans Mono’s Czech pair likewise rose from 26 to 41 intersecting pixels.

Pixel-identical style and static inline samples require the exact face and weight selection. The controls preserved authored transforms in Arial, Georgia and Consolas. The retained measurements concern isolated, fixed-resolution cases. Cue wrapping, overlap and apparent weight depend on actual text, authored settings and the renderer.
