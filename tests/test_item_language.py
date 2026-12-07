"""An item's language from its own words, not only its source's (#222, owner 7 Dec 2026).

PIN notices are set to English in config/sources.toml, and most are; the 7 Dec hydrogen fire notice
(pin-16904) was in Dutch, came in as English and so had no English title and no "Read in English"
link. PIN's feed says "en" for the whole channel and nothing per notice, but each notice's text shows
its language: 103 Dutch function words to 11 English in pin-16904, 0-3 Dutch to 5-22 English in the
English ones (feed of 7 Dec). The texts here are invented (hard rule 13).
"""

from pathlib import Path

from haven.language import item_language
from test_feeds import FEED, collect_feed, entry, fetcher_for, rss, source, xml

ROOT = Path(__file__).resolve().parent.parent

DUTCH = ("Door een lek in een leiding is een brand ontstaan op het terrein. De weg naar het gebied is "
         "afgesloten en er is geen toegang voor vrachtverkeer. Het is nog niet bekend hoe lang de afsluiting "
         "duurt. Volg de berichten van de veiligheidsregio voor de laatste stand van zaken.")
ENGLISH = ("Due to high demand for pilots the capacity arrangement is active. Boarding may take three hours "
           "or more. Agents will be informed when an earlier boarding can be arranged by the coordination centre.")
# An English notice that names Dutch places and a Dutch word or two, as PIN's do.
ENGLISH_WITH_NAMES = ("The Van Brienenoord bridge will be closed to shipping from 06:00 to 08:00 for maintenance "
                      "on the Nieuwe Maas. Vessels are asked to contact the traffic centre at Hoek van Holland.")


def test_a_dutch_text_in_an_english_source_is_dutch():
    assert item_language("en", "Brand leidingstraat", DUTCH) == "nl"


def test_an_english_text_stays_english():
    assert item_language("en", "Capacity Arrangement Pilots - Activate", ENGLISH) == "en"
    assert item_language("en", "Navigational information - Van Brienenoord bridge", ENGLISH_WITH_NAMES) == "en"


def test_with_no_text_the_source_language_stands():
    # A headline-only source's text is never read, and a headline alone is too short to tell
    # ("Waterstofbrand leidingstraat Maasvlakte 2" has no function word at all).
    assert item_language("en", "Waterstofbrand leidingstraat Maasvlakte 2", None) == "en"
    assert item_language("en", "Waterstofbrand leidingstraat Maasvlakte 2", "") == "en"


def test_a_short_text_is_not_enough_to_tell():
    assert item_language("en", "Update", "De sluis is weer open.") == "en"


def test_a_dutch_source_is_left_as_it_is():
    # Only English sources are checked: the fault seen is a Dutch item in an English source.
    assert item_language("nl", "Invented", ENGLISH) == "nl"
    assert item_language("nl", "Invented", DUTCH) == "nl"


def test_a_feed_item_gets_the_language_of_its_own_text():
    body = rss(entry(title="Brand leidingstraat", link="https://feed.test/news/1", extra=f"<description>{DUTCH}</description>"),
               entry(title="Pilots", link="https://feed.test/news/2", extra=f"<description>{ENGLISH}</description>"))
    fetcher, _ = fetcher_for({FEED: xml(body)})
    dutch, english = collect_feed(source(), fetcher).items
    assert dutch.language == "nl" and english.language == "en"


def test_a_headline_only_feed_keeps_its_source_language():
    body = rss(entry(title="Brand leidingstraat", extra=f"<description>{DUTCH}</description>"))
    fetcher, _ = fetcher_for({FEED: xml(body)})
    [item] = collect_feed(source(verdict="headline-only"), fetcher).items
    assert item.language == "en"  # its text is not read (spec §4), so nothing to tell from


def test_page_collectors_use_the_same_check():
    pages = (ROOT / "haven" / "pages.py").read_text(encoding="utf-8")
    assert "language=item_language(source.language, card.headline, " in pages
    assert "language=source.language" not in pages


def test_the_spec_records_the_rule():
    spec = (ROOT / "docs" / "SPEC.md").read_text(encoding="utf-8")
    assert "#222" in spec and "item_language" in spec
