"""Pinned Czech repertoire and FST-002 replacement eligibility."""

from unicodedata import normalize

# CLDR 48 common/main/cs.xml. See CLDR-LICENSE.txt.
LOWERCASE = "aábcčdďeéěfghiíjklmnňoópqrřsštťuúůvwxyýzž"
DIGITS = "0123456789"
BASIC_PUNCTUATION = " ,;:!?.()[]@*/&-%+\"'"
PREFERRED = "".join(sorted("\u00a0§‰‐‑–…‘‚“„"))
REQUIRED = "".join(sorted(LOWERCASE + LOWERCASE.upper() + DIGITS + BASIC_PUNCTUATION))
COVERAGE_PROFILE = {
    "profile": "fst-cs-cldr48-112+11-v1",
    "tags": [
        primary + suffix
        for primary in ("cs", "ces", "cze")
        for suffix in ("", "-cz", "-latn", "-latn-cz")
    ],
    "required": REQUIRED,
    "preferred": PREFERRED,
    "other_language_status": "unsupported_language",
}
GROUPS = {
    "czech_lowercase": LOWERCASE,
    "czech_uppercase": LOWERCASE.upper(),
    "digits": DIGITS,
    "basic_punctuation": BASIC_PUNCTUATION,
    "preferred_typography": PREFERRED,
    "fst_width_reference": "Hnx0",
    "latin_ascenders": "bdfhklt",
    "latin_descenders": "gjpqy",
    "round_latin": "cdeoCO",
    "wide_and_narrow": "Il1MWmw",
}
SAMPLES = {
    "czech_accents": "Příliš žluťoučký kůň úpěl ďábelské ódy.",
    "dialogue": "„Počkej…“ – Co tím myslíš?",
    "basic_dialogue": '"Počkej..." - Co tím myslíš?',
    "digits_and_time": "0123456789 (12:34)",
    "decorative_title": "VÝKŘIK! Éter & stín \u2013 01",
    "wide_and_narrow": "lll III mmm WWW",
}

# (family, weight, italic, PostScript name), from the 47 observed FST-002
# variants. An exact identity observed on another Windows build can qualify
# on its own evidence. The font's digest always identifies the research row.
_VARIANTS = {
    "Arial": ("ArialMT", "Arial-ItalicMT", "Arial-BoldMT", "Arial-BoldItalicMT"),
    "Calibri": ("Calibri", "Calibri-Italic", "Calibri-Bold", "Calibri-BoldItalic"),
    "Cambria": (None, "Cambria-Italic", "Cambria-Bold", "Cambria-BoldItalic"),
    "Comic Sans MS": (
        "ComicSansMS",
        "ComicSansMS-Italic",
        "ComicSansMS-Bold",
        "ComicSansMS-BoldItalic",
    ),
    "Consolas": ("Consolas", "Consolas-Italic", "Consolas-Bold", "Consolas-BoldItalic"),
    "Courier New": (
        "CourierNewPSMT",
        "CourierNewPS-ItalicMT",
        "CourierNewPS-BoldMT",
        "CourierNewPS-BoldItalicMT",
    ),
    "Georgia": ("Georgia", "Georgia-Italic", "Georgia-Bold", "Georgia-BoldItalic"),
    "Segoe UI": ("SegoeUI", "SegoeUI-Italic", "SegoeUI-Bold", "SegoeUI-BoldItalic"),
    "Tahoma": ("Tahoma", None, "Tahoma-Bold", None),
    "Times New Roman": (
        "TimesNewRomanPSMT",
        "TimesNewRomanPS-ItalicMT",
        "TimesNewRomanPS-BoldMT",
        "TimesNewRomanPS-BoldItalicMT",
    ),
    "Trebuchet MS": (
        "TrebuchetMS",
        "TrebuchetMS-Italic",
        "TrebuchetMS-Bold",
        "Trebuchet-BoldItalic",
    ),
    "Verdana": ("Verdana", "Verdana-Italic", "Verdana-Bold", "Verdana-BoldItalic"),
}
_VARIANT_KEYS = ((400, False), (400, True), (700, False), (700, True))
CANDIDATES = tuple(
    (family, weight, italic, postscript)
    for family, aliases in _VARIANTS.items()
    for (weight, italic), postscript in zip(_VARIANT_KEYS, aliases, strict=True)
    if postscript is not None
) + (
    ("Arial Black", 900, False, "Arial-Black"),
    (
        "Impact",
        400,
        False,
        "Impact",
    ),
)
CANDIDATE_POLICY = "fst-002-47-variants-windows-native-cs-single-face-v2"
SOURCE_KINDS = ("anime", "windows", "other")


def name_key(value):
    return normalize("NFC", value.strip().casefold())


def replacement_candidate(face, source_kinds, container_format):
    if (
        "windows" not in source_kinds
        or container_format not in {"truetype", "opentype"}
        or face["variation"]["is_variable"]
        or face["outline_format"] not in {"glyf", "cff"}
        or face["coverage"]["compatible"] is not True
    ):
        return False

    names = face["names"]
    variant = face["variant"]
    families = {name_key(value) for value in names["family"]}
    postscripts = {name_key(value) for value in names["postscript"]}
    return any(
        name_key(family) in families
        and name_key(postscript) in postscripts
        and variant["weight"] == weight
        and variant["italic"] is italic
        for family, weight, italic, postscript in CANDIDATES
    )
