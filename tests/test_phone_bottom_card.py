"""Phone redesign, PR 4 (#179, option A, owner 1 Dec 2026): the bottom item card, controls clear of the numbers.

- On a phone (40 rem or narrower) a selected item no longer opens as a popup over the chart: it shows in
  a card along the chart's bottom edge (`.chart-sheet`), with "‹ Prev", "Open item" and "Next ›". The
  chart flies so the number lands above the card, and the card shows after the landing. It never
  pans the chart (closes #154) and is always inside the chart (closes #163). A selection from outside
  the chart ("Show on chart") opens it too, since on a phone the card is the only place the item shows.
- "‹ Prev" / "Next ›" go to the previous or next item that has a place on the chart; "Open item" goes back
  to the News view with that item's card open (site.js).
- The chart's buttons (and the credits) move up above the card while it is open (`--sheet-h`).
- The controls column at the bottom right is kept clear of the numbers on a phone: the opening view and
  the labels leave it free (`controlsRoom`).
- Fix found while building this (live since #190): in a phone's News view, a tap on a folded card's top
  row no longer also selects the item on the hidden chart, which scrolled the page up.
- The laptop keeps the popup; nothing changes there.
"""

import json
import re
import shutil
import subprocess
from pathlib import Path

from test_phone_switch import block

ROOT = Path(__file__).resolve().parent.parent
PINS_JS = ROOT / "static" / "pins.js"
MAP_JS = (ROOT / "static" / "map.js").read_text(encoding="utf-8")
SITE_JS = (ROOT / "static" / "site.js").read_text(encoding="utf-8")
CSS = (ROOT / "static" / "style.css").read_text(encoding="utf-8")
SPEC = (ROOT / "docs" / "SPEC.md").read_text(encoding="utf-8")
SHOTS = (ROOT / "tools" / "compare_screenshots.mjs").read_text(encoding="utf-8")
NODE = shutil.which("node")

ITEM = {"severity": "high", "title": "Invented <bridge> closure", "summary": "An invented summary.",
        "url": "https://example.com/a", "translate_url": None, "credit": None, "note": None}


def card(*args):
    script = (
        "const fs = require('fs'), vm = require('vm'); const ctx = {};"
        f"vm.runInNewContext(fs.readFileSync({json.dumps(str(PINS_JS))}, 'utf8'), ctx);"
        f"console.log(JSON.stringify(ctx.HavenPins.cardHtml(...{json.dumps(list(args))})));"
    )
    done = subprocess.run([NODE, "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


# --- the card's content, in Node ------------------------------------------------------------------------


def test_the_laptop_popup_is_unchanged():
    html = card(ITEM, 2)
    assert "Full item ↓" in html and "chart-card-nav" not in html


def test_the_bottom_card_has_prev_open_item_and_next():
    html = card(ITEM, 2, {"prev": 1, "next": 3})
    nav = html[html.index('class="chart-card-nav"'):]
    assert re.search(r'<button type="button" class="btn" data-action="card-step" data-rank="1"[^>]*>‹ Prev</button>', nav)
    assert re.search(r'<a class="btn" href="#item-2" data-action="open-item" data-rank="2">Open item</a>', nav)
    assert re.search(r'<button type="button" class="btn" data-action="card-step" data-rank="3"[^>]*>Next ›</button>', nav)
    assert "Full item ↓" not in html                       # "Open item" takes its place
    assert "Invented &lt;bridge&gt; closure" in html        # still escaped


def test_at_either_end_the_step_button_is_disabled():
    first = card(ITEM, 1, {"prev": None, "next": 2})
    assert re.search(r'<button type="button" class="btn" data-action="card-step" disabled[^>]*>‹ Prev</button>', first)
    last = card(ITEM, 5, {"prev": 4, "next": None})
    assert re.search(r'<button type="button" class="btn" data-action="card-step" disabled[^>]*>Next ›</button>', last)


# --- the chart (map.js) ---------------------------------------------------------------------------------


def test_on_a_phone_the_card_is_the_bottom_card_not_the_popup():
    assert 'var phoneView = window.matchMedia("(max-width: 40rem)")' in MAP_JS
    assert "if (phoneView.matches) return showSheet(rank);" in MAP_JS
    assert re.search(r'L\.DomUtil\.create\("div", "chart-sheet chart-card"', MAP_JS)   # outside clicks keep it open
    assert 'style.setProperty("--sheet-h"' in MAP_JS
    assert '"card-step"' in MAP_JS


def test_the_chart_flies_so_the_number_lands_above_the_card():
    assert "function sheetPadding(rank)" in MAP_JS
    # Whenever the card opens (from the chart, or "Show on chart" on a phone), the landing leaves room for it.
    assert re.search(r"withCard \? \(phoneView\.matches \? sheetPadding\(rank\) : cardPadding\(rank\)\) : null", MAP_JS)


def test_a_selection_from_outside_the_chart_opens_the_bottom_card_on_a_phone():
    assert re.search(r"var withCard = options\.fromChart \|\| \(phoneView\.matches && !options\.quiet\);", MAP_JS)


def test_the_controls_column_is_kept_clear_of_the_numbers_on_a_phone():
    assert "function controlsRoom()" in MAP_JS
    assert re.search(r"NUM_HALF \+ 6 \+ controlsRoom\(\)", MAP_JS)                     # the opening view
    assert re.search(r"right: controlsRoom\(\) \+ NUM_HALF \+ 6", MAP_JS)              # a flight's landing


def test_the_labels_keep_the_whole_chart_so_a_number_stays_on_its_place():
    # A narrower room for the labels nudged number 1 up to 125 px off its place in the expanded chart
    # (speed run 46664160924, "Phone, expanded chart: tap item 1's number"): the labels keep the chart.
    free = MAP_JS[MAP_JS.index("function freeChart() {"):][:300]
    assert "right: size.x, bottom: size.y" in free and "controlsRoom" not in free


def test_a_tap_on_a_card_in_the_phones_news_view_does_not_select_on_the_hidden_chart():
    part = MAP_JS[MAP_JS.index("// A click anywhere on an item card"):][:400]
    assert 'document.documentElement.classList.contains("view-news")' in part


def test_open_item_goes_back_to_the_news_with_that_card_open():
    assert re.search(r'closest\(\'\[data-action="open-item"\]\'\)', SITE_JS)
    assert 'show("news", true)' in SITE_JS


def test_the_bottom_card_is_styled_only_on_a_phone():
    phone = block("(max-width: 40rem)")
    sheet = re.search(r"\.chart-sheet \{([^}]*)\}", phone)
    assert sheet and "position: absolute" in sheet.group(1) and "bottom: 0" in sheet.group(1)
    assert re.search(r"\.chart-frame\.has-sheet \.leaflet-bottom \{[^}]*bottom: var\(--sheet-h", phone)
    assert re.search(r"\.chart-card-nav \{[^}]*grid-template-columns: repeat\(3, minmax\(0, 1fr\)\)", phone)
    assert "chart-sheet" not in block("(min-width: 40rem)")


def test_the_screenshot_tool_shows_the_bottom_card():
    for words in ("bottom-card", "card-step", "open-item", "top row of a folded card"):
        assert words in SHOTS, words


def test_the_spec_records_the_bottom_card():
    assert "**Bottom item card on a phone** *(#179" in SPEC


# --- the speed run and the input check see the bottom card (speed run 46664160924 showed "–" and "no card") --

MEASURE = (ROOT / "tools" / "measure_speed.mjs").read_text(encoding="utf-8")
INPUT = (ROOT / "tools" / "check_map_input.mjs").read_text(encoding="utf-8")


def test_the_speed_run_times_the_bottom_card_after_the_flight():
    assert ".chart-sheet:not([hidden]):not(.chart-sheet-measure)" in MEASURE
    assert '"chart-sheet chart-sheet-measure"' in MAP_JS                     # the hidden copy is not the card


def test_the_input_check_measures_the_bottom_card_too():
    assert INPUT.count(".chart-sheet.chart-card:not([hidden])") >= 2         # the bars check and the expanded chart


def test_a_closed_bottom_card_is_empty():
    hide = MAP_JS[MAP_JS.index("function hideSheet() {"):][:300]
    assert 'sheet.innerHTML = "";' in hide


def test_the_input_check_follows_a_number_against_its_true_place():
    # The check read the number's place as a map point at the start of the flight; when the flight
    # zooms (now it does on a phone), a number that stays 62 px beside its pin looked 472 px off
    # (diagnosis on #191). It now measures the number against the item's own place, in pixels.
    follow = INPUT[INPUT.index("async function followNumber"):][:2500]
    assert 'getElementById("map-data")' in follow
    assert "f.offset" in follow
