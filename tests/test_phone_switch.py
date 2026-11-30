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


def test_the_map_view_fits_the_screen_under_the_date_and_switch():
    # The stage is one screen tall (less the header bar); the map takes what the date and switch leave,
    # so its buttons never run past the bottom of the screen. A quiet day keeps its small map.
    phone = block("(max-width: 40rem)")
    stage = re.search(r"\.view-map \.stage:not\(\.stage-empty\) \{([^}]*)\}", phone)
    assert stage and "height: calc(100svh - var(--topbar-h))" in stage.group(1) and "flex-direction: column" in stage.group(1)
    assert re.search(r"\.view-map \.stage:not\(\.stage-empty\) \.chart-frame \{[^}]*flex: 1", phone)
    assert re.search(r"\.view-map \.stage:not\(\.stage-empty\) \.chart-map \{[^}]*height: 100%", phone)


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
