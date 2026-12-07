"""An item's language from its own words (#222, owner 7 Dec 2026; spec §4).

A source has one language in config/sources.toml, but some write in two: PIN notices are mostly
English, and incident notices are Dutch (pin-16904, the Maasvlakte hydrogen fire, 7 Dec 2026). A
Dutch item marked English gets no English title and no "Read in English" link (#153).

So an item of an English source whose own text (headline and feed text, in memory only, never
stored: hard rule 13) is clearly Dutch is Dutch. "Clearly": at least MIN_DUTCH Dutch function words,
and DUTCH_FACTOR times as many as English ones. Function words, not content words: they are in every
sentence, and an English notice that names Dutch places ("Hoek van Holland") has few of them. Words
both languages use ("in", "is", "over", "door") are counted for neither. With no text (a headline-only
source, whose text is never read) the source's language stands: a headline alone is too short to tell.
No AI: a count, run on every item, at no cost.
"""

import re

DUTCH_WORDS = frozenset(
    "de het een van op naar bij voor met wordt worden werd niet nog ook tot uit aan zijn dat deze dit die "
    "er geen maar wel om na als wat waar hoe kan zal moet hebben heeft vanaf tijdens zich wij u".split()
)
ENGLISH_WORDS = frozenset(
    "the a an of to and for with from by on at be are was were will not this that these there it as or "
    "but has have been can may should would which who during until".split()
)
MIN_DUTCH = 8
DUTCH_FACTOR = 3

_WORD = re.compile(r"[a-zà-ÿ]+")


def item_language(source_language: str | None, headline: str, text: str | None) -> str | None:
    """The item's language: "nl" for an English source's item whose own words are clearly Dutch, else
    the source's language."""
    if (source_language or "en") != "en" or not text:
        return source_language
    words = _WORD.findall(f"{headline} {text}".lower())
    dutch = sum(word in DUTCH_WORDS for word in words)
    english = sum(word in ENGLISH_WORDS for word in words)
    if dutch >= MIN_DUTCH and dutch >= DUTCH_FACTOR * english:
        return "nl"
    return source_language
