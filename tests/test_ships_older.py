"""A ship snapshot from an earlier day is labelled wherever its ships are shown (3 Dec 2026, owner).

On 3 Dec the ship read failed (aisstream.io), so the 3 Dec brief shows the 2 Dec snapshot, copied
by hand with a correction note. Every place that shows those ships (phone chip, laptop status list,
map, Ships dial, ship list, archive) says where they are from, so they never look like today's.
The pipeline never does this by itself: a failed read is still "No data" (test_ais.py)."""

from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

import pytest

from test_render_real import make_brief, render_days, switch_ships_on, text_of

ROOT = Path(__file__).resolve().parent.parent
BRIEFS = ROOT / "data" / "briefs"
FAILURE = {"source": "Ship positions (aisstream.io)", "error": "The read operation timed out"}
LINE = "Ship positions from Wed 2 Dec, 09:19 · today's ship read failed (aisstream.io)"


def dec2_ships() -> dict:
    return json.loads((BRIEFS / "2026-12-02.json").read_text(encoding="utf-8"))["ships"]


def dec3(ships, failures=(FAILURE,)) -> dict:
    brief = make_brief("2026-12-03", ships=ships)
    brief["build"]["failures"] = list(failures)
    return brief


def between(html: str, start: str, end: str) -> str:
    begin = html.index(start)
    return html[begin:html.index(end, begin)]


@pytest.fixture
def page(tmp_path, monkeypatch):
    switch_ships_on(monkeypatch)
    return render_days(tmp_path, dec3(dec2_ships()))["2026-12-03"]


def test_the_phone_chip_says_where_the_ships_are_from(page):
    assert LINE in text_of(between(page, '<ul class="status-chips"', "</ul>"))


def test_the_laptop_status_list_says_where_the_ships_are_from(page):
    assert LINE in text_of(between(page, '<ul class="panel-status"', "</ul>"))


def test_the_map_says_where_the_ships_are_from(page):
    chart = between(page, '<div class="chart-frame">', '<div class="chart-legend">')
    assert "chart-note-older" in chart
    assert LINE in text_of(chart)


def test_the_ships_dial_says_where_the_ships_are_from(page):
    assert LINE in text_of(between(page, 'id="dial-ships"', "</section>"))


def test_the_ship_list_says_where_the_ships_are_from(page):
    assert LINE in text_of(between(page, '<section class="wrap ship-list"', "</summary>"))


def test_the_archive_says_where_the_ships_are_from(tmp_path, monkeypatch):
    switch_ships_on(monkeypatch)
    render_days(tmp_path, dec3(dec2_ships()))
    archive = text_of((tmp_path / "site" / "archive.html").read_text(encoding="utf-8"))
    assert "116 ships, from Wed 2 Dec" in archive


def test_without_a_failure_line_it_says_only_when(tmp_path, monkeypatch):
    switch_ships_on(monkeypatch)
    text = text_of(render_days(tmp_path, dec3(dec2_ships(), failures=()))["2026-12-03"])
    assert "Ship positions from Wed 2 Dec, 09:19" in text
    assert "read failed" not in text


def test_a_snapshot_from_the_same_day_has_no_label(tmp_path, monkeypatch):
    switch_ships_on(monkeypatch)
    brief = make_brief("2026-12-02", ships=dec2_ships())
    html = render_days(tmp_path, brief)["2026-12-02"]
    assert "Ship positions from" not in html and "chart-note-older" not in html
    archive = text_of((tmp_path / "site" / "archive.html").read_text(encoding="utf-8"))
    assert "116 ships" in archive and "ships, from" not in archive


# --- the stored 3 Dec brief: the one-off copy ---------------------------------------------------------


def stored(day: str) -> dict:
    return json.loads((BRIEFS / f"{day}.json").read_text(encoding="utf-8"))


def test_the_3_dec_brief_has_the_2_dec_snapshot_unchanged():
    assert stored("2026-12-03")["ships"] == stored("2026-12-02")["ships"]
    assert stored("2026-12-03")["ships"]["snapshot_start"] == "2026-12-02T09:19:40+01:00"


def test_the_3_dec_brief_keeps_its_failure_line_and_has_one_correction():
    brief = stored("2026-12-03")
    assert FAILURE in brief["build"]["failures"]
    [correction] = brief["corrections"]
    assert correction["at"].startswith("2026-12-03T")
    assert "2 Dec" in correction["note"] and "\n" not in correction["note"]


def test_the_real_3_dec_page_has_the_label(tmp_path, monkeypatch):
    switch_ships_on(monkeypatch)
    assert LINE in text_of(render_days(tmp_path, stored("2026-12-03"))["2026-12-03"])


def test_no_other_brief_shows_ships_from_another_day():
    # A one-off for 3 Dec 2026 (owner): no automatic fallback, so no other brief has an older snapshot.
    for path in sorted(BRIEFS.glob("*.json")):
        ships = json.loads(path.read_text(encoding="utf-8")).get("ships")
        if ships and path.stem != "2026-12-03":
            assert ships["snapshot_start"][:10] == path.stem, path.name


def test_the_snapshot_times_keep_their_space(page):
    # "Snapshot 09:19–09:29", not "Snapshot09:19" (a slip in this change, caught by the screenshots).
    assert '<span>Snapshot <time datetime="2026-12-02T09:19:40+01:00">' in page
    assert "Snapshot<time" not in page
