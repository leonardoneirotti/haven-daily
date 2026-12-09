"""Same news, one card (#230, owner 8 Dec 2026): one card per event and effect, the newest report leads.

Two kinds of test, and no AI call in any of them:

- **recorded**: Claude Haiku 5.5's real answers of 8 Dec 2026 for the stored briefs of 1-8 Dec, the same
  request sent twice (runs 2 and 3, tests/recorded/grouping_1_8_dec_2026.json). The two runs labelled
  the 8 Dec items differently (11 and 15 cards before the background fix); both give the same page;
- **invented**: items and answers written here (hard rule 13), one rule each.
"""

import json
from pathlib import Path
from types import SimpleNamespace

import anthropic
import httpx2
import pytest

from haven import grouping, render, storage
from haven.grouping import BACKGROUND, ENDED, INCIDENT, ONGOING
from test_run import TODAY, Fake, go

ROOT = Path(__file__).resolve().parent.parent
RECORDED = json.loads((ROOT / "tests" / "recorded" / "grouping_1_8_dec_2026.json").read_text(encoding="utf-8"))
RUNS = ("run 2", "run 3")


def recorded(day, run):
    found = RECORDED["days"][day]
    answer = found["answers"][run]
    return found["items"], answer["items"], answer["newest"]


def grouped(day, run):
    items, labels, newest = recorded(day, run)
    found = grouping.cards(items, labels, newest)
    return items, found, grouping.build(items, found)[0]


def title(item):
    return item.get("headline_en") or item["headline"]


# --- the recorded answers of 1-8 Dec 2026 -------------------------------------------------------------

CARDS = {  # cards after grouping (before: 14, 3, 2, 7, 5, 2, 2, 23)
    "run 2": {"2026-12-01": 13, "2026-12-02": 3, "2026-12-03": 2, "2026-12-04": 7, "2026-12-05": 5,
              "2026-12-06": 2, "2026-12-07": 2, "2026-12-08": 11},
    "run 3": {"2026-12-01": 13, "2026-12-02": 3, "2026-12-03": 2, "2026-12-04": 7, "2026-12-05": 5,
              "2026-12-06": 2, "2026-12-07": 2, "2026-12-08": 12},
}


@pytest.mark.parametrize("run", RUNS)
@pytest.mark.parametrize("day", sorted(RECORDED["days"]))
def test_the_recorded_days_give_the_expected_cards(day, run):
    _, _, shown = grouped(day, run)
    assert len(shown) == CARDS[run][day]


@pytest.mark.parametrize("run", RUNS)
@pytest.mark.parametrize("day", sorted(RECORDED["days"]))
def test_every_source_stays_linked(day, run):
    # Hard rule 1: a report on another's card is in its "Also reported by" line.
    items, _, shown = grouped(day, run)
    linked = [i["url"] for i in shown] + [other["url"] for i in shown for other in i.get("also") or []]
    before = [i["url"] for i in items] + [other["url"] for i in items for other in i.get("also") or []]
    assert sorted(linked) == sorted(before)


@pytest.mark.parametrize("run", RUNS)
@pytest.mark.parametrize("day", sorted(RECORDED["days"]))
def test_a_card_holds_one_effect_and_never_a_pin_notice(day, run):
    items, labels, _ = recorded(day, run)
    by_id = {label["id"]: label for label in labels}
    for card in grouping.cards(items, labels, recorded(day, run)[2]):
        if not card["under"]:
            continue
        lead = by_id[card["lead"]]
        assert lead["effect"] != BACKGROUND
        for n in card["under"]:
            assert by_id[n]["event"] == lead["event"]
            assert by_id[n]["effect"] in (lead["effect"], BACKGROUND)  # different effects stay separate cards
        assert not any(grouping._is_pin(items[n - 1]) for n in [card["lead"], *card["under"]])


@pytest.mark.parametrize("run", RUNS)
def test_8_december_each_effect_of_the_fire_has_its_own_card_led_by_its_newest_state(run):
    items, found, _ = grouped("2026-12-08", run)
    leads = {title(items[c["lead"] - 1]) for c in found if c["under"]}
    assert leads == {"Update: Maasvlakte accessible to traffic again",  # roads, 7 Dec 17:00
                     "Update: Terminals on the Maasvlakte have resumed operations",  # terminals
                     "Hydrogen pipeline fire on the Maasvlakte is out after more than a day"}  # the fire


def test_8_december_the_page_shows_the_same_five_in_both_runs():
    # The two runs labelled the items differently; the page's five (render.rank_items) are the same.
    five = {run: [title(i) for i in render.rank_items(grouped("2026-12-08", run)[2])] for run in RUNS}
    assert five["run 2"] == five["run 3"]
    assert len(five["run 2"]) == 5 and len(set(five["run 2"])) == 5


def test_8_december_background_with_a_card_its_event_lacks_goes_to_the_incident_card():
    # Run 3: the damage reports (items 10, 13, 14) said they belong with "terminal operations" or
    # "pipeline or liquid bulk" cards the fire's event did not have; they go with "the incident itself".
    items, labels, newest = recorded("2026-12-08", "run 3")
    by_id = {label["id"]: label for label in labels}
    event = by_id[12]["event"]
    for n in (10, 13, 14):
        assert by_id[n]["effect"] == BACKGROUND and by_id[n]["event"] == event
    card = next(c for c in grouping.cards(items, labels, newest) if c["lead"] == 12)
    assert {10, 13, 14} <= set(card["under"])


def test_1_december_the_reopening_leads_the_blankenburg_card():
    items, found, _ = grouped("2026-12-01", "run 3")
    [card] = [c for c in found if c["under"]]
    assert title(items[card["lead"] - 1]) == "A24 Blankenburg tunnels reopen after hours-long software outage"  # 09:58
    assert [title(items[n - 1]) for n in card["under"]] == [
        "Blankenburgverbinding closed both ways by fault; A20, A4 and A15 heavily congested"]  # 06:33


def test_1_december_a_newest_report_contradicted_by_a_later_reopening_is_no_merge():
    # Run 2 named the 06:33 closure (8) as the newest; the 09:58 reopening (6) says it ended: not merged.
    items, labels, newest = recorded("2026-12-01", "run 2")
    assert {"event": labels[7]["event"], "effect": "road access", "id": 8} in newest
    found = grouping.cards(items, labels, newest)
    assert {"lead": 6, "under": []} in found and {"lead": 8, "under": []} in found


def test_7_december_a_report_labelled_twice_keeps_its_own_card():
    items, labels, newest = recorded("2026-12-07", "run 2")
    assert [label["id"] for label in labels].count(1) == 2
    assert sorted(c["lead"] for c in grouping.cards(items, labels, newest)) == [1, 2]


# --- the rule, on invented items ----------------------------------------------------------------------

MAASVLAKTE = {"label": "Maasvlakte", "lat": 51.95, "lon": 4.03}
BOTLEK = {"label": "Botlek", "lat": 51.88, "lon": 4.29}


def news(n, published="2026-11-20T05:00:00+01:00", place=MAASVLAKTE, source="Invented News", **extra):
    found = {"headline": f"Invented report {n}", "headline_en": None, "url": f"https://news.test/{n}",
             "source": source, "published": published, "severity": "medium", "map": place,
             "summary": f"Invented summary {n}.", "impact": None, "affects": ["Containers"]}
    found.update(extra)
    return found


def label(n, effect="road access", event="Invented fire", state=ONGOING, joins="none"):
    return {"id": n, "event": event, "effect": effect, "state": state, "background_joins": joins}


def test_same_news_becomes_one_card_led_by_the_named_newest():
    items = [news(1), news(2, severity="high"), news(3)]
    found = grouping.cards(items, [label(1), label(2), label(3)], [{"event": "Invented fire", "effect": "road access", "id": 3}])
    assert found == [{"lead": 3, "under": [1, 2]}]
    shown, merged = grouping.build(items, found)
    assert merged == 2 and [i["url"] for i in shown] == ["https://news.test/3"]
    assert shown[0]["severity"] == "medium"  # the lead's own rating: the situation now, not the highest
    assert shown[0]["also"] == [{"source": "Invented News", "url": "https://news.test/1"},
                                {"source": "Invented News", "url": "https://news.test/2"}]


def test_different_effects_of_one_event_stay_separate_cards():
    items = [news(1), news(2), news(3)]
    labels = [label(1, "road access"), label(2, "terminal operations"), label(3, "shipping")]
    assert sorted(c["lead"] for c in grouping.cards(items, labels, [])) == [1, 2, 3]


def test_a_pin_notice_is_never_merged_into_news():
    items = [news(1), news(2, source=grouping.PIN, url="https://pin.portofrotterdam.com/pin-90001")]
    found = grouping.cards(items, [label(1, "shipping"), label(2, "shipping")],
                           [{"event": "Invented fire", "effect": "shipping", "id": 2}])
    assert sorted(c["lead"] for c in found) == [1, 2] and not any(c["under"] for c in found)


def test_a_single_event_stays_alone():
    items = [news(1), news(2)]
    found = grouping.cards(items, [label(1, event="single 1"), label(2, event="single 1")], [])
    assert sorted(c["lead"] for c in found) == [1, 2]


@pytest.mark.parametrize("newest", [
    [],  # not named
    [{"event": "Invented fire", "effect": "road access", "id": 9}],  # not an item
    [{"event": "Invented fire", "effect": "terminal operations", "id": 2}],  # another group's
], ids=["not named", "unknown id", "other group"])
def test_without_a_valid_newest_report_the_group_is_not_merged(newest):
    # Owner, 8 Dec 2026: no merge rather than a wrong lead; no guess from dates.
    items = [news(1), news(2), news(3, published="2026-11-20T09:00:00+01:00")]
    found = grouping.cards(items, [label(1), label(2, "terminal operations"), label(3)], newest)
    assert not any(c["under"] for c in found)


def test_an_ongoing_newest_report_older_than_an_ending_is_not_merged():
    items = [news(1, published="2026-11-20T05:00:00+01:00"), news(2, published="2026-11-20T09:00:00+01:00")]
    labels = [label(1, state=ONGOING), label(2, state=ENDED)]
    found = grouping.cards(items, labels, [{"event": "Invented fire", "effect": "road access", "id": 1}])
    assert not any(c["under"] for c in found)
    found = grouping.cards(items, labels, [{"event": "Invented fire", "effect": "road access", "id": 2}])
    assert found == [{"lead": 2, "under": [1]}]  # the reopening leads (option B)


def test_another_place_or_36_hours_apart_keeps_its_own_card():
    items = [news(1), news(2, place=BOTLEK), news(3, published="2026-11-18T05:00:00+01:00"), news(4, place=None)]
    found = grouping.cards(items, [label(n) for n in (1, 2, 3, 4)],
                           [{"event": "Invented fire", "effect": "road access", "id": 1}])
    assert {"lead": 1, "under": [4]} in found  # no place: may join
    assert {"lead": 2, "under": []} in found and {"lead": 3, "under": []} in found


def test_background_joins_its_card_even_from_another_place_and_never_leads():
    items = [news(1), news(2), news(3, place=BOTLEK)]
    labels = [label(1), label(2), label(3, BACKGROUND, joins="road access")]
    found = grouping.cards(items, labels, [{"event": "Invented fire", "effect": "road access", "id": 2}])
    assert found == [{"lead": 2, "under": [1, 3]}]
    alone = grouping.cards(items[:1] + items[2:], [label(1), label(2, BACKGROUND, joins="road access")],
                           [{"event": "Invented fire", "effect": "road access", "id": 2}])
    assert alone == [{"lead": 1, "under": []}, {"lead": 2, "under": []}]  # a background report never leads


@pytest.mark.parametrize("cards_of_its_event, joins", [
    ([("road access", 1), (INCIDENT, 1)], INCIDENT),  # no "shipping" card: the incident card
    ([("road access", 2), ("terminal operations", 1)], "road access"),  # no incident card: the largest
], ids=["incident card", "largest card"])
def test_background_whose_card_is_missing_joins_another_card_of_its_event(cards_of_its_event, joins):
    items, labels = [], []
    for effect, count in cards_of_its_event:
        for _ in range(count):
            items.append(news(len(items) + 1))
            labels.append(label(len(items), effect))
    items.append(news(len(items) + 1))
    labels.append(label(len(items), BACKGROUND, joins="shipping"))
    newest = [{"event": "Invented fire", "effect": e, "id": next(lab["id"] for lab in labels if lab["effect"] == e)}
              for e, _ in cards_of_its_event]
    found = grouping.cards(items, labels, newest)
    card = next(c for c in found if len(items) in c["under"])
    assert labels[card["lead"] - 1]["effect"] == joins


def test_background_of_an_event_with_no_card_stays_alone():
    items = [news(1), news(2)]
    found = grouping.cards(items, [label(1, BACKGROUND, joins="shipping"), label(2, event="Other event")], [])
    assert sorted(c["lead"] for c in found) == [1, 2]


def test_the_card_keeps_its_first_report_s_place_and_earlier_also_lines():
    items = [news(1, also=[{"source": "Earlier", "url": "https://earlier.test/1"}]), news(2), news(3)]
    found = grouping.cards(items, [label(1), label(2, "shipping"), label(3)],
                           [{"event": "Invented fire", "effect": "road access", "id": 3}])
    shown, _ = grouping.build(items, found)
    assert [i["url"] for i in shown] == ["https://news.test/3", "https://news.test/2"]
    assert shown[0]["also"] == [{"source": "Invented News", "url": "https://news.test/1"},
                                {"source": "Earlier", "url": "https://earlier.test/1"}]


def test_an_answer_with_an_item_missing_is_not_used():
    assert grouping.cards([news(1), news(2)], [label(1)], []) is None
    assert grouping.cards([news(1)], [label(1), label(2)], []) is None


# --- the call -----------------------------------------------------------------------------------------


class Client:
    def __init__(self, answer=None, error=None, stop_reason="end_turn"):
        self.answer, self.error, self.stop_reason, self.requests = answer, error, stop_reason, []
        self.messages = self

    def create(self, **request):
        self.requests.append(request)
        if self.error:
            raise self.error
        text = SimpleNamespace(type="text", text=json.dumps(self.answer))
        return SimpleNamespace(content=[text], stop_reason=self.stop_reason,
                               usage=SimpleNamespace(input_tokens=1200, output_tokens=300))


REQUEST = httpx2.Request("POST", "https://api.test/v1/messages")
ANSWER = {"items": [label(1), label(2)], "newest": [{"event": "Invented fire", "effect": "road access", "id": 2}]}


def test_one_haiku_call_with_our_own_words_only():
    client = Client(ANSWER)
    result = grouping.group([news(1, article_text="never sent"), news(2)], client)
    assert result.merged == 1 and result.failures == [] and (result.calls, result.input_tokens) == (1, 1200)
    [request] = client.requests
    assert request["model"] == "claude-haiku-5-5" and request["thinking"] == {"type": "disabled"}
    assert request["output_config"]["format"]["type"] == "json_schema"
    sent = json.loads(request["messages"][0]["content"].split("\n", 1)[1])
    assert set(sent[0]) == {"id", "source", "published", "place", "rating", "affects", "title", "summary", "impact"}
    assert "never sent" not in json.dumps(request)  # no article text (hard rule 12)


def test_nothing_to_group_is_no_call():
    client = Client(ANSWER)
    assert grouping.group([news(1)], client).items == [news(1)]
    pin = news(2, source=grouping.PIN)
    assert grouping.group([news(1), pin], client).calls == 0
    assert grouping.group([news(1), news(2)], None).calls == 0
    assert client.requests == []


@pytest.mark.parametrize("client, says", [
    (Client(error=anthropic.APITimeoutError(request=REQUEST)), "the AI did not answer (timeout)"),
    (Client(error=anthropic.APIConnectionError(request=REQUEST)), "the AI did not answer (connection error)"),
    (Client(error=anthropic.InternalServerError("overloaded", response=httpx2.Response(529, request=REQUEST),
                                                body=None)), "the AI did not answer (HTTP 529)"),
    (Client(ANSWER, stop_reason="max_tokens"), "the AI's answer could not be used (stopped: max_tokens)"),
    (Client({"items": [label(1)], "newest": []}), "the AI's answer could not be used"),
    (Client({"something": "else"}), "the AI's answer could not be used"),
], ids=["timeout", "connection", "http", "cut off", "item missing", "wrong shape"])
def test_no_usable_answer_leaves_the_items_as_they_are_with_one_failure_line(client, says):
    items = [news(1), news(2)]
    result = grouping.group(items, client)
    assert result.items == items and result.merged == 0
    [failure] = result.failures
    assert failure["source"] == "Same-news grouping" and failure["error"].startswith(says)
    line = render.plain_failure(failure, reads={})
    assert line.startswith("Same-news grouping: ") and "may show on separate cards" in line


# --- in the morning run -------------------------------------------------------------------------------


class Grouping(Fake):
    def __init__(self, result=None, **kwargs):
        super().__init__(**kwargs)
        self.result = result

    def group(self, items, client):
        self.calls.append("group")
        if self.result is None:
            raise TypeError("invented bug")
        return self.result(items)


def test_the_run_publishes_the_cards_and_counts_the_call(tmp_path):
    def merge_first_two(items):
        shown, merged = grouping.build(items, [{"lead": 2, "under": [1]}] + [{"lead": n, "under": []}
                                                                             for n in range(3, len(items) + 1)])
        return grouping.GroupResult(items=shown, merged=merged, calls=1, input_tokens=1500, output_tokens=400)

    outcome, _ = go(tmp_path, Grouping(merge_first_two))
    brief = storage.read("briefs", TODAY, tmp_path)
    assert outcome.exit_code == 0 and len(brief["items"]) == 2 and brief["items"][0]["also"]
    assert brief["build"]["same_story_merged"] == 1
    assert brief["build"]["ai_usage"]["grouping"] == {"calls": 1, "input_tokens": 1500, "output_tokens": 400}


def test_a_crash_in_the_grouping_step_publishes_the_brief_unmerged_with_a_line(tmp_path):
    outcome, _ = go(tmp_path, Grouping(None))
    brief = storage.read("briefs", TODAY, tmp_path)
    assert outcome.exit_code == 0 and len(brief["items"]) == 3
    assert {"source": "Same-news grouping", "error": "unexpected error (TypeError)"} in brief["build"]["failures"]
    line = render.plain_failure({"source": "Same-news grouping", "error": "unexpected error (TypeError)"}, reads={})
    assert "fault in Haven Daily" in line and "may show on separate cards" in line


def test_no_answer_publishes_the_brief_unmerged_with_a_line(tmp_path):
    client = Client(error=anthropic.APITimeoutError(request=REQUEST))
    outcome, _ = go(tmp_path, Grouping(lambda items: grouping.group(items, client)))
    brief = storage.read("briefs", TODAY, tmp_path)
    assert outcome.exit_code == 0 and len(brief["items"]) == 3
    assert any(f["source"] == "Same-news grouping" and "(timeout)" in f["error"] for f in brief["build"]["failures"])


def test_the_reduced_brief_makes_no_grouping_call(tmp_path):
    fake = Grouping(None, summary_down=True)
    go(tmp_path, fake, last_trigger=True)
    assert "group" not in fake.calls


def test_the_spec_records_the_rule():
    spec = (ROOT / "docs" / "SPEC.md").read_text(encoding="utf-8")
    assert "#230" in spec and "one card per event and effect" in spec


def test_the_failure_source_matches_the_page_wording():
    assert grouping.SOURCE in render.STEP_FAULTS
