# SPDX-License-Identifier: AGPL-3.0-only
"""Latin subtitle repertoires derived from Unicode CLDR 48 (Unicode-3.0)."""

import re
from bisect import bisect_right

CLDR_REVISION = "acd6d88ae493633240e19a87a721076a8a75c310"
REPERTOIRE_VERSION = "cldr48-latin-subtitles-1"
ASCII_SUPPORT = "0123456789 ,;:!?.()[]@*/&-%+\"'"
# CLDR main exemplars, after expanding sequence entries to their constituents.
# Numbers and punctuation contribute advisory standalone marks beyond the
# common subtitle characters. The Czech preferred set retains its V1 scope.
LOCALES = {
    "cs": (
        "cz",
        ("ces", "cze"),
        "aábcčdďeéěfghiíjklmnňoópqrřsštťuúůvwxyýzž",
        "\u00a0§‰‐‑–…‘‚“„",
    ),
    "sk": (
        "sk",
        ("slk", "slo"),
        "aáäbcčdďeéfghiíjklĺľmnňoóôpqrŕsštťuúvwxyýzž",
        "\u00a0§‰‐‑–…‘‚“„",
    ),
    "pl": (
        "pl",
        ("pol",),
        "aąbcćdeęfghijklłmnńoóprsśtuwyzźż",
        "\u00a0§‰‐‑–—…„”«»{}#†‡′″°~",
    ),
    "de": ("de", ("deu", "ger"), "aäbcdefghijklmnoöpqrsßtuüvwxyz", "ẞ§‐‑–—…‘‚“„«»{}#"),
    "hu": (
        "hu",
        ("hun",),
        "aábcdeéfghiíjklmnoóöőprstuúüűvyz",
        "\u00a0§‰‑–…’”„«»{}⟨⟩#~⁒",
    ),
    "en": ("us", ("eng",), "abcdefghijklmnopqrstuvwxyz", "§‰‐‑–—…‘’“”#†‡′″−"),
}
_LOCALE_TAG = re.compile(r"([a-z]{2,3})(?:-([a-z]{4}))?(?:-([a-z]{2}))?", re.ASCII)


def profile(language, main, preferred):
    capitals = (c.upper() for c in main)
    required = set(ASCII_SUPPORT + main)
    required.update(c for c in capitals if len(c) == 1)
    return {
        "script": "Latn",
        "required": "".join(sorted(required)),
        "preferred": "".join(sorted(set(preferred) - required)),
        "cldr_file": f"common/main/{language}.xml",
    }


PROFILES = {
    language: profile(language, main, preferred)
    for language, (_, _, main, preferred) in LOCALES.items()
}
PRIMARY = {
    alias: key for key, (_, codes, _, _) in LOCALES.items() for alias in (key, *codes)
}


def resolve_locale(locale):
    """Recognize the listed base languages, scripts and audited regions."""
    if not isinstance(locale, str):
        return None, "unknown_locale"
    parts = _LOCALE_TAG.fullmatch(locale.strip().lower().replace("_", "-"))
    if not parts:
        return None, "unknown_locale"
    primary, script, region = parts.groups()
    if script and script != "latn":
        return None, "unsupported_script"
    language = PRIMARY.get(primary)
    if language is None or region and region != LOCALES[language][0]:
        return None, "unsupported_locale"
    return language, None


def missing(ranges, text):
    """Return characters without an exact native scalar mapping."""
    absent = set()
    for c in text:
        point = ord(c)
        i = bisect_right(ranges, [point, 0x10FFFF]) - 1
        if i < 0 or ranges[i][1] < point:
            absent.add(c)
    return "".join(sorted(absent))
