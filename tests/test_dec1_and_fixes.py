"""1 Dec, the phone card's toggle, and Tests after the morning job (#195, owner 1 Dec 2026).

1. The same-story rule (#193) applied to the published 1 Dec brief: the Blankenburgverbinding closure
   is one item, the other RTV Rijnmond article linked as "Also reported by". A duplicate removal, not a
   factual change: the note is recorded in the stored data only (a [[hidden]] note, as with #153).
2. On a phone, a folded card's top row stays one row: a long source line wraps inside it, and the
   toggle stays at its end (no gap under the number).
3. Tests run after every "Daily brief" run too: the morning job pushes with the workflow's own token,
   which starts no other workflow, so a test broken by a real brief went unnoticed (#194).
"""

import json
import re
import tomllib
from pathlib import Path

from bs4 import BeautifulSoup

from haven import render, stories
from test_phone_switch import block

ROOT = Path(__file__).resolve().parent.parent
BRIEF = json.loads((ROOT / "data" / "briefs" / "2026-12-01.json").read_text(encoding="utf-8"))
CORRECTIONS = tomllib.loads((ROOT / "config" / "corrections.toml").read_text(encoding="utf-8"))
CSS = (ROOT / "static" / "style.css").read_text(encoding="utf-8")
TESTS_YML = (ROOT / ".github" / "workflows" / "tests.yml").read_text(encoding="utf-8")
SHOTS = (ROOT / "tools" / "compare_screenshots.mjs").read_text(encoding="utf-8")
SPEC = (ROOT / "docs" / "SPEC.md").read_text(encoding="utf-8")
CLOSED = "https://www.rijnmond.nl/nieuws/2290793/verkeer-muurvast-op-westelijke-ring-rotterdam-door-storing-in-tunnel"
BOTH_WAYS = "https://www.rijnmond.nl/nieuws/2290776/blankenburgverbinding-voorlopig-in-beide-richtingen-dicht-door-storing"


# --- 1. the published 1 Dec brief ----------------------------------------------------------------------


def test_the_1_december_brief_has_the_blankenburg_closure_once_with_the_other_article_linked():
    urls = [i["url"] for i in BRIEF["items"]]
    assert (CLOSED in urls) != (BOTH_WAYS in urls)                    # exactly one of the two
    kept = next(i for i in BRIEF["items"] if i["url"] in (CLOSED, BOTH_WAYS))
    other = BOTH_WAYS if kept["url"] == CLOSED else CLOSED
    assert kept["severity"] == "high" and kept["also"] == [{"source": "RTV Rijnmond", "url": other}]
    assert len(BRIEF["items"]) == 14
    # Only the cocaine repeat (#199: RTV Rijnmond's 112 roundup) would still merge; the published brief keeps it.
    assert stories.merge_same_stories([dict(i) for i in BRIEF["items"]])[1] == 1


def test_the_note_is_in_the_stored_brief_and_on_no_page():
    notes = [c for c in BRIEF["corrections"] if "#193" in c["note"]]
    assert len(notes) == 1 and "duplicate" in notes[0]["note"].lower()
    assert {"date": "2026-12-01", "at": notes[0]["at"]} in CORRECTIONS["hidden"]


def test_the_live_page_shows_the_closure_once_and_no_correction(tmp_path):
    render.render_site(ROOT / "data" / "briefs", tmp_path / "site")
    soup = BeautifulSoup((tmp_path / "site" / "days" / "2026-12-01.html").read_text(encoding="utf-8"), "html.parser")
    links = [a["href"] for a in soup.select("ol.items .item-title a")]
    assert sum(1 for href in links if href in (CLOSED, BOTH_WAYS)) == 1
    also = soup.select("ol.items .item-also a")
    assert len(also) == 1 and also[0]["href"] in (CLOSED, BOTH_WAYS) and also[0].get_text(strip=True) == "RTV Rijnmond"
    assert "Corrected" not in soup.select_one(".publication").get_text(" ", strip=True)


# --- 2. the phone card's toggle stays on its row --------------------------------------------------------


def test_a_folded_cards_top_row_does_not_wrap_on_a_phone():
    phone = block("(max-width: 40rem)")
    assert re.search(r"\.js \.item-top \{[^}]*flex-wrap: nowrap;", phone)
    assert re.search(r"\.js \.item-top \.item-meta \{[^}]*flex: 1 1 auto;[^}]*min-width: 0;", phone)
    assert re.search(r"\.js \.item-toggle \{[^}]*flex: none;", phone)
    assert "item-top" not in block("(min-width: 40rem)")


def test_the_screenshot_tool_checks_the_toggle_is_on_the_numbers_row():
    assert "toggle on the number's row" in SHOTS


# --- 3. Tests after the morning job ---------------------------------------------------------------------


def test_tests_run_after_every_daily_brief_run():
    on = TESTS_YML[TESTS_YML.index("on:"):TESTS_YML.index("permissions:")]
    assert re.search(r'workflow_run:\s*\n\s*workflows: \["Daily brief"\]\s*\n\s*types: \[completed\]', on)
    assert "pull_request:" in on and "push:" in on                     # as before


def test_the_spec_records_it():
    assert "**Tests after the morning job** *(#195" in SPEC
