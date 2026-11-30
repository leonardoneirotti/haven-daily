"""Phone redesign, PR 1 (#179, option A, owner 30 Nov 2026): a News | Map switch on a phone.

- Under the date, "News 5 | Map · 91 ships": two links. Without JavaScript they are jump links
  (#main, #chart) and the page stays stacked as before.
- With JavaScript on a phone (40 rem or narrower): News is the default view; Map shows the chart at
  full height under the date and the switch and hides the news sections (the footer stays, hard rule
  5). The view lives in the address only (#map), never in browser storage (hard rule 14).
- In the News view the chart is kept laid out off-screen at its full size, so Leaflet sizes it right
  and it still draws on load (the speed run's "map visible" is the first drawing on its canvas).
- The laptop layout does not change: the switch is hidden from 40 rem up, and no other rule changes there.
- The speed and input tools open the Map view before touching a phone's chart.
"""

import re
from pathlib import Path

import pytest
from bs4 import BeautifulSoup

from haven import render

ROOT = Path(__file__).resolve().parent.parent
CSS = (ROOT / "static" / "style.css").read_text(encoding="utf-8")
SITE_JS = (ROOT / "static" / "site.js").read_text(encoding="utf-8")
SPEC = (ROOT / "docs" / "SPEC.md").read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def sample_page(tmp_path_factory):
    out = tmp_path_factory.mktemp("site")
    render.render_site(ROOT / "data" / "sample" / "briefs", out)
    return BeautifulSoup((out / "days" / "2026-10-29.html").read_text(encoding="utf-8"), "html.parser")


def test_the_switch_sits_in_the_panel_head_with_two_jump_links(sample_page):
    switch = sample_page.select_one(".panel-head nav.view-switch")
    assert switch and switch["aria-label"] == "View"
    tabs = switch.select("a.view-tab")
    assert [(t["data-view"], t["href"]) for t in tabs] == [("news", "#main"), ("map", "#chart")]
    assert tabs[0].get_text(" ", strip=True) == "News 5"
    assert re.fullmatch(r"Map · \d+ ships", tabs[1].get_text(" ", strip=True))  # the sample day has ships
    assert tabs[0]["aria-current"] == "true" and not tabs[1].has_attr("aria-current")


def block(media):
    """The CSS inside every `@media <media> {` block, joined."""
    parts, start = [], 0
    while (i := CSS.find(f"@media {media} {{", start)) != -1:
        depth, j = 0, CSS.index("{", i)
        for k in range(j, len(CSS)):
            depth += {"{": 1, "}": -1}.get(CSS[k], 0)
            if depth == 0:
                parts.append(CSS[j:k])
                break
        start = k
    return "\n".join(parts)


def test_the_switch_is_hidden_on_a_laptop_and_shown_only_on_a_phone_with_javascript():
    assert re.search(r"\.view-switch \{\s*display: none;", CSS)              # base: hidden
    phone = block("(max-width: 40rem)")
    assert re.search(r"\.js \.view-switch \{\s*display: grid;", phone)        # a phone with JavaScript
    assert ".view-switch" not in block("(min-width: 40rem)")


def test_the_map_view_fills_the_screen_and_hides_the_news_but_not_the_footer():
    phone = block("(max-width: 40rem)")
    assert re.search(r"\.view-map main > :not\(\.stage\)", phone)
    assert re.search(r"\.view-map \.panel > :not\(\.panel-head\)", phone)
    assert re.search(r"\.js \.chart-map \{[^}]*height: calc\(100svh - ", phone)
    assert "site-footer" not in re.sub(r"/\*.*?\*/", "", phone, flags=re.S)  # the footer always shows


def test_the_map_view_hides_the_two_small_lines_but_keeps_the_date():
    # Owner, #180 review: "Morning brief · No. …" and "Published …" go in the Map view; the date stays.
    phone = block("(max-width: 40rem)")
    rule = re.search(r"\.view-map \.panel-head \.kicker,\s*\.view-map \.panel-head \.publication \{\s*display: none;", phone)
    assert rule
    assert not re.search(r"\.view-map[^{]*#brief-title[^{]*\{\s*display: none", phone)


def test_the_map_fills_the_screen_down_to_the_bottom_in_the_map_view():
    # Header bar + date and switch + map = one screen; the legend and footer come after, by scrolling.
    phone = block("(max-width: 40rem)")
    # Not while the chart is full screen or expanded: then it fills the whole screen (#134; the input
    # check caught "expanded: chart 390 × 549" in the #180 review run).
    rule = re.search(r"\.view-map \.stage:not\(\.stage-empty\) \.chart-frame:not\(\.is-full\) \.chart-map \{([^}]*)\}", phone)
    assert rule and "height: calc(100svh - var(--topbar-h) - var(--view-head-h, 11rem))" in rule.group(1)
    assert "max-height: none" in rule.group(1)
    assert not re.search(r"\.view-map \.stage:not\(\.stage-empty\) \{[^}]*height: calc\(100svh", phone)  # no screen-tall stage
    assert not re.search(r"\.view-map [^{,]*(?<!\.is-full\) )\.chart-map \{[^}]*height", phone)  # every Map-view height spares the full chart
    # site.js measures the date and switch after every view change and on resize, before Leaflet does.
    assert 'setProperty("--view-head-h"' in SITE_JS
    assert re.search(r'addEventListener\("resize", measureHead\)', SITE_JS)


MAP_JS = (ROOT / "static" / "map.js").read_text(encoding="utf-8")


def test_in_the_map_view_a_swipe_on_the_map_moves_the_map():
    # Owner, #180 review: keep the swipe moving the map in the Map view; the #134 rule (a vertical
    # swipe scrolls the page when the chart can't move) stays for the stacked page and the laptop.
    start = MAP_JS.index('el.addEventListener("touchstart", function (event) {')
    body = MAP_JS[start:MAP_JS.index("}, { capture: true, passive: true });", start)]
    assert re.search(r'if \(document\.documentElement\.classList\.contains\("view-map"\)\) return;', body)


def test_the_input_check_swipes_outside_the_map_to_reach_the_footer():
    tool = (ROOT / "tools" / "check_map_input.mjs").read_text(encoding="utf-8")
    assert "Phone, Map view: vertical swipe on the map (finger up 240 px)" in tool
    assert "Phone, Map view: swipe on the date above the map until the footer shows" in tool


def test_in_the_news_view_the_chart_stays_laid_out_off_screen():
    phone = block("(max-width: 40rem)")
    rule = re.search(r"\.view-news \.stage \.chart \{([^}]*)\}", phone)
    assert rule
    assert "display: none" not in rule.group(1)          # Leaflet needs its size
    assert "position: absolute" in rule.group(1) and "visibility: hidden" in rule.group(1)


def test_the_view_lives_in_the_address_only():
    assert 'location.hash === "#map"' in SITE_JS
    assert "history.replaceState" in SITE_JS
    code = re.sub(r"/\*.*?\*/|//[^\n]*", "", SITE_JS, flags=re.S)  # comments may say "no cookies"
    assert "localStorage" not in code and "sessionStorage" not in code and "cookie" not in code
    assert re.search(r'matchMedia\("\(max-width: 40rem\)"\)', SITE_JS)   # phones only
    assert 'dispatchEvent(new Event("resize"))' in SITE_JS                  # Leaflet measures the chart again


def test_the_tools_open_the_map_view_on_a_phone():
    for tool in ("measure_speed.mjs", "check_map_input.mjs"):
        text = (ROOT / "tools" / tool).read_text(encoding="utf-8")
        assert '.view-tab[data-view="map"]' in text, tool


def test_the_spec_records_the_switch():
    assert "**News | Map switch on a phone** *(#179" in SPEC
    assert "map fills the screen down to the bottom" in SPEC and "swipe on the map moves the map" in SPEC
