"""Phone redesign, PR 2 (#179, option A, owner 30 Nov 2026): status chips, full dials, the place list folded.

- On a phone with JavaScript, the News view starts with the port status as chips, two by two, right
  under the date and the switch: Weather, Rhine, Strike (and Ships when shown), each with its level
  icon and reading. A chip is a link to its full dial ("#dial-weather"), so a tap opens it; without
  JavaScript the jump still works. The panel's status list hides there, since the chips replace it.
- The dials stand one per row on a phone, so a dial opened from a chip is readable in full.
- The Ships dial's list of places (about 1,300 px on a phone) is folded behind "Ships by place" on a
  phone with JavaScript; open everywhere else.
- The laptop layout does not change: chips, the fold's toggle and the one-column dials are phone-only.
"""

import re
from pathlib import Path

import pytest
from bs4 import BeautifulSoup

from haven import render
from test_phone_switch import block
from test_render_real import make_brief
from test_ship_snapshot import preview_html
from test_ships_dial import fleet

ROOT = Path(__file__).resolve().parent.parent
CSS = (ROOT / "static" / "style.css").read_text(encoding="utf-8")
SITE_JS = (ROOT / "static" / "site.js").read_text(encoding="utf-8")
SPEC = (ROOT / "docs" / "SPEC.md").read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def sample_page(tmp_path_factory):
    out = tmp_path_factory.mktemp("site")
    render.render_site(ROOT / "data" / "sample" / "briefs", out)
    return BeautifulSoup((out / "days" / "2026-10-29.html").read_text(encoding="utf-8"), "html.parser")


def test_the_chips_come_right_after_the_panel_head(sample_page):
    head = sample_page.select_one(".stage .panel > .panel-head")
    chips = head.find_next_sibling()
    assert chips.name == "ul" and "status-chips" in chips["class"] and chips["aria-label"] == "Port status"


def test_each_chip_links_to_its_full_dial(sample_page):
    chips = sample_page.select("ul.status-chips > li > a.status-chip")
    keys = [d["data-key"] for d in sample_page.select("ul.dials > li.dial")]
    assert [c["href"] for c in chips] == [f"#dial-{k}" for k in keys]
    for chip, key in zip(chips, keys):
        dial = sample_page.select_one(f"li.dial#dial-{key}")
        assert dial is not None, key
        label = dial.select_one(".dial-label").get_text(" ", strip=True)
        assert chip.select_one(".chip-label").get_text(" ", strip=True) == label
        assert chip.select_one(".chip-value").get_text(" ", strip=True)   # a reading, or "No data"


def test_a_chip_shows_the_level_icon_and_says_the_level_to_screen_readers(sample_page):
    weather = sample_page.select_one('a.status-chip[href="#dial-weather"] .chip-value')
    assert "lvl-" in " ".join(weather["class"]) and weather.select_one("svg")
    assert weather.select_one(".visually-hidden")


def test_chips_and_the_one_column_dials_are_phone_only_with_javascript():
    assert re.search(r"\.status-chips \{\s*display: none;", CSS)
    phone = block("(max-width: 40rem)")
    assert re.search(r"\.js \.status-chips \{[^}]*display: grid;[^}]*grid-template-columns: repeat\(2, minmax\(0, 1fr\)\)", phone)
    assert re.search(r"\.js \.panel-status \{\s*display: none;", phone)
    assert re.search(r"\.js \.dials \{\s*grid-template-columns: minmax\(0, 1fr\);", phone)
    assert re.search(r"\.dial \{[^}]*scroll-margin-top", phone)
    laptop = block("(min-width: 40rem)")
    assert "status-chip" not in laptop and "dial-places-fold" not in laptop


def test_the_ships_place_list_is_in_a_fold_that_is_open_by_default(tmp_path):
    html = BeautifulSoup(preview_html(tmp_path, make_brief(sample=True, ships=fleet())), "html.parser")
    fold = html.select_one('li.dial#dial-ships details.dial-places-fold')
    assert fold is not None and fold.has_attr("open")          # open without JavaScript and on a laptop
    summary = fold.find("summary")
    assert re.fullmatch(r"Ships by place · \d+ places", summary.get_text(" ", strip=True))
    assert fold.select_one(".dial-places")


def test_the_folds_toggle_shows_only_on_a_phone_and_site_js_folds_it_there():
    assert re.search(r"\.dial-places-fold > summary \{\s*display: none;", CSS)
    phone = block("(max-width: 40rem)")
    assert re.search(r"\.js \.dial-places-fold > summary \{[^}]*display: flex;[^}]*min-height: 44px", phone)
    assert 'querySelectorAll(".dial-places-fold")' in SITE_JS
    assert 'removeAttribute("open")' in SITE_JS and 'setAttribute("open", "")' in SITE_JS


def test_the_spec_records_the_chips():
    assert "**Status chips on a phone** *(#179" in SPEC
