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
    note = brief["corrections"][0]  # the first of two (the second: one card per effect, below)
    assert note["note"].startswith("Published late: the morning run at 06:25 stopped")


def test_the_8_december_brief_has_one_card_per_effect_with_the_newest_state():
    # Option B (owner, 8 Dec 2026; #230, closes #213): the hydrogen fire's 17 items and the Hinterland
    # visibility pair became 10 cards in all; every report is still listed under its card.
    brief = stored("2026-12-08")
    cards = {(item.get("headline_en") or item["headline"]): item for item in brief["items"]}
    assert len(brief["items"]) == 10
    roads = cards["Update: Maasvlakte accessible to traffic again"]          # reopened, Prinses Maximaweg closed
    terminals = cards["Update: Terminals on the Maasvlakte have resumed operations"]
    assert len(roads["also"]) == 9 and len(terminals["also"]) == 2
    assert not any("suspend" in title or "close N15" in title for title in cards)  # old states are not cards
    assert "Visibility Arrangement Hinterland - Activate" not in cards
    ended = cards["Visibility Arrangement - De-activate"]
    assert ended["summary"].startswith("Ended 7 Dec 20:13.")
    assert ended["earlier_notices"][0]["url"] == PIN + "16909"
    shown = {item["url"] for item in brief["items"]}
    listed = {a["url"] for item in brief["items"] for a in item.get("also", [])}
    assert not shown & listed  # a report is a card or listed under one, never both


def test_the_8_december_hydrogen_entry_in_still_in_effect_is_no_longer_false():
    brief = stored("2026-12-08")
    entry = next(e for e in brief["still_in_effect"] if e["url"] == PIN + "16904")
    assert "cannot be shut off" not in entry["title"]
    assert "fire reported out at 07:52 on 8 Dec" in entry["title"] and "Prinses Máximaweg still closed" in entry["title"]
    # 8 Dec is the Tuesday itself: "until Tuesday" read as a week away (owner, 8 Dec 2026).
    today = "expected to be hydrogen-free today (Tue 8 Dec)"
    pipeline = next(i for i in brief["items"] if "damage in the millions" in (i.get("headline_en") or ""))
    assert today in entry["title"] and today in pipeline["headline_en"] and today in brief["corrections"][-1]["note"]
    assert "until Tuesday" not in entry["title"] + pipeline["headline_en"] + brief["corrections"][-1]["note"]
    assert entry["latest"]["source"] == "RTV Rijnmond"  # the source of "fire out"
    note = brief["corrections"][-1]["note"]
    assert note.startswith("Reports that said the same thing are now one card") and "07:52 on 8 December" in note
