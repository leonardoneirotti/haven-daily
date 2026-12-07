"""Info boxes that fit, numbers clear of the filter bar, a full-screen view of its own (issue #220).

Found on the live site (6 Dec 2026, headless Edge, real clicks): a ship's popup always opened above the
ship and Leaflet moved the chart to make room. At the end of the chart's sheet the chart can't move
(maxBounds), so it sprang back and the box stayed cut (up to 100 px), and the popup's room ignored the
news panel, the ship filter bar and the buttons. The item card failed the same way at Anchorage 5 East,
whose number also sat under the ship filter bar. Full screen kept the smaller chart's centre and zoom.

Owner's decisions (6 Dec 2026): a box opens on the side that fits (above stays the default whenever it
fits), slid sideways if needed, clear of the panel, the bars and the buttons; numbers never under the
filter bar; full screen gets its own opening view with every ship and number inside plus padding.

The geometry is pure JavaScript in static/pins.js, run here in Node (skipped without Node). The wiring in
map.js and style.css is checked as text; tools/check_info_boxes.mjs clicks every ship and number in a
headless browser (in the speed run).
"""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PINS_JS = ROOT / "static" / "pins.js"
MAP_JS = (ROOT / "static" / "map.js").read_text(encoding="utf-8")
STYLE = (ROOT / "static" / "style.css").read_text(encoding="utf-8")
SPEC = (ROOT / "docs" / "SPEC.md").read_text(encoding="utf-8")
SPEED = (ROOT / ".github" / "workflows" / "speed.yml").read_text(encoding="utf-8")
NODE = shutil.which("node")

needs_node = pytest.mark.skipif(NODE is None, reason="Node is not installed")

# The laptop chart at 1440 x 900 as measured on the live site: the panel covers 416 px on the left
# (the free room starts 12 px right of it), the ship filter bar on top, the buttons at the bottom right.
ROOM = {"left": 428, "top": 0, "right": 1425, "bottom": 812}
FILTER_BAR = {"left": 432, "top": 16, "right": 716, "bottom": 52}
FULL_BUTTON = {"left": 1380, "top": 595, "right": 1414, "bottom": 629}
SHIP_BOX = {"w": 240, "h": 170}
GAP = 26  # from the ship's centre to the box: the popup's offset (6 px) and its tip (20 px)
MARGIN = 8


def js(expression: str):
    """Evaluate `expression` with P = the HavenPins functions from static/pins.js."""
    script = (
        "const fs = require('fs'), vm = require('vm'); const ctx = {};"
        f"vm.runInNewContext(fs.readFileSync({json.dumps(str(PINS_JS))}, 'utf8'), ctx);"
        f"const P = ctx.HavenPins; console.log(JSON.stringify({expression}));"
    )
    done = subprocess.run([NODE, "-e", script], capture_output=True, text=True, timeout=30)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def place(anchor, size=SHIP_BOX, room=ROOM, obstacles=(), gap=GAP):
    args = ", ".join(json.dumps(a) for a in (anchor, size, gap, room, list(obstacles), MARGIN))
    return js(f"P.placeBox({args})")


def box_of(placed, size=SHIP_BOX):
    return {"left": placed["left"], "top": placed["top"], "right": placed["left"] + size["w"],
            "bottom": placed["top"] + size["h"]}


def inside(box, room, margin=MARGIN):
    return (box["left"] >= room["left"] + margin and box["right"] <= room["right"] - margin
            and box["top"] >= room["top"] + margin and box["bottom"] <= room["bottom"] - margin)


def clear(box, other, margin=MARGIN):
    return (box["right"] + margin <= other["left"] or other["right"] + margin <= box["left"]
            or box["bottom"] + margin <= other["top"] or other["bottom"] + margin <= box["top"])


# ---------- Where a box opens (pins.js placeBox) ----------

@needs_node
def test_above_stays_the_default_and_is_unchanged_when_it_fits():
    placed = place({"x": 900, "y": 500})
    assert placed == {"side": "above", "left": 780, "top": 304, "tip": 120, "fits": True, "overMinor": False}


@needs_node
def test_near_the_right_edge_the_box_slides_left_and_its_tip_stays_on_the_ship():
    # MARSHAL, 6 Dec, laptop: 36 px from the chart's right edge, its box was cut by 62 px.
    placed = place({"x": 1389, "y": 500})
    assert placed["side"] == "above" and placed["fits"]
    assert inside(box_of(placed), ROOM)
    assert placed["left"] + placed["tip"] == 1389  # the tip points at the ship


@needs_node
def test_at_the_top_edge_the_box_opens_below():
    # HURON, 6 Dec, laptop full screen: 115 px below the top, its box was cut by 100 px.
    placed = place({"x": 900, "y": 100})
    assert placed["side"] == "below" and placed["fits"]
    assert placed["top"] == 100 + GAP


@needs_node
def test_a_box_never_opens_under_the_filter_bar():
    # Phone and laptop: the ship's name was under the ship filter bar (16 of 42 ships on a phone).
    placed = place({"x": 560, "y": 230}, obstacles=[FILTER_BAR])
    assert placed["fits"]
    assert clear(box_of(placed), FILTER_BAR)
    assert placed["side"] == "below"


@needs_node
def test_a_box_never_opens_under_the_news_panel():
    # KERDA, 6 Dec, laptop: half of its box was under the panel.
    placed = place({"x": 460, "y": 500})
    assert placed["side"] == "above" and placed["fits"]
    assert placed["left"] >= ROOM["left"] + MARGIN
    assert placed["left"] + placed["tip"] == 460


@needs_node
def test_a_box_slides_clear_of_a_button():
    # GRIFFIOEN, 6 Dec, laptop: its box was 23 x 28 px under the full-screen button.
    placed = place({"x": 1279, "y": 630}, obstacles=[FULL_BUTTON])
    assert placed["side"] == "above" and placed["fits"]
    assert clear(box_of(placed), FULL_BUTTON)
    assert placed["left"] + placed["tip"] == 1279


@needs_node
def test_right_then_left_when_neither_above_nor_below_fits():
    short = {"left": 0, "top": 0, "right": 600, "bottom": 300}
    right = place({"x": 100, "y": 150}, room=short)
    assert right["side"] == "right" and right["fits"]
    assert right["left"] == 100 + GAP and right["top"] + right["tip"] == 150
    left = place({"x": 500, "y": 150}, room=short)
    assert left["side"] == "left" and left["fits"]
    assert left["left"] + SHIP_BOX["w"] == 500 - GAP


@needs_node
def test_the_tip_never_leaves_the_box():
    for x in (440, 600, 1000, 1410):
        placed = place({"x": x, "y": 500})
        assert 16 <= placed["tip"] <= SHIP_BOX["w"] - 16, (x, placed)


@needs_node
def test_when_nothing_fits_the_box_still_starts_inside_the_room():
    tiny = {"left": 0, "top": 0, "right": 200, "bottom": 150}
    placed = place({"x": 100, "y": 75}, room=tiny)
    assert placed["fits"] is False
    assert placed["left"] >= MARGIN and placed["top"] >= MARGIN


# A phone's chart (390 x 549 in the Map view): the filter bar on top, the attribution and the scale bar
# along the bottom, the buttons on the right. The box check in Actions (7 Dec 2026) found 5 ship popups
# where no side had room clear of all of them: 4 covered the attribution or the scale bar and 1 the
# zoom buttons. The attribution and the scale bar may be covered while a box is open; the buttons and
# the bars never.
PHONE_ROOM = {"left": 0, "top": 0, "right": 390, "bottom": 549}
PHONE_BAR = {"left": 8, "top": 8, "right": 382, "bottom": 52}
PHONE_BUTTONS = {"left": 346, "top": 372, "right": 382, "bottom": 500}
PHONE_ATTRIBUTION = {"left": 110, "top": 531, "right": 390, "bottom": 549}
PHONE_SCALE = {"left": 8, "top": 515, "right": 90, "bottom": 541}
PHONE_BOX = {"w": 240, "h": 250}


def place_phone(anchor):
    args = ", ".join(json.dumps(a) for a in (anchor, PHONE_BOX, GAP, PHONE_ROOM, [PHONE_BAR, PHONE_BUTTONS], MARGIN,
                                              [PHONE_ATTRIBUTION, PHONE_SCALE]))
    return js(f"P.placeBox({args})")


@needs_node
def test_on_a_phone_a_box_may_cover_the_attribution_when_nothing_else_has_room():
    placed = place_phone({"x": 190, "y": 262})  # above: under the filter bar; below: over the attribution
    box = box_of(placed, PHONE_BOX)
    assert placed["fits"] and placed["side"] == "below" and placed["overMinor"] is True
    assert inside(box, PHONE_ROOM) and clear(box, PHONE_BAR) and clear(box, PHONE_BUTTONS)


@needs_node
def test_a_box_that_fits_clear_of_everything_is_placed_as_before():
    placed = place_phone({"x": 190, "y": 345})  # above fits clear of the bar and of the bottom strip
    assert placed["side"] == "above" and placed["fits"] and placed["overMinor"] is False
    assert placed == dict(place({"x": 190, "y": 345}, size=PHONE_BOX, room=PHONE_ROOM,
                                obstacles=[PHONE_BAR, PHONE_BUTTONS, PHONE_ATTRIBUTION, PHONE_SCALE]), overMinor=False)


@needs_node
def test_a_box_never_covers_the_buttons_even_on_the_second_try():
    for x in range(30, 345, 15):
        for y in range(70, 510, 15):
            placed = place_phone({"x": x, "y": y})
            if placed["fits"]:
                box = box_of(placed, PHONE_BOX)
                assert clear(box, PHONE_BAR) and clear(box, PHONE_BUTTONS), (x, y, placed)


def test_map_js_lets_boxes_cover_only_the_attribution_and_the_scale_bar():
    room = map_function("boxRoom")
    assert "minor: chartBoxes(\".leaflet-control-attribution, .leaflet-control-scale\")" in room
    assert ".leaflet-control:not(.leaflet-control-attribution):not(.leaflet-control-scale)" in room
    assert "free.obstacles, BOX_MARGIN, free.minor)" in map_function("placePopup")


@needs_node
def test_every_ship_near_any_edge_gets_a_box_inside_the_room_and_clear_of_the_bars():
    # Every 70 x 60 px of the laptop chart from 32 px right of the panel (a ship closer than that is
    # half under the panel) down to 40 px above the bottom edge (the attribution strip), except a ship within 24 px of a bar or a button: it is (nearly) under it,
    # so it can't be clicked, and no box could point at it.
    obstacles = [FILTER_BAR, FULL_BUTTON]
    near = lambda x, y, o: o["left"] - 24 <= x <= o["right"] + 24 and o["top"] - 24 <= y <= o["bottom"] + 24  # noqa: E731
    for x in range(460, 1420, 70):
        for y in range(10, 773, 60):
            if any(near(x, y, o) for o in obstacles):
                continue
            placed = place({"x": x, "y": y}, obstacles=obstacles)
            box = box_of(placed)
            assert placed["fits"], (x, y, placed)
            assert inside(box, ROOM), (x, y, placed)
            assert all(clear(box, o) for o in obstacles), (x, y, placed)


# ---------- Numbers clear of the filter bar (pins.js clearOfBars) ----------

LAPTOP_CHART = {"left": 416, "top": 0, "right": 1425, "bottom": 812}


@needs_node
def test_a_number_under_the_filter_bar_moves_down_below_it():
    # Anchorage 5 East, laptop: its number was nudged 4 px from the top edge, under the filter bar.
    number = {"left": 462, "top": 4, "right": 612, "bottom": 40}
    dy = js(f"P.clearOfBars({json.dumps(number)}, {{x: 480, y: 22}}, {json.dumps(LAPTOP_CHART)}, "
            f"{json.dumps([FILTER_BAR])}, 4)")
    assert dy == FILTER_BAR["bottom"] + 4 - number["top"]


@needs_node
def test_a_number_beside_the_filter_bar_stays_where_it_is():
    number = {"left": 800, "top": 4, "right": 950, "bottom": 40}
    assert js(f"P.clearOfBars({json.dumps(number)}, {{x: 818, y: 22}}, {json.dumps(LAPTOP_CHART)}, "
              f"{json.dumps([FILTER_BAR])}, 4)") == 0


@needs_node
def test_a_place_off_the_chart_is_not_pulled_in():
    number = {"left": 462, "top": -40, "right": 612, "bottom": -4}
    assert js(f"P.clearOfBars({json.dumps(number)}, {{x: 480, y: -22}}, {json.dumps(LAPTOP_CHART)}, "
              f"{json.dumps([FILTER_BAR])}, 4)") == 0


# ---------- The wiring in map.js ----------

def map_function(name: str) -> str:
    start = MAP_JS.index(f"function {name}(")
    end = MAP_JS.find("\n  }\n", start)
    return MAP_JS[start:end]


def test_ship_popups_and_item_cards_no_longer_move_the_chart():
    assert re.search(r"bindPopup\(shipPopup\(ship\), \{[^}]*autoPan: false", MAP_JS)
    card = map_function("showCard")
    assert "autoPan: false" in card
    assert "autoPanPadding" not in MAP_JS


def test_both_kinds_of_box_are_placed_by_place_box_on_open():
    placing = map_function("placePopup")
    assert "pinGeometry.placeBox(" in placing
    assert "popupopen" in MAP_JS and "placePopup(" in MAP_JS
    # Public API only: the popup's offset option and update(), no Leaflet internals (decision 6).
    assert "options.offset" in placing and ".update()" in placing


def test_placing_a_box_can_not_set_off_another_placement():
    # Owner's question (7 Dec 2026): could a reposition trigger another reposition, forever? A box is
    # placed only on "popupopen", and the move uses Leaflet's update(), which in the bundled 1.9.4 fires
    # "contentupdate" and never "popupopen" (that fires once, when the popup is added to the map).
    assert MAP_JS.count("placePopup(event.popup)") == 1
    assert re.search(r'map\.on\("popupopen", function \(event\) \{ placePopup\(event\.popup\); \}\);', MAP_JS)
    leaflet = (ROOT / "static" / "vendor" / "leaflet" / "leaflet.js").read_text(encoding="utf-8")
    start = leaflet.index('update:function(){this._map&&(this._container.style.visibility="hidden"')
    update = leaflet[start:leaflet.index("},getEvents:", start)]
    assert "popupopen" not in update and "_updateContent()" in update
    content = leaflet[leaflet.index("_updateContent:function(){"):]
    content = content[:content.index("},_updatePosition:")]
    assert 'this.fire("contentupdate")' in content and "popupopen" not in content
    # Both of Leaflet's "popupopen" (on the map, and on the ship or number the popup belongs to) are in
    # the popup's onAdd, when it is added to the map.
    add = leaflet[leaflet.index('onAdd:function(t){Ei.prototype.onAdd.call(this,t),t.fire("popupopen"'):]
    add = add[:add.index("},onRemove:")]
    assert leaflet.count('fire("popupopen"') == add.count('fire("popupopen"') == 2


def test_no_name_is_declared_twice_at_the_top_of_map_js():
    # The bug the box check found in Actions (7 Dec 2026): `var sheet` was the chart's bounds (top of
    # map.js) and again the phone's bottom card (null until a card opens). One function, one variable:
    # by the time full screen opened, `sheet` was null, afterResize threw in getBoundsZoom(null) and
    # full screen kept the old zoom, with empty bands. Each top-level name must mean one thing.
    names = re.findall(r"(?m)^  (?:var|function) ([A-Za-z_$][\w$]*)", MAP_JS)
    twice = sorted({name for name in names if names.count(name) > 1})
    assert twice == []
    assert "map.setMinZoom(map.getBoundsZoom(sheetBounds, true));" in MAP_JS  # in afterResize too


@needs_node
def test_when_no_side_fits_the_choice_is_made_once_and_never_flips():
    # placeBox tries each side once, in a fixed order, and returns: the same question gives the same
    # answer, so there is nothing to flip between.
    tiny = {"left": 0, "top": 0, "right": 200, "bottom": 150}
    answers = js("[1, 2, 3].map(() => P.placeBox({x: 100, y: 75}, {w: 240, h: 170}, 26, "
                 f"{json.dumps(tiny)}, [], 8))")
    assert answers[0] == answers[1] == answers[2] and answers[0]["fits"] is False


def test_the_room_keeps_clear_of_the_panel_the_bars_and_the_buttons():
    room = map_function("boxRoom")
    assert "panelCover()" in room
    for selector in (".chart-filter", ".chart-focus", ".leaflet-control", ".chart-close", ".chart-legend"):
        assert selector in room, selector


def test_the_markers_keep_clear_of_the_filter_bar():
    assert "bars" in map_function("freeChart")
    assert "pinGeometry.clearOfBars(" in map_function("placeMarker")


def test_full_screen_gets_its_own_opening_view():
    resize = map_function("afterResize")
    assert "setMinZoom(" in resize           # the smallest zoom for the new size: no empty bands
    assert "atHome" in resize and "goHome(false)" in resize  # only when the chart shows its opening view
    view = map_function("fullView")
    for part in ("ships", "data.callouts", "paddingTopLeft", "paddingBottomRight"):
        assert part in view, part
    assert "isFull()" in map_function("homeView") and "fullView(" in map_function("homeView")


# ---------- The tip on every side (style.css) ----------

def test_the_tip_points_at_the_ship_or_number_on_every_side():
    for side in ("is-below", "is-left", "is-right"):
        assert re.search(rf"\.leaflet-popup\.{side} \.leaflet-popup-tip-container", STYLE), side
    assert "var(--tip" in STYLE


# ---------- Checked in the speed run, recorded in the spec ----------

def test_the_speed_run_clicks_every_ship_and_number_before_and_after():
    assert "tools/check_info_boxes.mjs" in SPEED


def test_the_spec_records_the_fix():
    assert "#220" in SPEC
    assert "placeBox" in SPEC and "clearOfBars" in SPEC
