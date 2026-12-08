"""The merge step never stops the brief (#229, owner 8 Dec 2026; hard rule 9).

On 8 Dec the 06:25 run collected, filtered and summarised (paid for) and then stopped: the step that puts
one story on one card compared a Contargo date without a time ("2026-12-08") with a full time and raised
a TypeError, so no brief was published until 10:41. #226 fixed that value; this is about the step
itself: earlier briefs, PIN one-card, same-story merge and Still in effect each run on their own guard,
as every other step already did. A crash in one is a failure line on the page that says what it means
for the reader, and the brief is still written without that part's work.

Headlines and summaries are invented (hard rule 13); no test touches the internet or the real data/.
"""

import json
from dataclasses import replace

import pytest

from haven import ongoing, render, storage, stories
from haven.filter import FilterResult
from test_run import TODAY, Fake, go, item, summary_ai

ODD_PUBLISHED = ["2026-11-20", None, "yesterday", "2026-11-20T05:10:00", "2026-11-20T05:10:00+01:00"]
MAASVLAKTE = {"label": "Maasvlakte", "lat": 51.95, "lon": 4.03}
ODD_MAPS = [MAASVLAKTE, None, {}, {"label": None}, MAASVLAKTE]


class OddFake(Fake):
    """Five kept items at one place with every kind of date the sources give, and odd places."""

    def __init__(self):
        collected, ai = [], {}
        for n, (published, place) in enumerate(zip(ODD_PUBLISHED, ODD_MAPS), start=1):
            one = replace(item(100 + n), published=published)
            collected.append(one)
            ai[one.url] = summary_ai(n, severity="high", map=place,
                                     summary="Invented: the terminals on the Maasvlakte are closed after a fire.")
        super().__init__(collected=collected, summary_ai_for=ai)

    def filter(self, items, sources, config, now, client):
        self.calls.append("filter")
        kept = {"kept": True, "stage": "ai", "reason": "Invented"}
        return FilterResult(items=[replace(i, filter=kept) for i in items], failures=[], ai_unavailable=False)


def earlier_brief(tmp_path, day, items):
    path = tmp_path / "briefs" / f"{day}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"date": day, "items": items}), encoding="utf-8")


def stored_item(n, published, place=MAASVLAKTE, **extra):
    found = {"headline": f"Invented earlier headline {n}", "headline_en": None, "url": f"https://earlier.test/{n}",
             "source": "Invented source", "language": "en", "published": published, "severity": "high",
             "summary": "Invented: the Maasvlakte terminals are closed.", "map": place}
    found.update(extra)
    return found


def failures_of(tmp_path):
    return storage.read("briefs", TODAY, tmp_path)["build"]["failures"]


# --- odd data is handled, not only survived -----------------------------------------------------------


def test_a_run_with_odd_dates_and_places_writes_the_brief_with_no_failure(tmp_path):
    outcome, _ = go(tmp_path, OddFake())
    assert outcome.exit_code == 0
    brief = storage.read("briefs", TODAY, tmp_path)
    assert brief["items"]  # the items are there (merged or not)
    assert not [f for f in failures_of(tmp_path) if f["error"].startswith("unexpected error")]


def test_odd_items_in_earlier_briefs_never_stop_the_run(tmp_path):
    earlier_brief(tmp_path, "2026-11-19", [
        stored_item(1, "2026-11-19"),                      # a date without a time (Contargo, 8 Dec)
        stored_item(2, "2026-11-19T20:00:00+01:00"),       # a full time, same place
        stored_item(3, None),                              # no date
        stored_item(4, "last night"),                      # a date nobody can read
        stored_item(5, "2026-11-19T21:00:00", place=None),  # no zone, no place
        stored_item(6, "2026-11-19T22:00:00+01:00", headline=None, summary=None, url=None),
    ])
    outcome, _ = go(tmp_path, OddFake())
    assert outcome.exit_code == 0
    assert not [f for f in failures_of(tmp_path) if f["error"].startswith("unexpected error")]


def test_the_brief_with_odd_data_also_builds_the_page(tmp_path):
    test_odd_items_in_earlier_briefs_never_stop_the_run(tmp_path)
    only_today = tmp_path / "published"  # the earlier briefs here are stubs, not whole briefs
    only_today.mkdir()
    built = storage.path("briefs", TODAY, tmp_path)
    (only_today / built.name).write_bytes(built.read_bytes())
    render.render_site(only_today, tmp_path / "site")
    assert (tmp_path / "site" / "index.html").exists()


# --- a crash in any part of the merge step is a failure line, not a stopped run ------------------------

PARTS = [
    (ongoing, "previous_items", "Earlier briefs"),
    (stories, "merge_notices", "Same-story merge"),
    (stories, "merge_same_stories", "Same-story merge"),
    (ongoing, "apply", "Still in effect"),
]


@pytest.mark.parametrize("module, name, source", PARTS, ids=[p[1] for p in PARTS])
def test_a_crash_in_the_merge_step_is_a_failure_line_and_the_brief_is_still_written(
        tmp_path, monkeypatch, module, name, source):
    earlier_brief(tmp_path, "2026-11-19", [stored_item(1, "2026-11-20T01:00:00+01:00")])

    def crash(*args, **kwargs):
        raise TypeError("invented bug")

    monkeypatch.setattr(module, name, crash)
    outcome, _ = go(tmp_path)
    assert outcome.exit_code == 0
    brief = storage.read("briefs", TODAY, tmp_path)
    assert {"source": source, "error": "unexpected error (TypeError)"} in brief["build"]["failures"]
    assert len(brief["items"]) >= 3  # today's three kept items are still shown
    assert "invented bug" not in json.dumps(brief)  # the kind of error only, as every failure line


def test_a_broken_earlier_brief_is_skipped_and_the_other_days_still_count(tmp_path):
    earlier_brief(tmp_path, "2026-11-19", [stored_item(1, "2026-11-20T01:00:00+01:00")])
    (tmp_path / "briefs" / "2026-11-18.json").write_text("{ not json", encoding="utf-8")
    outcome, _ = go(tmp_path)
    assert outcome.exit_code == 0
    brief = storage.read("briefs", TODAY, tmp_path)
    assert "https://earlier.test/1" in [i["url"] for i in brief["items"]]  # 19 Nov is still carried
    failure = next(f for f in brief["build"]["failures"] if f["source"] == "Earlier briefs")
    assert failure["error"].startswith("unexpected error (JSONDecodeError)") and "2026-11-18" in failure["error"]


def test_without_a_failures_list_a_crash_is_still_raised(monkeypatch):
    # Tests and tools that call combine() directly see the bug itself.
    from haven import carry

    monkeypatch.setattr(stories, "merge_same_stories", lambda items: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        carry.combine(TODAY, None, [], [])


# --- what the reader sees --------------------------------------------------------------------------


@pytest.mark.parametrize("source, says", [
    ("Same-story merge", "so a story may appear more than once"),
    ("Still in effect", "so Still in effect may be incomplete"),
    ("Earlier briefs", "so items from the last 24 hours and Still in effect may be missing"),
])
def test_the_page_says_what_a_merge_step_failure_means(source, says):
    line = render.plain_failure({"source": source, "error": "unexpected error (TypeError)"}, reads={})
    assert "fault in Haven Daily" in line and says in line


def test_the_spec_records_the_rule():
    from pathlib import Path

    spec = (Path(__file__).resolve().parent.parent / "docs" / "SPEC.md").read_text(encoding="utf-8")
    assert "#229" in spec


def test_a_merge_that_crashes_half_way_leaves_no_half_merged_card(monkeypatch):
    # merge_same_stories writes "also" on the winning card as it goes: after a crash the fallback must
    # be the items as they were, never a card listing a report that is still shown on its own.
    from haven import carry

    def half_then_crash(items):
        items[0]["also"] = [{"source": "Invented", "url": items[1]["url"]}]
        raise TypeError("invented bug")

    monkeypatch.setattr(stories, "merge_same_stories", half_then_crash)
    todays = [{"headline": "A", "url": "https://a.test/1"}, {"headline": "B", "url": "https://a.test/2"}]
    failures = []
    items, _, counts = carry.combine(TODAY, None, todays, [], failures)
    assert [i.get("also") for i in items] == [None, None] and counts["same_story_merged"] == 0
    assert failures == [{"source": "Same-story merge", "error": "unexpected error (TypeError)"}]
