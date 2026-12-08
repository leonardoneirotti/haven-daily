"""The corrected 4-6 Dec briefs (#212) and the next morning (owner's question, 6 Dec 2026).

Matched on the notice number (#210), can an older PIN notice come back as "new" in the 7 Dec brief?
No new link can: the collect step drops links seen in the last 14 days. This checks the rest on the
stored briefs: nothing from them is new on 7 Dec, and the restored High pilot notice of 5 Dec
(pin-16899) is not "still in effect", because its De-activate (pin-16900) is on the 6 Dec brief.
"""

import json
from datetime import date, datetime
from pathlib import Path

from haven import carry, ongoing

BRIEFS = Path(__file__).resolve().parent.parent / "data" / "briefs"
PIN = "https://pin.portofrotterdam.com/pin-"


def stored(day):
    return json.loads((BRIEFS / f"{day}.json").read_text(encoding="utf-8"))


def urls(day):
    return [item["url"] for item in stored(day)["items"]]


def test_on_7_december_nothing_from_the_stored_briefs_is_new_and_the_pilot_arrangement_has_ended():
    today = date(2026, 12, 7)
    items, still, _ = carry.combine(today, datetime.fromisoformat("2026-12-07T06:25:00+01:00"), [],
                                    ongoing.previous_items(today, BRIEFS))
    assert items == []
    titles = [entry["title"] for entry in still]
    assert "Capacity Arrangement Pilots - Activate" not in titles
    # #217: Hinterland was ended under another title (pin-16898, 4 Dec 08:24, on the corrected 5 Dec brief).
    assert titles == []


def test_the_end_of_the_visibility_arrangement_is_on_the_5_december_brief():
    # pin-16898 was dropped as a repeat of pin-16896 (same title, #210); restored from its stored summary.
    restored = next(item for item in stored("2026-12-05")["items"] if item["url"] == PIN + "16898")
    assert restored["headline"] == "Visibility Arrangement - De-activate" and restored["severity"] == "low"
    assert "Hinterland" in restored["summary"]


def test_each_corrected_brief_has_one_visible_note():
    for day in ("2026-12-04", "2026-12-05", "2026-12-06"):  # one note per brief (owner, 6 Dec)
        assert len(stored(day)["corrections"]) == 1


def test_the_restored_and_merged_pin_notices():
    assert urls("2026-12-05")[0] == PIN + "16899" and stored("2026-12-05")["items"][0]["severity"] == "high"
    assert PIN + "16900" in urls("2026-12-06") and PIN + "16901" not in urls("2026-12-06")
    assert not {PIN + "16891", PIN + "16893", PIN + "16895"} & set(urls("2026-12-04"))
    for day in ("2026-12-05", "2026-12-06"):
        assert PIN + "16892" not in [entry["url"] for entry in stored(day)["still_in_effect"]]


def test_the_dutch_hydrogen_fire_notice_of_7_december_has_an_english_title():
    # #222: pin-16904 is in Dutch but came in as English (PIN's source language), so it had no English
    # title and no "Read in English" link. Corrected with the fallback title (#155): no AI call.
    from haven import render
    from haven.summarise import title_from_summary

    brief = stored("2026-12-07")
    fire = next(item for item in brief["items"] if item["url"] == PIN + "16904")
    assert fire["language"] == "nl" and fire["headline"] == "Waterstofbrand leidingstraat Maasvlakte 2"
    assert fire["headline_en"] == title_from_summary(fire["summary"])
    assert render.has_english_title(fire)
    assert len(brief["corrections"]) == 1 and "marked English" in brief["corrections"][0]["note"]


def test_the_8_december_brief_says_it_was_published_late():
    # The 06:25 run stopped in same_story (a Contargo date without a time, fixed in #226); the brief was
    # built by hand at 10:41. One visible note says so (owner, 8 Dec 2026).
    brief = stored("2026-12-08")
    assert brief["built_at"].startswith("2026-12-08T10:41")
    [note] = brief["corrections"]
    assert note["note"].startswith("Published late: the morning run at 06:25 stopped")
