"""One card per PIN story in a brief (#211, owner 6 Dec 2026).

On 6 Dec the brief showed the Rozenburg Lock twice: "Disruption - Activate" (High, "no end time given")
and "Disruption - De-activate" (Low), 90 minutes apart. Card 1 read as ongoing although the lock had been
back in service for 20 hours. Inside one brief, the PIN notices of one story (same source, same title
stem, same map place) are now one card, the latest notice:

- latest a De-activate: the card says it ended and when ("Ended 5 Dec 10:43."), with the De-activate's
  own rating (the situation at brief time, not the original High);
- latest an Activate: that notice, still ongoing.

The map place stands in for the area, which PIN titles don't name: on 4 Dec the 05:38 "Visibility
Arrangement - De-activate" covered only City (no place) while Europoort stayed under the arrangement.
Not the "Also reported by" line (other sources only); the notices the card replaces stay in the data
(`earlier_notices`), not on the page. Text only: the template and CSS are unchanged.
"""

from bs4 import BeautifulSoup

from haven import stories
from test_pin_repeats import rebuild
from test_render_real import make_brief, render_day

PIN = "https://pin.portofrotterdam.com/pin-"
ROZENBURG = {"label": "Rozenburgsesluis", "lat": 51.8929, "lon": 4.2288, "side": "left"}


def notice(number, headline, published, severity="high", summary="Invented summary.", place=ROZENBURG):
    return {"headline": headline, "summary": summary, "impact": "Invented impact.", "affects": ["Sea access"],
            "map": place, "severity": severity, "published": published, "url": f"{PIN}{number}",
            "source": "PIN notices to shipping", "language": "en", "access": "full", "permission": None,
            "strike": None, "written_by": {"api": "batch", "model": "claude-sonnet-5-5"}}


ON = notice(16901, "Navigational information – Rozenburg Lock Disruption - Activate", "2026-12-05T09:14:06+01:00",
            summary="The Rozenburg Lock is out of order and repairs are underway.")
OFF = notice(16902, "Navigational information – Rozenburg Lock Disruption - De-activate",
             "2026-12-05T10:43:09+01:00", severity="low", summary="The Rozenburg Lock is operating again.")


def by_url(items):
    return {item["url"]: item for item in items}


def test_on_6_december_the_rozenburg_lock_is_one_card_that_says_it_ended():
    items, _, counts = rebuild("2026-12-06")
    cards = [item for item in items if "Rozenburg Lock" in item["headline"]]
    assert len(cards) == 1
    card = cards[0]
    assert card["url"] == PIN + "16902" and card["severity"] == "low"
    assert card["summary"].startswith("Ended 5 Dec 10:43. ")
    assert [n["url"] for n in card["earlier_notices"]] == [PIN + "16901"]
    assert not card.get("also") and counts["same_story_merged"] == 1


def test_on_4_december_one_card_per_area_and_the_caland_bridge_ended():
    items = by_url(rebuild("2026-12-04")[0])
    europoort = items[PIN + "16894"]  # the latest of three Activates for Europoort: still on at brief time
    assert europoort["severity"] == "high" and not europoort["summary"].startswith("Ended")
    assert [n["url"] for n in europoort["earlier_notices"]] == [PIN + "16891", PIN + "16893"]
    assert PIN + "16891" not in items and PIN + "16893" not in items
    assert PIN + "16896" in items and PIN + "16892" in items  # City de-activated (no place), Hinterland: other areas
    caland = items[PIN + "16897"]
    assert caland["summary"].startswith("Ended 4 Dec 05:45. ") and PIN + "16895" not in items


def test_the_card_takes_the_first_ones_place():
    other = {**notice(1, "Invented news", "2026-12-05T08:00:00+01:00", place=None), "url": "https://example.com/x"}
    merged, count = stories.merge_notices([ON, other, OFF])
    assert [item["url"] for item in merged] == [PIN + "16902", "https://example.com/x"] and count == 1


def test_a_re_activated_story_is_ongoing_and_keeps_the_latest_activate():
    again = notice(16903, ON["headline"], "2026-12-05T12:00:00+01:00", summary="The lock is out of order again.")
    merged, _ = stories.merge_notices([ON, OFF, again])
    assert [item["url"] for item in merged] == [PIN + "16903"]
    assert merged[0]["severity"] == "high" and merged[0]["summary"] == "The lock is out of order again."


def test_another_place_or_source_or_title_stays_apart():
    city = notice(16896, "Visibility Arrangement - De-activate", "2026-12-04T05:38:04+01:00", place=None)
    europoort = notice(16894, "Visibility Arrangement - Activate", "2026-12-04T03:48:43+01:00",
                       place={"label": "Europoort", "lat": 51.95, "lon": 4.1, "side": "right"})
    assert len(stories.merge_notices([europoort, city])[0]) == 2
    assert len(stories.merge_notices([ON, {**OFF, "source": "Another source"}])[0]) == 2
    caland = notice(16897, "Navigational information – Caland Bridge Disruption - De-activate", OFF["published"])
    assert len(stories.merge_notices([ON, caland])[0]) == 2


def test_the_end_time_is_amsterdam_time_and_never_added_twice():
    utc = {**OFF, "published": "2026-12-05T09:43:09+00:00"}
    card = stories.merge_notices([ON, utc])[0][0]
    assert card["summary"] == "Ended 5 Dec 10:43. The Rozenburg Lock is operating again."
    again = stories.merge_notices([{**card, "carried_from": "2026-12-05"}, ON])[0][0]
    assert again["summary"].count("Ended") == 1
    assert [n["url"] for n in again["earlier_notices"]] == [PIN + "16901"]


def test_the_inputs_are_not_changed():
    off = dict(OFF)
    stories.merge_notices([ON, off])
    assert off == OFF and "earlier_notices" not in off


def test_the_page_shows_one_card_that_says_it_ended(tmp_path):
    card = stories.merge_notices([ON, OFF])[0]
    html = render_day(tmp_path, make_brief("2026-12-06", items=card))
    soup = BeautifulSoup(html, "html.parser")
    cards = soup.select("ol.items li.item")
    assert len(cards) == 1
    assert cards[0].select_one(".item-summary").get_text(strip=True).startswith("Ended 5 Dec 10:43.")
    assert cards[0].select_one(".sev").get_text(" ", strip=True).endswith("low")
    assert not cards[0].select(".item-also") and PIN + "16901" not in html


def test_the_spec_records_it():
    from test_pin_repeats import SPEC
    assert "#211" in SPEC and "earlier_notices" in SPEC


# "… for small vessels" and "… for all vessels" are one story (11 Dec 2026): the 11 Dec brief showed
# "Amended Pilot Service for all vessels - Activate" as card 1 (High) and the same measure for small
# vessels, three and a half hours earlier, as card 4 (Low): one storm, one measure widened to all ships.
SMALL_ON = notice(16929, "Amended Pilot Service for small vessels - Activate", "2026-12-10T18:35:18+01:00",
                  severity="low", place=None)
ALL_ON = notice(16930, "Amended Pilot Service for all vessels - Activate", "2026-12-10T22:10:10+01:00", place=None)


def test_small_then_all_vessels_is_one_card_led_by_all_vessels():
    merged, count = stories.merge_notices([ALL_ON, SMALL_ON])
    assert [item["url"] for item in merged] == [PIN + "16930"] and count == 1
    assert merged[0]["severity"] == "high" and not merged[0]["summary"].startswith("Ended")
    assert [n["url"] for n in merged[0]["earlier_notices"]] == [PIN + "16929"]


def test_all_vessels_ended_but_small_vessels_still_on_shows_small_vessels():
    # 17 Nov: small on 14:08, all on 15:08, all off 20:18; small stayed on until 18 Nov 15:07.
    small = {**SMALL_ON, "published": "2026-11-17T14:08:24+01:00", "url": PIN + "16846"}
    on = {**ALL_ON, "published": "2026-11-17T15:08:50+01:00", "url": PIN + "16847"}
    off = notice(16848, "Amended Pilot Service for all vessels - De-activate", "2026-11-17T20:18:13+01:00",
                 severity="low", place=None)
    card = stories.merge_notices([small, on, off])[0]
    assert [item["url"] for item in card] == [PIN + "16846"] and not card[0]["summary"].startswith("Ended")
    small_off = notice(16853, "Amended Pilot Service for small vessels - De-activate", "2026-11-18T15:07:30+01:00",
                       severity="low", place=None, summary="Normal pilot service again.")
    card = stories.merge_notices([small, on, off, small_off])[0]
    assert [item["url"] for item in card] == [PIN + "16853"]
    assert card[0]["summary"] == "Ended 18 Nov 15:07. Normal pilot service again."


def test_other_pilot_titles_stay_apart():
    capacity = notice(16885, "Capacity Arrangement Pilots - Activate", "2026-12-10T20:00:00+01:00", place=None)
    assert len(stories.merge_notices([ALL_ON, capacity])[0]) == 2
