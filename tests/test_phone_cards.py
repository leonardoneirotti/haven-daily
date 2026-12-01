"""Phone redesign, PR 3 (#179, option A, owner 1 Dec 2026): folded item cards, one list.

- On a phone with JavaScript, in the News view, the full item cards fold to their top row (number,
  severity, source, time) and title, and they are the one item list, right under the chips: the
  panel's short list, its "Full brief" link and the brief's intro line hide there (the owner's choice
  of 1 Dec 2026 for #179 PR 3, replacing #81 for this one case).
- Tapping a folded card opens it: summary, correction, permission note, impact, tags and the buttons.
  On a folded card the title opens the card instead of leaving the page; open, it links to the source.
- "Show on chart" in an open card switches to the Map view and flies there (site.js, PR 1).
- A link to "#item-3" (the ship list, the Ships dial) opens that card.
- The laptop and a phone without JavaScript do not change: the toggle is hidden, the cards open, and
  no wrapper is added around a card's parts (a wrapper moved the place list by 6 px in PR 2).
"""

import re
from pathlib import Path

import pytest
from bs4 import BeautifulSoup

from haven import render
from test_phone_switch import block

ROOT = Path(__file__).resolve().parent.parent
CSS = (ROOT / "static" / "style.css").read_text(encoding="utf-8")
SITE_JS = (ROOT / "static" / "site.js").read_text(encoding="utf-8")
SPEC = (ROOT / "docs" / "SPEC.md").read_text(encoding="utf-8")
MEASURE = (ROOT / "tools" / "measure_speed.mjs").read_text(encoding="utf-8")
SHOTS = (ROOT / "tools" / "compare_screenshots.mjs").read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def sample_page(tmp_path_factory):
    out = tmp_path_factory.mktemp("site")
    render.render_site(ROOT / "data" / "sample" / "briefs", out)
    return BeautifulSoup((out / "days" / "2026-10-29.html").read_text(encoding="utf-8"), "html.parser")


def test_every_card_has_a_toggle_at_the_end_of_its_top_row(sample_page):
    cards = sample_page.select("ol.items > li.item")
    assert cards
    for card in cards:
        toggle = card.select_one("article > p.item-top > button.item-toggle")
        assert toggle is not None, card.get("id")
        assert toggle is card.select_one("p.item-top").find_all(recursive=False)[-1]
        assert toggle["type"] == "button" and "link-button" in toggle["class"]        # in the button set
        assert toggle["aria-expanded"] == "true" and toggle["aria-controls"] == card["id"]   # open by default
        assert toggle.select_one(".visually-hidden").get_text(strip=True) == f"Item {card['data-rank']}: details"


def test_no_wrapper_is_added_inside_a_card(sample_page):
    # The laptop's grid stays as it was: the parts are still the article's own children.
    for article in sample_page.select("li.item > article"):
        names = [child.name for child in article.find_all(recursive=False)]
        assert "div" not in names or article.select_one(":scope > div.item-impact"), names


def test_the_toggle_and_the_folding_are_phone_only_with_javascript():
    assert re.search(r"\.item-toggle \{\s*display: none;", CSS)
    phone = block("(max-width: 40rem)")
    assert re.search(r"\.js \.item-toggle \{[^}]*display: inline-flex;[^}]*min-width: 44px;[^}]*min-height: 44px", phone)
    assert re.search(r"\.js \.item\.is-folded article > :not\(\.item-top\):not\(\.item-title\):not\(\.item-credit\) \{\s*display: none;", phone)
    for gone in (".view-news .panel-items", ".view-news .panel-quiet", ".view-news .panel-more", ".view-news .brief-intro"):
        assert gone in phone, gone
    laptop = block("(min-width: 40rem)")
    assert "item-toggle" not in laptop and "is-folded" not in laptop


def test_site_js_folds_the_cards_on_a_phone_and_opens_them_on_a_tap_or_a_link():
    assert 'querySelectorAll(".items > .item")' in SITE_JS
    assert 'classList.toggle("is-folded"' in SITE_JS
    assert re.search(r"closest\(\"\.item\.is-folded\"\)", SITE_JS)          # a tap anywhere on a folded card
    assert "preventDefault" in SITE_JS
    assert '"hashchange"' in SITE_JS and "#item-" in SITE_JS                   # a link to an item opens it


def test_the_speed_tool_counts_whichever_item_list_is_visible():
    assert '".panel-title, .panel-quiet, .item-title, .quiet"' in MEASURE


def test_the_screenshot_tool_shows_the_folded_and_the_open_card():
    assert ".item-toggle" in SHOTS and "cards-folded" in SHOTS and "card-open" in SHOTS


def test_the_spec_records_the_folded_cards():
    assert "**Folded item cards on a phone** *(#179" in SPEC
