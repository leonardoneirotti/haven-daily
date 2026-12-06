"""PIN notices and the repeat check (#210, owner 6 Dec 2026).

The repeat check (#199) says two items from one source with the same headline part are one story
re-published under a new link, like RTV Rijnmond's 112 roundup. PIN notices to shipping reuse their
titles: "Capacity Arrangement Pilots - Activate" on 1 Dec (pin-16885) and again on 4 Dec (pin-16899) are
two notices. So a PIN notice is matched on its notice number (its link), never on its title: on 5 Dec
the High pilot notice was dropped as a repeat and never shown.
"""

import json
from datetime import date, datetime
from pathlib import Path

from haven import carry, ongoing, stories
from haven.config import load_sources

ROOT = Path(__file__).resolve().parent.parent
BRIEFS = ROOT / "data" / "briefs"
ITEMS = ROOT / "data" / "items"
SPEC = (ROOT / "docs" / "SPEC.md").read_text(encoding="utf-8")
PIN = "PIN notices to shipping"


def notice(number, headline, published, severity="high", summary="A pilot capacity arrangement is in force."):
    return {"headline": headline, "summary": summary, "impact": None, "affects": [], "map": None,
            "severity": severity, "published": published, "url": f"https://pin.portofrotterdam.com/pin-{number}",
            "source": PIN, "language": "en"}


def kept_items(day):
    """The day's kept items as they went into the brief, from the stored records (no AI)."""
    names = {source.id: source.name for source in load_sources()}
    found = []
    for line in (ITEMS / f"{day}.jsonl").read_text(encoding="utf-8").splitlines():
        record = json.loads(line)
        if record["filter"]["kept"]:
            found.append({**{k: v for k, v in record.items() if k != "filter"}, "source": names[record["source"]]})
    return found


def rebuild(day):
    brief = json.loads((BRIEFS / f"{day}.json").read_text(encoding="utf-8"))
    today = date.fromisoformat(day)
    read_at = datetime.fromisoformat(brief["build"]["feeds_read_at"])
    return carry.combine(today, read_at, kept_items(day), ongoing.previous_items(today, BRIEFS))


def test_a_new_pin_notice_with_a_reused_title_is_not_a_repeat():
    first = notice(16885, "Capacity Arrangement Pilots - Activate", "2026-12-01T01:14:53+01:00")
    again = notice(16899, "Capacity Arrangement Pilots - Activate", "2026-12-04T22:47:03+01:00")
    assert not stories.repeats(first, again)
    assert not stories.same_story(first, again)


def test_the_same_pin_notice_is_a_repeat():
    first = notice(16899, "Capacity Arrangement Pilots - Activate", "2026-12-04T22:47:03+01:00")
    assert stories.repeats(first, dict(first))


def test_rtv_rijnmond_repeats_still_match_on_the_headline():
    first = {"headline": "13 kilo cocaïne onderschept in Rotterdamse haven", "source": "RTV Rijnmond",
             "url": "https://www.rijnmond.nl/nieuws/1/a"}
    roundup = {"headline": "Vierde aanhouding | 13 kilo cocaïne onderschept in Rotterdamse haven",
               "source": "RTV Rijnmond", "url": "https://www.rijnmond.nl/nieuws/2/b"}
    assert stories.repeats(first, roundup)


def test_a_pin_notice_reusing_an_old_title_is_new_across_days():
    old_on = notice(16885, "Capacity Arrangement Pilots - Activate", "2026-12-01T01:14:53+01:00", severity="low")
    old_off = notice(16887, "Capacity Arrangement Pilots - De-activate", "2026-12-01T13:16:40+01:00", severity="low",
                     summary="The pilot capacity arrangement has ended.")
    new_on = notice(16899, "Capacity Arrangement Pilots - Activate", "2026-12-04T22:47:03+01:00")
    kept, _, counts = ongoing.apply(date(2026, 12, 5), [new_on], [("2026-12-01", old_on), ("2026-12-01", old_off)])
    assert [item["url"] for item in kept] == [new_on["url"]] and counts["repeats"] == 0


def test_on_5_december_the_high_pilot_notice_is_shown():
    items, _, counts = rebuild("2026-12-05")
    urls = {item["url"] for item in items}
    assert "https://pin.portofrotterdam.com/pin-16899" in urls  # Capacity Arrangement Pilots - Activate, High
    assert "https://pin.portofrotterdam.com/pin-16898" in urls  # Visibility Arrangement - De-activate (all areas)
    assert counts["repeats"] == 0


def test_on_6_december_the_pilot_de_activate_is_shown():
    items, _, _ = rebuild("2026-12-06")
    assert "https://pin.portofrotterdam.com/pin-16900" in {item["url"] for item in items}


def test_the_spec_records_it():
    assert "#210" in SPEC and "notice number" in SPEC


def test_an_old_pin_notice_is_never_new_again_whatever_the_form_of_its_link():
    # Owner's question, 6 Dec: matched on the number, can an older notice come back as new? The collect
    # step drops links seen in the last 14 days (url_key); this is the second guard, on the briefs.
    old = notice(16899, "Capacity Arrangement Pilots - Activate", "2026-12-04T22:47:03+01:00")
    for link in ("http://pin.portofrotterdam.com/pin-16899", "https://www.pin.portofrotterdam.com/pin-16899/",
                 "https://PIN.portofrotterdam.com/pin-16899?utm_source=rss", "https://pin.portofrotterdam.com/pin-16899#top"):
        again = {**old, "url": link, "headline": "Capacity Arrangement Pilots - Activate (update)"}
        assert stories.notice_number(again) == "16899", link
        kept, _, counts = ongoing.apply(date(2026, 12, 7), [again], [("2026-12-05", old)])
        assert kept == [] and counts["repeats"] == 1, link
