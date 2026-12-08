"""The last 24 hours (#201, owner 2 Dec 2026): every brief shows all relevant items from the 24 hours before
the run, even if an earlier brief already showed them.

- The window: the 24 hours before the run's read time (when the sources were read).
- Items from earlier briefs published in that window are carried into today's brief with the summaries and
  ratings stored then: no new AI call. They keep `carried_from`, the brief they came from.
- One item per story: the same-story and repeat rules apply to today's items and the carried ones together.
- Outside the window "new since the last brief" stays: a repeat of an earlier item from before the window
  is not new, and events from before the window go to Still in effect (#199) as before.
- Today's 2 Dec brief, built at 09:29 with one item, is rebuilt this way from the stored items, with a note.
"""

import copy
import json
from datetime import date, datetime
from pathlib import Path

from haven import carry, ongoing

ROOT = Path(__file__).resolve().parent.parent
BRIEFS = ROOT / "data" / "briefs"
RUN = (ROOT / "haven" / "run.py").read_text(encoding="utf-8")
SPEC = (ROOT / "docs" / "SPEC.md").read_text(encoding="utf-8")
DEC2 = date(2026, 12, 2)
READ_AT = datetime.fromisoformat("2026-12-02T09:18:30+01:00")


def stored(day):
    return json.loads((BRIEFS / f"{day}.json").read_text(encoding="utf-8"))


def item(published, url="https://example.com/a", summary="Fog at the Maasvlakte.", headline="Invented headline",
         source="Invented source", severity="medium"):
    return {"headline": headline, "headline_en": None, "summary": summary, "impact": None, "affects": [], "map": None,
            "severity": severity, "published": published, "url": url, "source": source, "language": "en",
            "written_by": {"model": "claude-sonnet-5-5", "api": "batch"}}


# --- the window -------------------------------------------------------------------------------------------


def test_the_window_is_the_24_hours_before_the_read_time():
    previous = [("2026-12-01", item("2026-12-01T09:20:00+01:00", url="https://example.com/in")),
                ("2026-12-01", item("2026-12-01T09:10:00+01:00", url="https://example.com/out")),
                ("2026-12-01", item("2026-12-01T10:00:00", url="https://example.com/naive"))]   # Amsterdam time
    inside, outside = carry.split(READ_AT, previous)
    assert [i["url"] for _, i in inside] == ["https://example.com/in", "https://example.com/naive"]
    assert [i["url"] for _, i in outside] == ["https://example.com/out"]


def test_carried_items_keep_their_stored_summary_and_rating_and_say_where_they_came_from():
    earlier = item("2026-12-01T20:00:00+01:00", url="https://example.com/evening", severity="high")
    items, _, counts = carry.combine(DEC2, READ_AT, [], [("2026-12-01", earlier)])
    [carried] = items
    assert carried["carried_from"] == "2026-12-01" and counts["carried_over"] == 1
    for key in ("summary", "severity", "written_by", "url", "headline"):
        assert carried[key] == earlier[key], key


def test_an_item_already_in_todays_list_is_not_carried_twice():
    earlier = item("2026-12-01T20:00:00+01:00", url="https://example.com/same")
    items, _, counts = carry.combine(DEC2, READ_AT, [item("2026-12-01T20:00:00+01:00", url="https://example.com/same")],
                                     [("2026-12-01", earlier)])
    assert len(items) == 1 and counts["carried_over"] == 0


def test_one_item_per_story_across_today_and_the_carried_items():
    earlier = item("2026-12-01T20:00:00+01:00", url="https://example.com/first", source="RTV Rijnmond",
                   headline="13 kilo cocaïne onderschept in Rotterdamse haven")
    roundup = item("2026-12-02T07:00:00+01:00", url="https://example.com/roundup", source="RTV Rijnmond",
                   headline="Vierde aanhouding | 13 kilo cocaïne onderschept in Rotterdamse haven")
    items, _, counts = carry.combine(DEC2, READ_AT, [roundup], [("2026-12-01", earlier)])
    assert len(items) == 1 and counts["same_story_merged"] == 1


def test_outside_the_window_a_repeat_is_still_not_new():
    before = item("2026-12-01T06:00:00+01:00", url="https://example.com/early", source="RTV Rijnmond",
                  headline="13 kilo cocaïne onderschept in Rotterdamse haven")
    roundup = item("2026-12-02T07:00:00+01:00", url="https://example.com/roundup", source="RTV Rijnmond",
                   headline="Vierde aanhouding | 13 kilo cocaïne onderschept in Rotterdamse haven")
    items, _, counts = carry.combine(DEC2, READ_AT, [roundup], [("2026-12-01", before)])
    assert items == [] and counts["repeats"] == 1


# --- the stored briefs: what 2 Dec should have shown ----------------------------------------------------------


def test_on_2_december_the_rebuild_from_the_stored_items():
    # The one item the 09:29 run found new (it is not in the rebuilt brief: a repeat).
    original = item("2026-12-01T06:16:52+01:00", source="RTV Rijnmond", severity="low",
                    url="https://www.rijnmond.nl/nieuws/2290762/vierde-aanhouding-na-schiet-en-steekincident-13-kilo-cocaine-onderschept-in-rotterdamse-haven",
                    headline="Vierde aanhouding na schiet- en steekincident | 13 kilo cocaïne onderschept in Rotterdamse haven",
                    summary="Cocaine was seized in the port, and a fourth arrest followed a shooting and stabbing.")
    items, still, counts = carry.combine(DEC2, READ_AT, [copy.deepcopy(original)],
                                         ongoing.previous_items(DEC2, BRIEFS))
    titles = sorted(i.get("headline_en") or i["headline"] for i in items)
    assert titles == sorted([
        "Capacity Arrangement Pilots - De-activate",
        "A24 Blankenburg tunnels reopen after hours-long software outage",
        "Crash before Heinenoordtunnel on A29 caused long delays; road now clear",
    ])
    # The cocaine story began at 06:16 on 1 Dec, before the window: its 15:09 article and today's roundup
    # are repeats of a story the 1 Dec brief already had.
    assert not any("ocaine" in t or "cocaïne" in t for t in titles)
    assert all(i["carried_from"] == "2026-12-01" for i in items)
    assert [e["title"] for e in still] == ["Roadworks this week on A15, A20, A16 Drechttunnel and A24 Blankenburg tunnel"]
    assert counts["carried_over"] == 4 and counts["repeats"] == 1


def test_the_stored_2_december_brief_is_rebuilt_with_a_note():
    brief = stored("2026-12-02")
    assert sorted(i.get("headline_en") or i["headline"] for i in brief["items"]) == sorted([
        "Capacity Arrangement Pilots - De-activate",
        "A24 Blankenburg tunnels reopen after hours-long software outage",
        "Crash before Heinenoordtunnel on A29 caused long delays; road now clear",
    ])
    assert [e["title"] for e in brief["still_in_effect"]] == [
        "Roadworks this week on A15, A20, A16 Drechttunnel and A24 Blankenburg tunnel"]
    assert brief["build"]["carried_over"] == 4
    notes = [c for c in brief["corrections"] if "#201" in c["note"]]
    assert len(notes) == 1 and "24 hours" in notes[0]["note"]


# --- the run ---------------------------------------------------------------------------------------------


def test_the_run_combines_today_with_the_last_24_hours():
    assert 'ongoing.previous_items(today, data_dir / "briefs", failures)' in RUN  # guarded since #229
    assert "carry.combine(today, read_at, shown, previous, failures)" in RUN
    assert '"carried_over": counts["carried_over"],' in RUN
    assert "stories.merge_same_stories(shown)" not in RUN          # now inside carry.combine


def test_the_spec_records_it():
    assert "**The last 24 hours** *(#201" in SPEC


def test_the_rebuild_note_is_kept_in_the_data_only(tmp_path):
    # Owner, 2 Dec 2026: adding items from the last 24 hours is not a factual correction.
    import tomllib
    from bs4 import BeautifulSoup
    from haven import render
    note = next(c for c in stored("2026-12-02")["corrections"] if "#201" in c["note"])
    hidden = tomllib.loads((ROOT / "config" / "corrections.toml").read_text(encoding="utf-8"))["hidden"]
    assert {"date": "2026-12-02", "at": note["at"]} in hidden
    render.render_site(BRIEFS, tmp_path / "site")
    page = BeautifulSoup((tmp_path / "site" / "days" / "2026-12-02.html").read_text(encoding="utf-8"), "html.parser")
    assert "Corrected" not in page.select_one(".publication").get_text(" ", strip=True)
