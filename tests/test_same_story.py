"""Same-story duplicates (#193, owner 1 Dec 2026): one item per story.

On 1 Dec the first launch run kept the same Blankenburgverbinding closure twice, from two RTV Rijnmond
articles: the duplicate check only compares links. When a new brief is built, two items are one story
only when all of these hold:

- the same map place (e.g. A20);
- published within 24 hours of each other;
- the same named structure (tunnel, bridge, lock; e.g. "Blankenburg…") in their own summaries;
- an incident in both (fault, closure, accident, …);
- neither is planned work, and neither is a reopening.

The more severe item is kept (on a tie the more complete one: the longer summary). The other's source
and link go on the card as "Also reported by …", so both sources stay linked (hard rule 1). Published
briefs don't change (hard rule 11): the rule runs only when a brief is built.
"""

import copy
import json
import re
from pathlib import Path

from haven import render, stories
from test_render_real import make_brief, render_days

ROOT = Path(__file__).resolve().parent.parent
RUN = (ROOT / "haven" / "run.py").read_text(encoding="utf-8")
SPEC = (ROOT / "docs" / "SPEC.md").read_text(encoding="utf-8")
DEC1 = json.loads((ROOT / "data" / "briefs" / "2026-12-01.json").read_text(encoding="utf-8"))["items"]


def item(summary, place="A15", severity="medium", published="2026-12-01T07:00:00+01:00", url="https://example.com/a",
         source="Invented source", headline="Invented headline"):
    return {"headline": headline, "headline_en": None, "summary": summary, "impact": None, "affects": [],
            "map": {"label": place, "lat": 51.9, "lon": 4.2, "side": "right"} if place else None,
            "severity": severity, "published": published, "url": url, "source": source, "language": "en"}


# --- the stored 1 Dec brief ------------------------------------------------------------------------------
# Since #195 the published 1 Dec brief has the rule applied (tests/test_dec1_and_fixes.py); here, that
# what is left of it has nothing more to merge, and the different events on and near the A20 stayed.


def test_on_1_december_nothing_more_merges_and_the_different_events_stayed():
    merged, count = stories.merge_same_stories(copy.deepcopy(DEC1))
    # Since #199 a repeat is one story too: RTV Rijnmond's 112 roundup repeats the cocaine item. Nothing else.
    assert count == 1 and len(merged) == len(DEC1) - 1
    roundup = next(i for i in merged if i.get("also") and "cocaïne" in i["headline"])
    assert len(roundup["also"]) == 1
    headlines = " ".join(i["headline"] for i in DEC1)
    assert "weer vrij" in headlines                  # the tunnel's reopening (no place)
    assert "Aan deze tunnels en wegen wordt deze week gewerkt" in headlines    # the A15 roadworks
    assert sum(1 for i in DEC1 if i.get("also")) == 1


# --- different events stay apart --------------------------------------------------------------------------


def test_different_structures_on_the_same_road_stay_apart():
    a = item("A fault has closed the Botlektunnel (A15) in both directions.")
    b = item("A crash blocks the A15 near the Thomassentunnel; traffic is congested.", url="https://example.com/b")
    assert not stories.same_story(a, b)


def test_planned_works_and_an_incident_at_the_same_tunnel_stay_apart():
    a = item("A fault has closed the Botlektunnel (A15).")
    b = item("Planned maintenance closes the Botlektunnel (A15) tonight.", url="https://example.com/b")
    assert not stories.same_story(a, b)


def test_a_closure_and_its_reopening_stay_apart():
    a = item("A fault has closed the Botlektunnel (A15).")
    b = item("The Botlektunnel (A15) reopened after the fault this morning.", url="https://example.com/b")
    assert not stories.same_story(a, b)


def test_the_same_tunnel_on_other_days_or_at_other_places_stays_apart():
    a = item("A fault has closed the Botlektunnel (A15).")
    assert not stories.same_story(a, item("A fault has closed the Botlektunnel (A15).", url="https://example.com/b",
                                          published="2026-12-03T07:00:00+01:00"))
    assert not stories.same_story(a, item("A fault has closed the Botlektunnel (A15).", url="https://example.com/b",
                                          place="Botlek"))
    assert not stories.same_story(a, item("A fault has closed the Botlektunnel (A15).", url="https://example.com/b",
                                          place=None))


def test_a_date_without_a_time_is_amsterdam_and_never_stops_the_run():
    # 8 Dec 2026: the morning run stopped ("can't subtract offset-naive and offset-aware datetimes"). A page
    # source gives a date alone (Contargo: "2026-12-03", the 4 Dec item at ECT Delta), which has no time
    # zone; an item at the same place with a full time made same_story subtract the two. No time zone means
    # Amsterdam time, as in carry.py and the relevance filter.
    dated = item("A fault has closed the Botlektunnel (A15).", published="2026-12-01", url="https://example.com/a")
    timed = item("The Botlektunnel (A15) is closed by a malfunction.", published="2026-12-01T07:00:00+01:00",
                 url="https://example.com/b", source="Another source")
    assert stories.same_story(dated, timed) and stories.same_story(timed, dated)
    later = dict(timed, published="2026-12-03T07:00:00+01:00")
    assert not stories.same_story(dated, later)
    merged, count = stories.merge_same_stories([timed, dated, later])
    assert count == 1 and len(merged) == 2


def test_the_same_closure_twice_is_one_story_and_the_more_severe_is_kept():
    a = item("A fault has closed the Botlektunnel (A15).", severity="medium", url="https://example.com/a")
    b = item("The Botlektunnel (A15) is closed by a malfunction; traffic is gridlocked.", severity="high",
             url="https://example.com/b", source="Another source")
    assert stories.same_story(a, b)
    merged, count = stories.merge_same_stories([a, b])
    assert count == 1 and [i["url"] for i in merged] == ["https://example.com/b"]
    assert merged[0]["also"] == [{"source": "Invented source", "url": "https://example.com/a"}]


def test_on_a_tie_the_more_complete_item_is_kept_in_the_first_ones_place():
    a = item("A fault has closed the Botlektunnel (A15).", url="https://example.com/a")
    b = item("A fault has closed the Botlektunnel (A15) in both directions; traffic is congested for hours.",
             url="https://example.com/b")
    other = item("Fog at the Maasvlakte.", place="Maasvlakte II", url="https://example.com/c")
    merged, _ = stories.merge_same_stories([a, other, b])
    assert [i["url"] for i in merged] == ["https://example.com/b", "https://example.com/c"]


# --- the run and the page ----------------------------------------------------------------------------------


def test_the_run_merges_before_writing_the_brief():
    # Inside carry.combine since #201 (today's items and the last 24 hours together).
    assert "carry.combine(today, read_at, shown," in RUN
    assert '"same_story_merged":' in RUN


def test_the_card_links_the_other_report(tmp_path):
    merged = item("A fault has closed the Botlektunnel (A15).", severity="high")
    merged["also"] = [{"source": "Another source", "url": "https://example.com/second"}]
    html = next(iter(render_days(tmp_path, make_brief(items=[merged])).values()))
    card = html[html.index('id="item-1"'):]
    assert re.search(r'class="item-also">Also reported by <a href="https://example.com/second">Another source</a>', card)


def test_an_item_without_also_shows_no_line(tmp_path):
    html = next(iter(render_days(tmp_path, make_brief(items=[item("Fog at the Maasvlakte.", place=None)])).values()))
    assert "item-also" not in html


def test_the_spec_records_the_rule():
    assert "**Same-story duplicates** *(#193" in SPEC
