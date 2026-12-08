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
import sys
import traceback
from datetime import date, datetime, timedelta

from haven import ongoing, stories
from haven.clock import AMSTERDAM

WINDOW = timedelta(hours=24)
# The failure lines' `source` (render.STEP_FAULTS says what each means for the reader).
EARLIER_BRIEFS = "Earlier briefs"
SAME_STORY = "Same-story merge"
STILL_IN_EFFECT = "Still in effect"


def guarded(source: str, failures: list[dict] | None, call, fallback):
    """`call()`; after a crash, with a failure list: one failure line (the kind of error only) and
    `fallback`. Without a failure list the crash is raised."""
    if failures is None:
        return call()
    try:
        return call()
    except Exception as error:  # a bug of ours must not stop the morning run (hard rule 9, #229)
        traceback.print_exc(file=sys.stderr)  # the details go to the job log, not the public page
        failures.append({"source": source, "error": f"unexpected error ({type(error).__name__})"})
        return fallback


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


def combine(today: date, read_at: datetime, todays: list[dict], previous: list[tuple[str, dict]],
            failures: list[dict] | None = None):
    """Today's items with the last 24 hours, one item per story; the events still in effect; the counts.
    `failures`: where a crash in one part goes (#229); without it a crash is raised."""
    todays = list(todays)
    inside, outside = guarded(EARLIER_BRIEFS, failures, lambda: split(read_at, previous), ([], []))
    carried = guarded(EARLIER_BRIEFS, failures, lambda: _carry(todays, inside), [])
    items = todays + carried
    # Each part works on a copy, so one that crashes half-way leaves the items as they were (#229).
    items, notices = guarded(SAME_STORY, failures, lambda: stories.merge_notices(copy.deepcopy(items)),
                             (items, 0))  # one card per PIN story (#211)
    items, merged = guarded(SAME_STORY, failures, lambda: stories.merge_same_stories(copy.deepcopy(items)),
                            (items, 0))
    items, still, counts = guarded(STILL_IN_EFFECT, failures,
                                   lambda: ongoing.apply(today, copy.deepcopy(items), copy.deepcopy(outside)),
                                   (items, [], {"repeats": 0, "updates": 0}))
    return items, still, {"carried_over": len(carried), "same_story_merged": notices + merged, **counts}


def _carry(todays: list[dict], inside: list[tuple[str, dict]]) -> list[dict]:
    """The items of the last 24 hours that are not in today's list, each with the brief it came from."""
    seen = {item.get("url") for item in todays}
    carried = []
    for day, item in inside:
        if item.get("url") in seen:
            continue
        seen.add(item.get("url"))
        carried.append({**copy.deepcopy(item), "carried_from": day})
    return carried
