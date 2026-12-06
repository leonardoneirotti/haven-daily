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
    # Known gap, #217: Hinterland was ended under another title (pin-16898); the 3-day rule drops it on 8 Dec.
    assert titles == ["Visibility Arrangement Hinterland - Activate"]


def test_each_corrected_brief_has_one_visible_note():
    for day in ("2026-12-04", "2026-12-05", "2026-12-06"):  # one note per brief (owner, 6 Dec)
        assert len(stored(day)["corrections"]) == 1


def test_the_restored_and_merged_pin_notices():
    assert urls("2026-12-05")[0] == PIN + "16899" and stored("2026-12-05")["items"][0]["severity"] == "high"
    assert PIN + "16900" in urls("2026-12-06") and PIN + "16901" not in urls("2026-12-06")
    assert not {PIN + "16891", PIN + "16893", PIN + "16895"} & set(urls("2026-12-04"))
    for day in ("2026-12-05", "2026-12-06"):
        assert PIN + "16892" not in [entry["url"] for entry in stored(day)["still_in_effect"]]
