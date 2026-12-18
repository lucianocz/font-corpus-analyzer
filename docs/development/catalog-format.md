# Runtime catalog formats

## Schema 4 decision cache

`Catalog.load()` opens the installed CLI's gzip file. The envelope contains the unchanged compact per-repertoire pair table, its digest, an algorithm digest, and a digested target profile inventory. The inventory stores exact member keys, native ranges, outline metadata, aliases, and the complete integer fit inputs. Each profile includes all three bridge width, advance, ink height and area tuples plus body and stem evidence. A null fit profile cannot enter the ordinary ranker. Font bytes and authored cue text are absent. An independently supplied inventory can be built with `TargetProfiles.from_fonts()`.

The algorithm digest binds the matching implementation, exact analysis identity, repertoire, policy and sealed evidence. The target profile digest binds the complete exact inventory and its analysis version. A cache entry applies only when both identities match the current request context and its full configured inventory is in scope. The inventory describes intended target faces. Callers can narrow it by exact identity, or supply separate current profiles. A narrower inventory or a literal coverage miss triggers the shared matcher with the same deterministic tie-breaker. `Catalog.load()` checks structural integrity. Use the cache with trusted local inputs.

The 0.1.1 size calculation and runtime policy change the analysis and matching fingerprints. Rebuild previous schema 4 files to reuse cached decisions and current profiles. Older files remain readable as schema 4. A source may still be preserved from fresh native coverage when replacement profiles are stale. A replacement requiring stale profiles remains unresolved. Current matching also withholds an exact observed pictogram face whose older rows allowed preservation from native mappings.

The FontTools 4.69.1 pin changes schema 4 applicability through the existing analysis and algorithm digests. Checkpoint version 3 applies to multilingual analysis. Ranking checkpoints incorporate the analysis checkpoint identity. Rebuild a 4.65.0 decision cache with the current pin. The explicit historical schema 1 format and its checkpoint version retain their original scope.

## Compact schema 3

`multilingual_lookup.load_lookup()` reads the historical compact output, enforces the 64 MiB decoded limit, rejects duplicate keys, and validates policy content, identities, coverage, variants and receipts. The writer uses sorted compact UTF-8 JSON, zero gzip mtime, no embedded filename and a pinned encoder. Schema 2 is the preserved FC-010 ranked baseline. Schema 1 remains separately readable through `runtime_lookup.py` for historical Czech replay.

| Field | Meaning |
| --- | --- |
| schema_version, policy, policy_sha256 | Format and the generator's fixed-pair policy |
| repertoire | CLDR revision, profile version, script and required/preferred sets |
| target_set_sha256 | Digest of sorted unique replacement-input payload digests |
| historical_receipt_sha256, renderer | Sealed receipt binding and renderer identity and canvas |
| non_text_evidence | Exact observed pictogram faces with Unicode mappings and a text-ranking exclusion |
| coverage | Shared closed native Unicode ranges, indexed by digest and stored as maximal contiguous ranges |
| sources | Exact SHA-256/member keys with aliases, declared variant, coverage, metrics, and one decision per repertoire |
| targets | Sorted shared target identities with family, PostScript names, declared variant, coverage and metrics |
| aliases, variants | Normalized name candidates and exact declared-variant candidates |
| counts | Inventory decisions and reasons assuming the supplied inventory is available |

A source decision is **["preserve"]**, **["replace", pair_index]** or **["unresolved", reason]**. A pair is **[target_index, ratio_milli]**. Repertoires with identical pairs share one entry in that source row. Each repertoire has at most one pair. The pair table has no size buckets or candidate order of preference. Source and target metrics, where available, store the median bridge ink width, advance, ink height, lowercase body height and stem width in millionths of an ASS size unit. They provide a portable comparison for manual review. Runtime fallback uses the authored style. Null coverage means inconclusive evidence. An empty table is a validated cmap with no native scalar mappings.

## Compact lookup and fallback

Aliases use NFKC, casefold and collapsed whitespace, with punctuation and variant suffixes retained. **alias_candidates()** returns all possible identities, including same-name builds and collection members. Derive the actual identity from the byte digest and renderer-selected member. Pass the original ASS style and any relevant override state to the renderer when observing it.

**coverage_status(data, face, locale, text=...)** reports native repertoire compatibility and missing required, preferred and literal characters. Pass actual visible cue text after removing ASS syntax and structural separators. **recommendation(data, face, locale, available_faces=..., text=..., size=...)** returns the single inventory proposal or a preserve or unresolved decision. Include the exact currently available face identities. A source with a required letter gap enters matching. A fully covered literal cue with only a common support-character gap keeps its authored font. With no visible text, the decision uses the repertoire alone. A source that covers its repertoire and misses a literal character yields unresolved for inspection.

Unknown faces, unknown locales, unsupported scripts, unprofiled replacement text, unavailable selected targets, and selected targets lacking native repertoire or cue coverage yield **unresolved** with **leave_authored_style_for_manual_review**. The reader never switches to a different face. Regenerate for a changed target inventory. A successfully proposed pair has **verify_renderer_before_applying**.

## Exact renderer application

**resolve_static()** checks the authored positive integer size, pinned renderer and canvas, the original exact source style and the observed target style and numeric inline selectors. A **Selection** carries the provider, style or inline mode, family, Bold/Italic or numeric weight/slant, face key, synthesis flags and whether the face rendered Latin text. Target observations must also set **fallback_free=True** after checking that the current track and text reached the target without glyph fallback. Observations must come from the current renderer configuration with actual competing faces loaded. Both target selectors must reach the same exact unsynthesized member. Conflicting observations withhold the selector. A provider can expose two style Bold spellings for a cut, but both eligible options refer to that one face.

The applied size is **max(1, source_size * ratio_milli // 1000)** at every positive integer authored size. The representative fit sizes are 24, 36 and 48 at 960 × 540. Smaller and larger sizes extend beyond those comparison points and require visual review. Preserve authored ScaleX, ScaleY and spacing. A verified replacement returns **apply_verified_replacement**. Dynamic runs, resets, drawings, transforms and mixed-font text need separate verification.

A Czech historical pair can carry a **fixture_receipt** with the original authored source flag, selector, competing peers, ratio and readability dispositions. The fixed pair can be used at other sizes with live verification of its selectors and native glyphs. **fixture_context_matches** records whether the observed size and peers match historical fixture context. The historical readability grade applies to the original recorded cue and frame. Every current recommendation carries **predicted** confidence, including one using a historical pair.
