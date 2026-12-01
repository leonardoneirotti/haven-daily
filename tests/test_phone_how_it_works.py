"""Phone redesign, PR 5 (#179, option A, owner 1 Dec 2026): How it works folds, the archive tightens.

- How it works, on a phone with JavaScript: every section folds to its heading, and a tap opens it
  ("What this is" starts open). The folded headings are the page's list, so the contents box hides
  there (one list, as for the news in PR 3). A link to a section (#thresholds from the dials, #flags from
  the logo note) opens it. The toggle is a button right after each heading, not inside it, so the
  heading's own words do not change (the contents test compares them).
- The archive on a phone: less padding in the page head, the legend and the day rows.
- The laptop and a phone without JavaScript do not change: the toggles are hidden, every section open,
  no wrapper added.
- Every permission note on How it works (RTV Rijnmond, MeteoAlarm, aisstream) stays word for word, inside
  its section.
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
SHOTS = (ROOT / "tools" / "compare_screenshots.mjs").read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def how(tmp_path_factory):
    out = tmp_path_factory.mktemp("site")
    render.render_site(ROOT / "data" / "sample" / "briefs", out)
    return BeautifulSoup((out / "about.html").read_text(encoding="utf-8"), "html.parser")


def test_every_section_has_a_toggle_right_after_its_heading(how):
    sections = how.select(".prose > section")
    assert len(sections) == 14
    for section in sections:
        heading = section.find("h2", recursive=False)
        toggle = heading.find_next_sibling()
        assert toggle.name == "button" and "section-toggle" in toggle["class"] and "link-button" in toggle["class"]
        assert toggle["type"] == "button" and toggle["aria-expanded"] == "true"            # open by default
        # Its name in an attribute: no words added to the page (How it works has a word limit), and the
        # section's own tag stays as other tests find it (no id added).
        assert toggle["aria-label"] == f"{heading.get_text(strip=True)}: section"
        assert not section.has_attr("id") and not toggle.get_text(strip=True)
        assert heading.find("button") is None                                             # the heading's words stay


def test_the_folding_is_phone_only_with_javascript():
    assert re.search(r"\.section-toggle \{\s*display: none;", CSS)
    phone = block("(max-width: 40rem)")
    assert re.search(r"\.js \.section-toggle \{[^}]*display: inline-flex;[^}]*min-width: 44px;[^}]*min-height: 44px", phone)
    assert re.search(r"\.js \.prose section\.is-folded > :not\(h2\):not\(\.section-toggle\) \{\s*display: none;", phone)
    assert re.search(r"\.js \.contents \{\s*display: none;", phone)
    laptop = block("(min-width: 40rem)")
    assert "section-toggle" not in laptop and "is-folded" not in laptop


def test_site_js_folds_the_sections_and_opens_one_on_a_tap_or_a_link():
    assert 'querySelectorAll(".prose > section")' in SITE_JS
    assert re.search(r'closest\("\.prose section\.is-folded > h2"\)', SITE_JS)
    assert "openSectionFromHash" in SITE_JS


def test_the_archive_is_tighter_on_a_phone_only():
    phone = block("(max-width: 40rem)")
    assert re.search(r"\.day-row \{[^}]*padding: 0\.85rem 1rem;", phone)
    assert re.search(r"\.page-head \{[^}]*padding-block: 1\.5rem 1\.25rem;", phone)
    assert "day-row" not in block("(min-width: 40rem)")


def test_the_permission_notes_stay_on_how_it_works(how):
    text = how.get_text(" ", strip=True)
    for words in ("RTV Rijnmond is not responsible", "not a MeteoAlarm or KNMI service", "aisstream.io"):
        assert words in text, words


def test_the_screenshot_tool_shows_how_it_works_and_the_archive():
    for words in ("how-it-works-folded", "#thresholds", "archive-phone"):
        assert words in SHOTS, words


def test_the_spec_records_it():
    assert "**How it works and the archive on a phone** *(#179" in SPEC
