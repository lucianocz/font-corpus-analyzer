# Qualification

## Font-level runtime in the 0.1.1 candidate

The fast API projects the existing repertoire pairs and outline estimates into font-level decisions. Digit and support-punctuation gaps count as missing required coverage. The cue-specific support-gap exception keeps its narrower scope. Qualification compares the full corpus with the canonical generator, exercises target subsets and fractional sizes, and runs fixture and clean-wheel checks on Windows and Linux. A predicted result gives the intended exact member. Renderer observations and historical cue grades apply in their individual contexts.

## FontTools 4.69.1 qualification for 0.1.0

The owner approved `fonttools==4.69.1` for the standalone 0.1.0 candidate. Three TrueType faces have format 2 `post` tables with zero glyph names. The 4.65.0 reader raised `ValueError` while opening those tables. With 4.69.1 the mappings and outlines are readable. The dependency trial and the prior decision records stay sealed. [Upstream parser fix](https://github.com/fonttools/fonttools/pull/4274)

The read-only inventory comprises 3,842 paths, 3,768 distinct payloads, 3,752 source faces and 166 replacement faces. One explicit source file also participates in the replacement inventory. Comparing 22,512 source and repertoire decisions at eight size settings produced the same 18 changes at every setting. German and English gain six native preservation decisions. Czech, Slovak, Polish and Hungarian gain 12 replacement proposals. All 166 target profile bodies agree. Corpus totals are 12,024 preserve, 8,546 replacement proposals and 1,942 unresolved. Proposal counts describe the inventory and repertoire. The 0.1.0 replacement gate required evidence for the actual cue and available renderer faces.

FreeType 2.13.2 agreed with all 251 native scalars on each newly readable face. The 39 measured glyphs per face agreed on advances within 0.006 design units and on outline bounds within 0.421 design units. The pinned 960 × 540 libass renderer exercised native source bridges, the preservation controls and localized target cues. The panels use paired native bridges and localized target-only rasters. Review readability and layout in the actual translated track. No matching weights, ratios, size rules or historical dispositions changed.

On Windows CPython 3.14 and Linux CPython 3.12, fresh schema 4 generation produced identical compressed bytes. A warm build on each host reused 3,768 measurements and 2,079 rank entries and retained the existing output. Analysis checkpoints use multilingual cache version 3 and bind FontTools and host Unicode data. Ranking checkpoints inherit the analysis identity. The schema 4 digest binds the current parser through the profile identity. The catalog hash is `c751ae38217a1140dfd1ad00cbf66c8b18e10f62da69b0e24d9e94a3d17ed7dc`.

The dependency trial on Windows CPython 3.14 and Linux CPython 3.12 reproduced all 18 sealed frame hashes and the 16 Arial probe sample measurements and hashes under both parser versions. The 4.69.1 candidate also replayed the nine sealed Czech receipts. The 4.65.0 compact output reproduces the sealed FC-010R decisions. Historical measurements and readability dispositions retain their original scope.

Public CI uses generated test fonts on Windows and Linux with CPython 3.12, 3.13 and 3.14. A deterministic fixture checks the compact decision and target profile digests. A generated zero-name `post` table checks that native coverage and geometry survive and that the cache and fresh API agree. The distribution smoke test builds the source archive and wheel, audits both inventories, installs the wheel with `cli` in a fresh environment and runs the CLI and API from a different working directory. The private check requires the original bytes and the [pinned ASS renderer](renderer-calibration.md).

## Standalone Python library and CLI baseline on FontTools 4.65.0

Schema 4 embeds the same compact data as the FC-010R gzip (`f1b6124daff96c7ab4278939a56b45f004a653ee8ff9e8cec440e840173b2e8f`). Its 3,752 source faces, 166 target faces and six repertoires yield 12,018 preserve, 8,534 replacement proposals and 1,960 unresolved decisions. Through the runtime selection path, replay every source and repertoire using the freshly generated measurement and rank checkpoints. Exercise 24 exact source and locale cases at five authored sizes with fresh font-byte analysis against an empty source cache. The held-out check uses the archived selector observations and compares the full decisions, including integer applied sizes. Keep the 111-entry FC-010R review manifest separate (`421b4e2deabe6e62de556f6a96c2742794fd5908e91e7e225a263ab52efd35d1`).

The installed CLI and the Python analyzer produced identical calibrated Arial probe measurements. The pinned Linux renderer replayed all 18 historical style and inline frame hashes. New source and target probes for Asap and mikachan-lite produced matching cache and fresh decisions using the archived visual letterform observations. Wheel tests used isolated Windows CPython 3.14 and Linux CPython 3.12 environments. The package excludes the font binaries, derived catalogs and renderer image. The library adds no newly graded visual cohorts. Review actual cue layout and use current renderer observations when applying a replacement.

With 166 target profiles loaded and no source rows, the first Asap decision took a median of 179 ms on Windows and 300 ms on Linux across three new processes. Repeated unknown-face requests took 29 ms and 39 ms respectively. These measurements include source inspection and matching, with import, target profile loading and renderer probes timed separately. The Asap source and target probes took 1.44 seconds together on the pinned Docker renderer. These are local measurements for one cut and inventory.

## Owner disposition for the compact revision

The owner treats similarity among I, l and i alone as insufficient grounds for a readability rejection when context distinguishes the characters. The independent R2 and follow-up English marginal grades stay in the historical record. The disposition does not cover O/0 similarity, punctuation, diacritics, weight changes or reflow. English remains a coverage and renderer control without an independent visual pass.

The owner removed the predicted ASS 20 floor and the exact-size requirement for using the Headliner pair. The generator retains the previous body and stem evidence screen at the smallest representative fit size. The historical Impact ASS 19 decision still covers its original cue, source style, selector, canvas and peer conditions. Every current replacement requires native repertoire and actual cue coverage, exact unsynthesized renderer selection, and translator review of residual layout and readability. See the [fixed-pair research findings](research-findings.md).

## FC-010 ranked baseline

The baseline portable outline policy ranked the supplied replacement inventory independently of locale. Exact native coverage, compatibility and source availability determine which proposals surface. The nine bound Czech rules retain their own dispositions. A new recommendation is a prediction even when the runtime confirms its exact face and selectors.

On the FC-009 inventory of 3,752 source faces and 166 replacement faces, schema 2 retained 216,653 candidate pairs from 139 rankable targets. The full catalog is 4,348,134 gzip bytes and 12,503,476 decoded bytes. Coverage deduplicates to 1,992 range tables. The largest table records 60,446 scalars, and the most fragmented table has 5,246 ranges. The maximum source ranking has 89 targets. Candidates remain available through full-list filtering.

| Locale | Preserve | Replace proposals | Support-gap proposals within replace | Abstain | Native targets | Rankable native targets |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| cs | 1,352 | 1,777 | 5 | 623 | 109 | 104 |
| sk | 1,335 | 1,796 | 5 | 621 | 109 | 104 |
| pl | 1,384 | 1,746 | 6 | 622 | 109 | 104 |
| de | 2,851 | 383 | 55 | 518 | 147 | 137 |
| hu | 1,429 | 1,707 | 12 | 616 | 109 | 104 |
| en | 3,111 | 144 | 144 | 497 | 149 | 139 |

These repertoire counts assume the supplied exact replacement inventory and omit literal cue text, applied size and observed renderer behavior. Czech includes 1,768 predictions and nine exact fixture proposals. Support-gap proposals lack only the shared digits or punctuation. A covered literal cue with only that kind of repertoire gap keeps its authored font. The leading abstentions are 299 inconclusive cmaps and 189 faces with insufficient native Latin bridge characters. Other reasons include insufficient outline evidence, inconsistent pitch and unsuitable matches. Unobserved pictogram encodings can be present in raw proposal counts. The full catalog stores the precise reason counts. Targets with native German or English coverage can participate when they lack Czech coverage.

Windows CPython 3.14.4 and Linux x86-64 Docker CPython 3.12.16 generated identical schema 2 gzip bytes independently. Fresh builds used four analysis workers, and cache-warm scans included hashing all inputs, validation and compression. The baseline cached 3,768 analyses and 3,452 source ranking records, of which 3,082 contained candidates. Existing source rows stayed equal when adding a generated source. The historical FC-009 gzip reproduced byte-for-byte against SHA-256 `892d84036efceffe4235f6e2ede0e3c4d33c39f7516f9dbc29609d31292d0f9b`. The ranked catalog loaded in roughly half a second on Windows. A Czech lookup near maximum rank depth took approximately 2.5 ms, and indexed name lookup completed in under a microsecond in this environment.

## Held-out renderer comparison

The first pre-registered draw exposed a font with heart symbols mapped to ASCII letters. Treating those outlines as Latin letterforms yielded a 23.6% width error on one bridge and a four-line narrow sample. The original observation is retained with a [non-text face receipt](../../evidence/non-text-faces-v1.json). The exact face is now withheld from text ranking. Application of predictions also requires the caller to confirm that the actual source and target renders contain Latin text glyphs.

The second frozen draw reused eleven cases and sampled a new German regular cut by the original seeded rule. It excluded historical source families and cues. The draw included mono, italic, bold, regular and non-400/700 declared cuts. Each case paired nine new bridge renders across 24, 36 and 48 authored ASS sizes, with differing ScaleX, ScaleY and spacing, plus localized small-mark and narrow-dialogue cues. The scoped renderer logged exact payload, member and PostScript selection. Style and inline bridge pixels were identical for the selected variants. Every selected target was first among the compatible ranked faces for its draw.

| Comparator | Bridge pairs | Median absolute width drift | Median absolute ink per width drift |
| --- | ---: | ---: | ---: |
| Prediction at fitted integer size | 108 | 1.34% | 5.85% |
| Same predicted face at authored size | 108 | 7.81% | 12.64% |
| Lowest outline width-loss candidate at its fitted size | 108 | 1.39% | 17.93% |

Each measured locale's median width drift improved over the authored-size control. Three individual lines worsened, one Polish italic and two German italic. Birmingham → Segoe UI Semilight had a 16.9% median and a 20.2% largest bridge deviation, with the original small-cap design lost. The width-only control's largest deviation was 12.5%, and its Czech median was 1.20% against the fitted prediction's 1.54%. The renderer receipts identify the exact font selection. Independent visual inspection supplied the Latin-text observation.

The independent R2 review graded ten cases clear and two marginal. In the Hungarian bold sample, Tahoma Bold at ASS 18 crowded the double acute on capital `Ő`, with only two to three pixels distinguishing the double acute from the umlaut in the lower-case examples. In the English regular sample, Trebuchet MS Bold at ASS 19 distinguished `I` and `l` by a one-pixel tail. The R2 samples therefore failed the clear-marks requirement. The English draw lacked only `%` and Birmingham lacked only `!`. Those original small cues covered their actual text and exercise repertoire recognition, while the literal cue rule preserves those covered styles.

The follow-up applies the 20 ASS prediction floor at 540p and keeps the frozen R2 source identities. Its two punctuation-gap controls include the missing character explicitly, and new Hungarian bold and English regular controls use independently drawn sources and fresh cues. Check residual widths, wrapping, collisions and letterform changes in the actual track. Complex scripts, individual corpus faces, mixed ASS runs, full subtitle tracks and other providers need separate evidence.

| Follow-up comparator | Bridge pairs | Median absolute width drift | Median absolute ink per width drift |
| --- | ---: | ---: | ---: |
| Prediction after the size and literal-cue guards | 126 | 1.56% | 6.78% |
| Same predicted face at authored size | 126 | 7.74% | 12.24% |
| Lowest eligible outline width-loss candidate at its fitted size | 126 | 1.57% | 22.02% |

Both marginal R2 predictions selected Calibri at ASS 21 after the guard. The two fresh samples selected Segoe UI Semibold at ASS 24 for Hungarian and Impact at ASS 20 for English. The largest follow-up width deviation was 20.2%. The follow-up distinguishes rechecks on known sources from the newly drawn samples.

The independent follow-up graded all 12 Czech, Slovak, Polish, German and Hungarian samples clear, including the nine unchanged panels. Calibri Bold at ASS 21 kept the Hungarian double acute distinct in the follow-up with a small margin. The fresh Segoe UI Semibold Hungarian sample resolved all tested marks. Both optional English punctuation controls were marginal. Calibri at ASS 21 still made `I` and `l` hard to distinguish. In the fresh Impact panel, `I` and `l` rendered as identical bars, and `O` and `0` were close. Impact also carried 55–72% more ink per width than the original light display face on the bridge cues. The English controls support coverage and punctuation checks. Their visual readability remains unqualified.

As a separate non-tuning check, the new policy ranked the historical exact target first for two of the nine Czech receipts. The ranked baseline preferred the exact recipe when its original renderer and peer conditions applied.

## Sealed Czech studies and nine exact receipts

The frozen integer study registered nine held-out sources. Six had a proposal and passed numerical and identity checks. Five met the independent clear-readability criterion. Headliner No. 45 → Impact at applied ASS 19 was marginal in the small Czech panel, and three sources abstained before evaluation. The original decision remains withheld with zero lookup generated and a failed no-failed-emission gate. Its candidate manifest is `0f7b5b53e3dc0a52d85887518db29d582ac5bcf17150a9d14f10666be730b4da`.

The separate profile recovery supplied exact source profiles for the three original abstentions and reused the frozen ranking. An independent technical review verified the recovery and parent manifests. A separate blinded reviewer graded all nine recovery panels clear. This follow-up reused the original evaluation cues after freeze. Its manifest is `2ed7d48adb9b3d2582320ac9e66d2b3da9b61fa5a1b89a14bdbe70bc4438efce`.

The exact [receipt](../../evidence/qualified-faces-v1.json) retains the five clear frozen rows, the three clear recovery rows and one owner exception. The independent small-Czech grade for Headliner remains **marginal** because crowded carons made the `š` in `budeš` insecure. The owner accepted readability of that exact ASS 19 panel and found `s/š` distinguishable. The owner later reported visual similarity after inspecting a source image in a separate unhashed observation. The source lacks usable native glyphs for that small-Czech cue, so a matched source raster is unavailable.

| Exact source family | Selected target | Ratio | Evidence |
| --- | --- | ---: | --- |
| VT323 | Consolas Bold | 0.895 | Frozen clear |
| SimSun-ExtG | Courier New Regular | 0.970 | Frozen clear |
| Philosopher | Georgia Bold Italic | 0.895 | Frozen clear |
| Quantico | Segoe UI Bold | 0.935 | Frozen clear |
| Astloch | Times New Roman Regular | 0.805 | Frozen clear |
| ITC Stone Sans Std | Trebuchet MS Bold Italic | 0.915 | Recovery clear |
| Mahsuri Sans MT Std | Segoe UI Regular | 1.045 | Recovery clear |
| SweetLove | Arial Black | 1.085 | Recovery clear |
| Headliner No. 45 | Impact Regular | 0.830 | Owner accepted exact ASS 19 panel, independent small Czech marginal |

The original and recovery manifests and all 18 historical style/inline frames replayed unchanged. The owner accepted residual wrapping and overlap for manual correction within the exact historical scope.
