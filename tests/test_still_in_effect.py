"""Still in effect (#199, owner 2 Dec 2026): ongoing events stay visible until they end.

- **Lasting event:** an item whose own words (English title and summary) say something is closed,
  restricted, under works, disrupted, out of order, at low water or on strike, and not already reopened,
  lifted or over; short events (an accident, a crash, a jam, a lost load) are not lasting. Or an item with
  an end date found in the source (`ends_on`, the summariser's `ends_phrase`, verified as strike dates are).
- **The look-back:** the briefs of the 14 days before today.
- **Ends:** on its end date; or when a later item about the same event says it reopened, was lifted or
  de-activated; or, with no end date, 3 days after the last article ("no end date given").
- **One event:** the same named structures (tunnel, bridge, lock), or the same source and the same title
  stem (a PIN notice's "… - Activate" / "… - De-activate").
- **Never numbered or "new":** it shows in a compact "Still in effect" section below the numbered news.
  A later article about the same event updates its "latest report" link and is not a new item.
- **Repeats across days (and within a day):** a story re-published under a new link (the same headline
  part, at least four words, from the same source, like RTV Rijnmond's 112 roundup) is not kept as new.
- No map markers. Published briefs don't change.
"""

import copy
import json
import re
from datetime import date
from pathlib import Path

from bs4 import BeautifulSoup

from haven import ongoing, render, stories, summarise
from test_render_real import make_brief, render_days
from test_summarise import full, headline_answer, headline_item, item, run

ROOT = Path(__file__).resolve().parent.parent
BRIEFS = ROOT / "data" / "briefs"
RUN = (ROOT / "haven" / "run.py").read_text(encoding="utf-8")
SPEC = (ROOT / "docs" / "SPEC.md").read_text(encoding="utf-8")
SHOTS = (ROOT / "tools" / "compare_screenshots.mjs").read_text(encoding="utf-8")
DEC2 = date(2026, 12, 2)


def stored(day):
    return json.loads((BRIEFS / f"{day}.json").read_text(encoding="utf-8"))


def news(summary, headline="Invented headline", source="Invented source", place=None, published="2026-12-02T07:00:00+01:00",
         url="https://example.com/a", severity="medium", ends_on=None, headline_en=None):
    it = {"headline": headline, "headline_en": headline_en, "summary": summary, "impact": None, "affects": [],
          "map": {"label": place, "lat": 51.9, "lon": 4.2, "side": "right"} if place else None,
          "severity": severity, "published": published, "url": url, "source": source, "language": "en"}
    if ends_on:
        it["ends_on"] = ends_on
    return it


# --- on the stored briefs: what 2 Dec would have shown ----------------------------------------------------


def test_the_look_back_is_the_14_days_before_today():
    days = sorted({day for day, _ in ongoing.previous_items(DEC2, BRIEFS)})
    assert days == ["2026-11-23", "2026-11-25", "2026-12-01"]
    # Both edges, on days that later daily briefs can never change (#207 follow-up, 3 Dec 2026: the
    # 3 Dec brief broke "nothing from 17 Dec"): 9 Dec still sees 1 Dec but no longer 23 Nov (16 days
    # back); 17 Dec sees nothing from 2 Dec or before, whatever has been published since.
    dec9 = {day for day, _ in ongoing.previous_items(date(2026, 12, 9), BRIEFS)}
    assert "2026-12-01" in dec9 and "2026-11-23" not in dec9
    assert all(day >= "2026-12-03" for day, _ in ongoing.previous_items(date(2026, 12, 17), BRIEFS))


def test_on_2_december_the_roadworks_are_still_in_effect_and_the_rest_has_ended():
    previous = ongoing.previous_items(DEC2, BRIEFS)
    today, still, counts = ongoing.apply(DEC2, copy.deepcopy(stored("2026-12-02")["items"]), previous)
    titles = [entry["title"] for entry in still]
    assert titles == ["Roadworks this week on A15, A20, A16 Drechttunnel and A24 Blankenburg tunnel"]
    roadworks = still[0]
    assert roadworks["day"] == "2026-12-01" and roadworks["since"] == "2026-11-30" and roadworks["until"] is None
    assert roadworks["place"] == "A15" and roadworks["latest"] is None and roadworks["source"] == "RTV Rijnmond"
    # Ended: the Blankenburg closure (reopened), the pilot arrangement (de-activated at 13:16 after its
    # activation at 01:14), and every earlier item with no end date more than 3 days old.


def test_on_2_december_the_112_roundup_is_a_repeat_not_new():
    # The 09:29 run's one new item (the stored 2 Dec brief was rebuilt in #201 and no longer has it).
    roundup = news("Cocaine was seized in the port; a fourth arrest followed a shooting.", source="RTV Rijnmond",
                   headline="Vierde aanhouding na schiet- en steekincident | 13 kilo cocaïne onderschept in Rotterdamse haven",
                   published="2026-12-01T06:16:52+01:00", url="https://example.com/roundup", severity="low")
    previous = ongoing.previous_items(DEC2, BRIEFS)
    today, _, counts = ongoing.apply(DEC2, [roundup], previous)
    assert today == [] and counts == {"repeats": 1, "updates": 0}


# --- the rules on invented items ------------------------------------------------------------------------


def test_lasting_events_and_short_ones():
    assert ongoing.lasting(news("Maintenance closes the Botlektunnel (A15) every night this week."))
    assert ongoing.lasting(news("The Caland Bridge is out of order; ships must wait."))
    assert not ongoing.lasting(news("A crash before the Heinenoordtunnel caused long delays; one lane closed."))
    assert not ongoing.lasting(news("The Botlektunnel reopened after maintenance this morning."))
    assert not ongoing.lasting(news("13 kilos of cocaine were found on a ship from Ecuador."))
    assert ongoing.lasting(news("Cocaine was found.", ends_on="2026-12-05"))        # an end date in the source


def test_an_end_date_keeps_an_event_beyond_3_days_until_it_passes():
    old = news("Maintenance closes the Botlektunnel (A15) until 12 December.", published="2026-11-25T07:00:00+01:00",
               ends_on="2026-12-12", place="A15")
    _, still, _ = ongoing.apply(DEC2, [], [("2026-11-25", old)])
    assert [e["until"] for e in still] == ["2026-12-12"]
    _, still, _ = ongoing.apply(date(2026, 12, 13), [], [("2026-11-25", old)])
    assert still == []


def test_without_an_end_date_an_event_lasts_3_days_after_its_last_article():
    old = news("Maintenance closes the Botlektunnel (A15).", published="2026-11-29T07:00:00+01:00", place="A15")
    assert ongoing.apply(date(2026, 12, 2), [], [("2026-11-29", old)])[1]
    assert not ongoing.apply(date(2026, 12, 3), [], [("2026-11-29", old)])[1]


def test_a_later_article_updates_the_latest_report_instead_of_being_new():
    old = news("Maintenance closes the Botlektunnel (A15) until 12 December.", published="2026-11-30T07:00:00+01:00",
               ends_on="2026-12-12", place="A15", url="https://example.com/first")
    later = news("Botlektunnel maintenance continues; traffic is diverted via the Thomassentunnel.", place="A15",
                 url="https://example.com/later", source="Another source")
    later_two = news("Maintenance on the Botlektunnel (A15) goes on; diversions stay in place.", place="A15",
                     url="https://example.com/later-two", source="Another source")
    today, still, counts = ongoing.apply(DEC2, [later_two], [("2026-11-30", old), ("2026-12-01", later)])
    assert today == [] and counts["updates"] == 1
    assert still[0]["url"] == "https://example.com/first"
    assert still[0]["latest"] == {"source": "Another source", "url": "https://example.com/later-two",
                                  "published": "2026-12-02T07:00:00+01:00"}


def test_a_reopening_ends_the_event_and_is_news_of_its_own():
    old = news("Maintenance closes the Botlektunnel (A15) until 12 December.", published="2026-11-30T07:00:00+01:00",
               ends_on="2026-12-12", place="A15")
    reopened = news("The Botlektunnel (A15) reopened after the maintenance, days early.", place="A15",
                    url="https://example.com/reopened", severity="low")
    today, still, _ = ongoing.apply(DEC2, [reopened], [("2026-11-30", old)])
    assert still == [] and [i["url"] for i in today] == ["https://example.com/reopened"]


def test_a_reopening_after_a_fault_does_not_end_planned_works_on_two_tunnels():
    works = news("Roadworks and maintenance this week on the Drechttunnel (A16) and the Blankenburg tunnel (A24).",
                 published="2026-11-30T16:00:00+01:00", place="A15")
    fixed = news("The Blankenburg tunnels reopened after a software fault.", published="2026-12-01T10:00:00+01:00")
    assert ongoing.apply(DEC2, [], [("2026-12-01", works), ("2026-12-01", fixed)])[1]


def test_a_pin_de_activate_ends_its_activate():
    on = news("A pilot capacity arrangement is in force.", headline="Capacity Arrangement Pilots - Activate",
              source="PIN notices to shipping", published="2026-12-01T01:00:00+01:00")
    off = news("The pilot capacity arrangement has ended.", headline="Capacity Arrangement Pilots - De-activate",
               source="PIN notices to shipping", published="2026-12-01T13:00:00+01:00")
    assert ongoing.same_event(on, off)
    assert ongoing.apply(DEC2, [], [("2026-12-01", on), ("2026-12-01", off)])[1] == []


# --- #217: the port ends an event under another title; only the areas the end names are over ---------------
# Our own summaries of the 4 Dec notices (pin-16892, 16894, 16896, 16898), cut short.

DEC5 = date(2026, 12, 5)


def pin(headline, summary, published, severity="low"):
    return news(summary, headline=headline, source="PIN notices to shipping", published=published, severity=severity)


HINTERLAND_ON = pin("Visibility Arrangement Hinterland - Activate",
                    "A visibility arrangement has been activated for the Hinterland area because visibility is, "
                    "or may become, below 1000 metres.", "2026-12-04T02:43:43+01:00", "high")
EUROPOORT_ON = pin("Visibility Arrangement - Activate",
                   "The Visibility Arrangement was activated on 4 December for Europoort West, Europoort East and "
                   "City, where visibility is or is expected to be below 500 meters.", "2026-12-04T03:48:43+01:00", "high")
CITY_OFF = pin("Visibility Arrangement - De-activate",
               "The Harbour Coordination Center has ended the Visibility Arrangement for the City area, effective "
               "from the notice published on Friday 4 December at 05:38.", "2026-12-04T05:38:04+01:00")
ALL_OFF = pin("Visibility Arrangement - De-activate",
              "The reduced-visibility measure has been lifted across all listed zones, from Maasvlakte 1 and 2 "
              "through Europoort and Botlek to the City and Hinterland areas.", "2026-12-04T08:24:08+01:00")


def still_on(today, *items):
    return [entry["title"] for entry in ongoing.apply(today, [], [(item["published"][:10], item) for item in items])[1]]


def test_an_end_under_a_shorter_title_ends_the_areas_it_names():
    # pin-16898 "Visibility Arrangement - De-activate" names Hinterland: it ends "… Hinterland - Activate".
    assert still_on(DEC5, HINTERLAND_ON) == ["Visibility Arrangement Hinterland - Activate"]
    assert still_on(DEC5, HINTERLAND_ON, ALL_OFF) == []
    assert still_on(DEC5, HINTERLAND_ON, EUROPOORT_ON, CITY_OFF, ALL_OFF) == []  # one end, two events


def test_a_de_activate_for_another_area_does_not_end_the_event():
    # 4 Dec 05:38: the same title ended only City; Europoort and Hinterland stayed under the arrangement.
    assert still_on(DEC5, EUROPOORT_ON, CITY_OFF) == ["Visibility Arrangement - Activate"]
    assert still_on(DEC5, HINTERLAND_ON, CITY_OFF) == ["Visibility Arrangement Hinterland - Activate"]
    # Today's item ends events the same way.
    assert [e["title"] for e in ongoing.apply(DEC5, [CITY_OFF], [("2026-12-04", EUROPOORT_ON)])[1]] == [
        "Visibility Arrangement - Activate"]
    assert ongoing.apply(DEC5, [ALL_OFF], [("2026-12-04", EUROPOORT_ON), ("2026-12-04", HINTERLAND_ON)])[1] == []


def test_an_end_that_is_unclear_about_the_area_ends_nothing():
    no_area = {**ALL_OFF, "summary": "The reduced-visibility measure has been lifted."}
    some_stay = {**ALL_OFF, "summary": "The measure was lifted for City, while Europoort and Hinterland remain "
                                       "under the arrangement."}
    for end in (no_area, some_stay):
        assert still_on(DEC5, HINTERLAND_ON, EUROPOORT_ON, end) == [
            "Visibility Arrangement - Activate", "Visibility Arrangement Hinterland - Activate"]
    # A longer title never ends a shorter one, and another source's title never ends a PIN notice.
    longer = pin("Visibility Arrangement Hinterland - De-activate", ALL_OFF["summary"], "2026-12-04T08:24:08+01:00")
    other = {**ALL_OFF, "source": "Another source"}
    assert still_on(DEC5, EUROPOORT_ON, longer) == ["Visibility Arrangement - Activate"]
    assert still_on(DEC5, HINTERLAND_ON, other) == ["Visibility Arrangement Hinterland - Activate"]


def test_different_structures_are_different_events():
    a = news("Maintenance closes the Botlektunnel (A15).")
    b = news("Maintenance closes the Thomassentunnel (A15).")
    assert not ongoing.same_event(a, b)


def test_repeats_share_a_headline_part_from_the_same_source():
    first = news("x", headline="13 kilo cocaïne onderschept in Rotterdamse haven", source="RTV Rijnmond")
    roundup = news("y", headline="Vierde aanhouding na schiet- en steekincident | 13 kilo cocaïne onderschept in Rotterdamse haven",
                   source="RTV Rijnmond")
    assert ongoing.repeats(first, roundup)
    assert not ongoing.repeats(first, {**roundup, "source": "Another source"})
    assert not ongoing.repeats(news("x", headline="Fog | Rain", source="S"), news("y", headline="Fog | Wind", source="S"))


def test_a_repeat_within_a_day_is_one_story_too():
    first = news("Cocaine was found.", headline="13 kilo cocaïne onderschept in Rotterdamse haven", source="RTV Rijnmond")
    roundup = news("Cocaine was found; a driver was arrested.", url="https://example.com/b", source="RTV Rijnmond",
                   headline="13 kilo cocaïne onderschept in Rotterdamse haven | Automobilist met vuurwapen aangehouden")
    assert stories.same_story(first, roundup)


# --- the summariser: an end date only when the source states it ----------------------------------------


def test_the_summariser_asks_for_the_end_in_the_sources_own_words():
    assert "ends_phrase" in summarise.output_format(False)["schema"]["properties"]
    assert "ends_phrase" in summarise.output_format(True)["schema"]["properties"]      # a headline can say it too
    prompt = summarise.system_prompt((), ())
    assert "ends_phrase" in prompt and "word for word" in prompt


def test_a_stated_end_becomes_ends_on():
    text = "Invented article. The Botlektunnel is closed for maintenance until 5 November, the road authority said."
    result, _ = run([item(text=text)], full(strike=None, ends_phrase="until 5 November"))
    assert result.items[0].ai["ends_on"] == "2026-11-05"


def test_an_end_the_source_does_not_state_is_left_out():
    result, _ = run([item()], full(strike=None, ends_phrase="until 9 December"))
    assert "ends_on" not in result.items[0].ai          # "until 9 December" is not in the article


def test_an_answer_without_ends_phrase_still_reads():
    result, _ = run([item()], full(strike=None))
    assert result.items[0].ai["severity"] == "high" and "ends_on" not in result.items[0].ai


def test_brief_item_carries_ends_on_only_when_there_is_one():
    text = "Invented article. The Botlektunnel is closed for maintenance until 5 November, the road authority said."
    result, _ = run([item(text=text)], full(strike=None, ends_phrase="until 5 November"))
    from test_summarise import SOURCES
    assert summarise.brief_item(result.items[0], SOURCES)["ends_on"] == "2026-11-05"
    plain, _ = run([item()], full(strike=None))
    assert "ends_on" not in summarise.brief_item(plain.items[0], SOURCES)


# --- the run, the page, the tools ------------------------------------------------------------------------


def test_the_run_keeps_still_in_effect_and_drops_repeats():
    # Through carry.combine since #201, which calls ongoing.apply with the items from before the window.
    assert 'ongoing.previous_items(today, data_dir / "briefs", failures)' in RUN  # guarded since #229
    assert "carry.combine(today, read_at, shown, previous, failures)" in RUN
    assert '"still_in_effect": still,' in RUN
    assert '"repeats_dropped": counts["repeats"],' in RUN and '"still_in_effect_updates": counts["updates"],' in RUN


def test_the_page_shows_a_compact_section_below_the_numbered_news(tmp_path):
    earlier = make_brief("2026-11-30", items=[news("Maintenance closes the Botlektunnel (A15).", place="A15",
                                                  url="https://example.com/first", headline="Botlektunnel closed")])
    today = make_brief("2026-12-02", items=[news("Fog at the Maasvlakte.", url="https://example.com/fog")])
    today["still_in_effect"] = [
        {"title": "Botlektunnel closed", "source": "Invented source", "url": "https://example.com/first",
         "day": "2026-11-30", "since": "2026-11-30", "until": None, "place": "A15",
         "latest": {"source": "Another source", "url": "https://example.com/later", "published": "2026-12-01T07:00:00+01:00"}},
        {"title": "Invented works", "source": "Invented source", "url": "https://example.com/works",
         "day": "2026-11-30", "since": "2026-11-28", "until": "2026-12-12", "place": None, "latest": None},
    ]
    html = render_days(tmp_path, earlier, today)["2026-12-02"]
    soup = BeautifulSoup(html, "html.parser")
    section = soup.select_one("section.still")
    assert section is not None and section.find_previous("ol", class_="items") is not None      # below the news
    assert section.select_one("h3").get_text(strip=True) == "Still in effect"
    rows = section.select("li")
    first = rows[0].get_text(" ", strip=True)
    assert rows[0].select_one("a")["href"] == "../days/2026-11-30.html#item-1"
    assert "A15 · since 30 Nov · no end date given" in first and "Latest report (Another source)" in first
    assert "since 28 Nov · until 12 Dec" in rows[1].get_text(" ", strip=True)
    assert not section.select(".num") and "map" not in str(section).lower()                      # never numbered, no map


def test_no_section_without_entries(tmp_path):
    html = render_days(tmp_path, make_brief("2026-12-02", items=[news("Fog.")]))["2026-12-02"]
    assert 'class="still"' not in html


def test_the_sample_site_shows_one_invented_entry():
    sample = json.loads((ROOT / "data" / "sample" / "briefs" / "2026-10-29.json").read_text(encoding="utf-8"))
    assert len(sample["still_in_effect"]) == 1 and sample["sample"] is True


def test_the_screenshot_tool_checks_the_section():
    assert "still-in-effect" in SHOTS


def test_the_spec_records_it():
    assert "**Still in effect** *(#199" in SPEC


# --- a day with no new items but events still in effect (owner, 2 Dec 2026) -------------------------------

STILL = [{"title": "Botlektunnel closed", "source": "Invented source", "url": "https://example.com/first",
          "day": "2026-11-30", "since": "2026-11-30", "until": None, "place": "A15", "latest": None}]


def quiet_with_still(tmp_path):
    earlier = make_brief("2026-11-30", items=[news("Maintenance closes the Botlektunnel (A15).", place="A15",
                                                  url="https://example.com/first", headline="Botlektunnel closed")])
    today = make_brief("2026-12-02", items=[])
    today["still_in_effect"] = STILL
    render_days(tmp_path, earlier, today)
    site = tmp_path / "site"
    return {name: BeautifulSoup((site / name).read_text(encoding="utf-8"), "html.parser")
            for name in ("index.html", "days/2026-12-02.html", "archive.html")}


def test_a_quiet_day_with_events_still_in_effect_says_no_new_items_and_links_the_section(tmp_path):
    pages = quiet_with_still(tmp_path)
    for name, when in (("index.html", "today"), ("days/2026-12-02.html", "today")):   # the latest day: "today"
        page = pages[name]
        assert "Nothing significant" not in page.get_text(" ")
        panel = page.select_one(".panel-quiet")
        assert panel.get_text(" ", strip=True) == f"No new items {when} · Still in effect below"
        assert panel.select_one("a")["href"] == "#still"
        quiet = page.select_one(".brief-col .quiet h3")
        assert quiet.get_text(" ", strip=True) == f"No new items {when} · Still in effect below"
        assert quiet.select_one("a")["href"] == "#still"
        assert page.select_one("section.still")["id"] == "still"


def test_the_day_pages_link_preview_says_no_new_items(tmp_path):
    # The front page keeps the site's own description; a day page describes its day.
    page = quiet_with_still(tmp_path)["days/2026-12-02.html"]
    assert page.select_one('meta[property="og:description"]')["content"] ==         "No new items on this day. Still in effect: Botlektunnel closed"


def test_the_archive_row_of_such_a_day_says_no_new_items(tmp_path):
    row = quiet_with_still(tmp_path)["archive.html"].select_one('a[href="days/2026-12-02.html"] .day-top')
    assert row.get_text(" ", strip=True) == "No new items · still in effect"


def test_a_quiet_day_without_such_events_still_says_nothing_significant(tmp_path):
    html = render_days(tmp_path, make_brief("2026-12-02", items=[]))["2026-12-02"]
    assert "Nothing significant today." in BeautifulSoup(html, "html.parser").select_one(".panel-quiet").get_text()


def test_the_section_lands_clear_of_the_header_bar():
    css = (ROOT / "static" / "style.css").read_text(encoding="utf-8")
    assert re.search(r"\.still \{[^}]*scroll-margin-top: calc\(var\(--topbar-h\) \+ 1rem\);", css)
