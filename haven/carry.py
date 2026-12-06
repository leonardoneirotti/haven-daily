"""The last 24 hours (#201, owner 2 Dec 2026): every brief shows all relevant items from the 24 hours before
the run, even if an earlier brief already showed them.

On 2 Dec the morning brief had one item: an extra run at 18:31 the evening before had already taken the
day's news, and the collect step keeps only links it hasn't seen. So, when a brief is built:

- **the window** is the 24 hours before the run's read time (when the sources were read);
- items from earlier briefs published in that window are **carried** into today's brief with the
  summaries and ratings stored then: no new AI call. Each keeps `carried_from`, the brief it came from;
- **one item per story** (#193, #199, #211): the PIN one-card, same-story and repeat rules apply to
  today's items and the carried ones together;
- **outside the window** "new since the last brief" stays: ongoing.apply (#199) gets the items from before
  the window, so a repeat of one of them is not new, and events from before the window are Still in effect.
"""

from __future__ import annotations

import copy
from datetime import date, datetime, timedelta

from haven import ongoing, stories
from haven.clock import AMSTERDAM

WINDOW = timedelta(hours=24)


def _published(item: dict) -> datetime | None:
    try:
        moment = datetime.fromisoformat(item["published"]) if item.get("published") else None
    except ValueError:
        return None
    if moment is not None and (moment.tzinfo is None or moment.utcoffset() is None):
        moment = moment.replace(tzinfo=AMSTERDAM)  # no time zone: Amsterdam time, as in the relevance filter
    return moment


def split(read_at: datetime, previous: list[tuple[str, dict]]) -> tuple[list, list]:
    """(day, item) pairs published in the 24 hours before `read_at`, and the rest."""
    inside, outside = [], []
    for day, item in previous:
        moment = _published(item)
        (inside if moment is not None and read_at - WINDOW <= moment <= read_at else outside).append((day, item))
    return inside, outside


def combine(today: date, read_at: datetime, todays: list[dict], previous: list[tuple[str, dict]]):
    """Today's items with the last 24 hours, one item per story; the events still in effect; the counts."""
    inside, outside = split(read_at, previous)
    seen = {item.get("url") for item in todays}
    carried = []
    for day, item in inside:
        if item.get("url") in seen:
            continue
        seen.add(item.get("url"))
        carried.append({**copy.deepcopy(item), "carried_from": day})
    items, notices = stories.merge_notices(list(todays) + carried)  # one card per PIN story (#211)
    items, merged = stories.merge_same_stories(items)
    items, still, counts = ongoing.apply(today, items, outside)
    return items, still, {"carried_over": len(carried), "same_story_merged": notices + merged, **counts}
