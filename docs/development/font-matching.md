# Font matching

The multilingual policy separates coverage from typography. A font-level decision preserves an exact face that covers the full required repertoire. Preferred omissions remain advisory. A recorded exact pictogram exclusion overrides scalar coverage in matching. In cue-specific mode, the policy also preserves a fully covered cue when its only repertoire omissions are common support characters. If a replacement is needed, the generator chooses a fixed pair from targets with complete native repertoire coverage. Font-level matching predicts a replacement from the intended inventory. Cue-specific verification adds literal coverage and observations of actual renderer selection. An unresolved result leaves the authored style in place.

## Locale repertoires

The initial profile set uses CLDR 48 revision `acd6d88ae493633240e19a87a721076a8a75c310`. Main exemplars yield native lowercase and one-to-one uppercase scalar requirements. Sequence exemplars contribute constituent characters. Digits and a common ASCII subtitle punctuation set are required. The advisory punctuation and number marks derive from the locale's exemplars and subtitle conventions, with the established Czech set retained exactly. The uppercase sharp S is advisory. [CLDR 48 release](https://cldr.unicode.org/downloads/cldr-48) · [Exemplar specification](https://www.unicode.org/reports/tr35/tr35-77/tr35-general.html#Exemplars) · [Notice](../../CLDR-LICENSE.txt)

| Language | Accepted base aliases | Audited region | Scope |
| --- | --- | --- | --- |
| Czech | cs, ces, cze | CZ | Retains the 112 required and 11 preferred native characters |
| Slovak | sk, slk, slo | SK | Carons, long L and R, and circumflex O |
| Polish | pl, pol | PL | Ogoneks, stroke L and accented letters |
| German | de, deu, ger | DE | Umlaut and sharp S |
| Hungarian | hu, hun | HU | Acute and double-acute accents |
| English | en, eng | US | Basic Latin control |

The pinned region XML files have no overriding character exemplars for these regions. The reader accepts case-insensitive base, base-region, base-Latn and base-Latn-region forms including underscore separators. Other regions, extensions, unknown languages and explicitly non-Latin scripts abstain. The stored Unicode ranges can record mappings beyond Latin. The supported typography and repertoire policy covers the listed Latin locales. Script shaping, bidirectional layout, combining mark placement and variation sequences need script-specific evidence.

## Fixed pairs from portable Latin outlines

The policy uses the historical Latin bridges and 24, 36 and 48 authored ASS sizes. It quantizes exact outline evidence before computing a width-first fixed-point score. Advance and nominal positioned ink width contribute equally to median and p90 loss, with a 60% added widening cost. The score adds 30% of stem/ink weight error and a smaller height term. Concordant pitch and exact italic are eligibility requirements. Letterform penalties account for serif/sans disagreement, unknown target class and decorative disagreement.

The ratio grid is 0.650 through 1.650 with a 0.005 step. The generator fits a single ratio across all three representative sizes using integer flooring. The profile guards allow up to 18% median absolute width error and 22% weighted width loss across the probes. At the smallest representative fit size, outline evidence requires at least an estimated 8 px lowercase body and 0.65 px stem. The visual-weight proxy compares normalized outline stems and ink mass per horizontal unit, both at fitted size and relative to body size. Relative ink height contributes to the same score. Applied size follows **max(1, floor(authored_size × ratio))** for both integer and fractional authored sizes. Translator review covers small-mark readability and visual fidelity at the actual size.

The generator considers compatible targets by score, then width loss and exact target identity. Each native repertoire gets one pair. Exact Czech historical recipe pairs take precedence for their corresponding source styles. Identical pairs shared across repertoires use a single entry. The generator keeps rankings internal. Its portable outline proxies and fixed-point error estimates have their own policy ID and held-out renderer evaluation. Historical raster losses, diagnostic comparisons and nine original decisions retain their original scope. [Research findings](research-findings.md) · [Qualification](qualification.md)

Keep authored ScaleX, ScaleY and spacing. A replacement supplies integer size, target family, style Bold/Italic and numeric inline weight/slant. The exact target identity describes the intended cut. Renderer verification checks both selectors against that face. Review wrapping, clipping, overlap and local mark readability in the actual translated track.
