"""Ships: no "null" or "None" on the page; the AIS destination cleaned, hidden when there is none (#185).

Owner, 30 Nov 2026, on the pages with real ships:
1. Empty ship fields reached the reader as the words "None" (the ship table) and "null" (the ship
   popup). Every field that can be empty shows "—" in the table and is left out of the popup.
2. The destination said "Unknown" for every ship: the adapter stored the AIS text but never cleaned
   it. Now `ais.clean_destination` turns it into a readable port name (codes from a fixed table, never
   a guess), and a ship with no readable destination has no destination line at all.

All ships here are invented.
"""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from bs4 import BeautifulSoup

from haven import ais, render
from test_render_real import make_brief
from test_ship_snapshot import preview_html, snapshot, vessel

ROOT = Path(__file__).resolve().parent.parent
PINS_JS = ROOT / "static" / "pins.js"
MAP_JS = (ROOT / "static" / "map.js").read_text(encoding="utf-8")
DAY = (ROOT / "templates" / "day.html").read_text(encoding="utf-8")
SPEC = (ROOT / "docs" / "SPEC.md").read_text(encoding="utf-8")
NODE = shutil.which("node")
EMPTY_WORDS = re.compile(r"\b(null|None|undefined|NaN)\b")

# A ship with every optional field empty, as a real AIS morning can send it.
EMPTY = vessel(name="Invented Empty", flag=None, area=None, place=None, length_m=None, speed_kn=None,
               status="underway", heading=None, destination_raw=None, destination=None)


def visible_text_and_attributes(html: str) -> str:
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style"]):
        tag.extract()
    attributes = [str(v) for tag in soup.find_all(True) for k, v in tag.attrs.items() if k not in ("class", "style")]
    return soup.get_text(" ") + " " + " ".join(attributes)


# --- 1. no empty word on any page --------------------------------------------------------------------


def test_no_page_of_the_sample_site_says_null_none_or_undefined(tmp_path):
    render.render_site(ROOT / "data" / "sample" / "briefs", tmp_path / "site")
    render.render_site(ROOT / "data" / "sample" / "briefs", tmp_path / "layer", preview_ships=True)
    pages = sorted((tmp_path / "site").rglob("*.html")) + sorted((tmp_path / "layer").rglob("*.html"))
    assert len(pages) > 5
    for page in pages:
        found = EMPTY_WORDS.findall(visible_text_and_attributes(page.read_text(encoding="utf-8")))
        assert not found, (page.name, found)


@pytest.mark.parametrize("layer", [True, False], ids=["ship layer", "sample ships"])
def test_a_ship_with_every_optional_field_empty_shows_no_empty_word(tmp_path, layer, monkeypatch):
    brief = make_brief(sample=True, ships=snapshot(EMPTY, vessel(name="Invented Full", destination_raw="NLRTM",
                                                                    destination="Rotterdam")))
    if layer:
        html = preview_html(tmp_path, brief)
    else:
        briefs = tmp_path / "briefs"
        briefs.mkdir()
        (briefs / f"{brief['date']}.json").write_text(json.dumps(brief), encoding="utf-8")
        render.render_site(briefs, tmp_path / "site")
        html = (tmp_path / "site" / "days" / f"{brief['date']}.html").read_text(encoding="utf-8")
    text = visible_text_and_attributes(html)
    assert not EMPTY_WORDS.findall(text)
    assert "Unknown" not in text


def test_the_ship_table_shows_a_dash_for_an_empty_field(tmp_path):
    html = preview_html(tmp_path, make_brief(sample=True, ships=snapshot(EMPTY)))
    row = BeautifulSoup(html, "html.parser").select_one(".ship-list tbody tr")
    cells = [td.get_text(" ", strip=True) for td in row.find_all("td")]
    assert cells == ["Container ship", "Under way", "—", "—", "—", "—"]   # the name is the row's <th>


def test_the_ship_table_has_no_flag_column(tmp_path):
    # AIS static data carries no flag and no ship ID is kept, so real ships never had one (owner, #186).
    html = preview_html(tmp_path, make_brief(sample=True, ships=snapshot(vessel())))
    table = BeautifulSoup(html, "html.parser").select_one(".ship-list table")
    assert [th.get_text(strip=True) for th in table.select("thead th")] == [
        "Ship", "Type", "Status", "Place", "Destination", "AIS text", "Length"]
    assert "flag_name" not in DAY[DAY.index('class="wrap ship-list"'):]


def test_the_template_never_says_unknown_or_blank_for_a_ship():
    table = DAY[DAY.index('class="wrap ship-list"'):]
    assert 'or "Unknown"' not in table and '"(blank)"' not in table


# --- the popup, in Node --------------------------------------------------------------------------------


def popup(ship: dict) -> str:
    script = (
        "const fs = require('fs'), vm = require('vm'); const ctx = {};"
        f"vm.runInNewContext(fs.readFileSync({json.dumps(str(PINS_JS))}, 'utf8'), ctx);"
        f"console.log(JSON.stringify(ctx.HavenPins.shipPopupHtml({json.dumps(ship)})));"
    )
    done = subprocess.run([NODE, "-e", script], capture_output=True, text=True, timeout=30)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_the_popup_of_an_empty_ship_leaves_out_what_it_does_not_know():
    html = popup({"name": "Invented Empty", "type_label": "Container ship", "status": "underway",
                  "status_label": "Under way", "speed_kn": None, "length_m": None, "flag_name": None,
                  "area": None, "place_label": None, "destination": None, "destination_raw": None})
    text = re.sub(r"<[^>]+>", " ", html)
    assert not EMPTY_WORDS.findall(text)
    assert "Destination" not in text and "Unknown" not in text and "Area" not in text
    assert "Invented Empty" in text and "Container ship" in text and "Under way" in text
    assert " m " not in text and " kn" not in text


def test_the_popup_of_a_full_ship_says_everything():
    html = popup({"name": "Invented <Star>", "type_label": "Tanker", "status": "underway", "status_label": "Under way",
                  "speed_kn": 11.5, "length_m": 182, "flag_name": "Netherlands", "area": None,
                  "place_label": "Botlek", "destination": "Rotterdam", "destination_raw": "NL RTM"})
    text = re.sub(r"<[^>]+>", " ", html)
    for words in ("Invented &lt;Star&gt;", "Tanker", "182 m", "Netherlands", "Under way, 11.5 kn", "Botlek",
                  "Rotterdam", "AIS: NL RTM"):
        assert words in text, words


def test_map_js_uses_the_tested_popup():
    assert "pinGeometry.shipPopupHtml(ship)" in MAP_JS
    assert ': "Unknown"' not in MAP_JS and '"(blank)"' not in MAP_JS


def test_the_ship_layer_sends_the_place_name_for_the_popup():
    assert '"place_label"' in (ROOT / "haven" / "render.py").read_text(encoding="utf-8")


# --- 2. the destination, cleaned -----------------------------------------------------------------------


@pytest.mark.parametrize("raw, clean", [
    (None, None), ("", None), ("   ", None), ("@@@@@@", None), ("123", None),
    ("NLRTM", "Rotterdam"), ("NL RTM", "Rotterdam"), ("NL_RTM", "Rotterdam"), ("nlrtm", "Rotterdam"),
    ("BEANR", "Antwerp"), ("BEANR>NLRTM", "Rotterdam"), ("ANTWERP>HAMBURG", "Hamburg"),
    ("NLEUR<>GBIMM", "Europoort – Immingham"),
    ("ROTTERDAM", "Rotterdam"),
    ("  ESSO   BELGIUM ANTWERP ", "Esso Belgium Antwerp…"),   # exactly 20: the field was full, may be cut
    ("rotterdam waalhaven", "Rotterdam Waalhaven"),
    ("XXQZQ", None), ("NL ZZZ", None), ("ZZ_QQQ>QQ QQQ", None),       # codes we can't read: never a guess
    # From the 30 Nov dry run (#185 review of the stored data):
    ("BASEL", "Basel"),                                  # a five-letter name, not a code (BA is no port country here)
    ("GBEAM", None), ("NLRTM>GBEAM", None),              # a code not in the table, also as the next port
    ("DDE", None), ("VLA-IMM-VLA", None),                # three-letter codes, not names
    ("NLTLB00124BTTVS00195", None),                      # letters and digits mixed: a reference, not a place
    ("ROTTERDAM 3E PETROHA", "Rotterdam 3e Petroha…"),   # AIS cuts at 20 characters: say it was cut
    ("ROTTERDAM 3E PETROHAVEN", "Rotterdam 3e Petrohaven"),
])
def test_the_destination_is_cleaned(raw, clean):
    assert ais.clean_destination(raw) == clean


def test_the_snapshot_stores_the_cleaned_destination_and_the_ais_text_but_no_ship_id():
    seen = ais.Ships()
    seen.add({"MessageType": "PositionReport", "MetaData": {"MMSI": 244123456, "ShipName": "INVENTED CARRIER"},
              "Message": {"PositionReport": {"Latitude": 51.95, "Longitude": 4.05, "Sog": 0.0, "TrueHeading": 90,
                                             "NavigationalStatus": 5}}})
    seen.add({"MessageType": "ShipStaticData", "MetaData": {"MMSI": 244123456},
              "Message": {"ShipStaticData": {"Type": 70, "Dimension": {"A": 150, "B": 30, "C": 10, "D": 12},
                                             "MaximumStaticDraught": 9.5, "Destination": "NL RTM@@@@"}}})
    start = end = datetime_now()
    snap = ais.snapshot(seen, start, end, load_places_safe())
    ship = snap["vessels"][0]
    assert ship["destination_raw"] == "NL RTM" and ship["destination"] == "Rotterdam"
    assert "244123456" not in json.dumps(snap)


def datetime_now():
    from datetime import datetime, timezone
    return datetime(2026, 11, 30, 5, 30, tzinfo=timezone.utc)


def load_places_safe():
    from haven.config import load_places
    return load_places()


def test_the_spec_records_the_destination_rule():
    assert "**Ship destinations** *(#185" in SPEC
