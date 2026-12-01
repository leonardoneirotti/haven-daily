"""Ships on for the live site (issue #177, owner 30 Nov 2026).

- `config/site.toml`: `ships = true`, with `ships_permission` = aisstream.io's written reply of 29 Nov
  (docs/permissions/2026-11-29-aisstream.md). The morning job then reads about 10 minutes of AIS.
- A day says "No ship data" / "The AIS snapshot failed" only when its brief **tried** to read ships: it
  has ships, or a failure line from the ship step (hard rule 9). Briefs written before ships existed
  (23 and 25 Nov) show nothing about ships, as before; with the switch alone they would have claimed a
  snapshot that never ran.
- How it works describes the AIS snapshot as it is: about 10 minutes a morning from aisstream.io,
  seagoing cargo ships and tankers, no inland barges, destinations as sent.
"""

import json
import re
from pathlib import Path

from haven import ais, render
from haven.config import load_site
from tests.test_method_page import render_method
from tests.test_render_real import make_brief, render_days, text_of

ROOT = Path(__file__).resolve().parent.parent
PERMISSION = "docs/permissions/2026-11-29-aisstream.md"


def test_the_switch_is_on_with_aisstreams_written_permission():
    site = load_site()
    assert site.ships is True and site.ships_permission == PERMISSION
    assert (ROOT / PERMISSION).is_file()


def test_days_before_ships_show_nothing_about_ships(tmp_path):
    # 23 and 25 Nov were published before ships were on: nothing about ships, on their pages or their
    # archive rows. Since 1 Dec real days try ships (the first one's read failed: aisstream answered 503),
    # so the latest page and the archive's newest row may speak about ships.
    render.render_site(ROOT / "data" / "briefs", tmp_path / "site")
    for page in ("days/2026-11-23.html", "days/2026-11-25.html"):
        html = (tmp_path / "site" / page).read_text(encoding="utf-8")
        text = text_of(html)
        assert "AIS snapshot failed" not in text and "No ship data" not in text, page
        assert 'data-key="ships"' not in html, page
    archive = (tmp_path / "site" / "archive.html").read_text(encoding="utf-8")
    for day in ("2026-11-23", "2026-11-25"):
        row = archive[archive.index(f'days/{day}.html'):]
        row = row[:row.index("</li>")]
        assert "No ship data" not in text_of(row) and "ships" not in text_of(row), day
    first_with_ships = (tmp_path / "site" / "days" / "2026-12-01.html").read_text(encoding="utf-8")
    assert "The AIS snapshot failed" in text_of(first_with_ships)


def failed_ships_brief(day):
    return make_brief(day, build={"failures": [{"source": ais.FAILURE_SOURCE, "error": "timed out"}],
                                  "sources_checked": 8, "items_collected": 10, "items_kept": 2})


def test_a_day_whose_ship_read_failed_says_so(tmp_path):
    pages = render_days(tmp_path, failed_ships_brief("2026-12-01"))
    html = pages["2026-12-01"]
    assert 'data-key="ships"' in html
    assert "The AIS snapshot failed" in text_of(html)


def test_the_archive_marks_only_days_that_tried(tmp_path):
    render_days(tmp_path, make_brief("2026-11-30"), failed_ships_brief("2026-12-01"))
    archive = text_of((tmp_path / "site" / "archive.html").read_text(encoding="utf-8"))
    assert archive.count("No ship data") == 1


def test_how_it_works_describes_the_ais_snapshot_as_it_is():
    text = text_of(render_method())
    assert "about 10 minutes of AIS each morning from aisstream.io" in text
    assert "seagoing cargo ships and tankers only, no inland barges" in text
    assert "take that item's colour" not in text  # AIS ships are not linked to items (yet)


def test_the_spec_records_the_switch_on():
    spec = (ROOT / "docs" / "SPEC.md").read_text(encoding="utf-8")
    assert "**Ships on for the live site** *(#177" in spec
