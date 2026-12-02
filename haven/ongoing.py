"""Still in effect (#199, owner 2 Dec 2026): ongoing events stay visible until they end.

When a brief is built, the briefs of the 14 days before today are read for **lasting events**: items whose
own words (Haven Daily's English title and summary) say something is closed, restricted, under works,
disrupted, out of order, at low water or on strike, rated High or Medium, and not already reopened,
lifted or over; or items with an end date the source states (`ends_on`, from the summariser's verified
`ends_phrase`, or a strike's end date). Short events (an accident, a crash, a jam, a lost load) are not
lasting. An event ends:

- on its end date;
- when a later item about the same event says it reopened, was lifted, de-activated or ended (of the same
  kind: a reopening after a fault doesn't end planned works);
- with no end date, 3 days after its last article ("no end date given").

**One event:** the same named structures (tunnel, bridge, lock: exactly the same set, so a reopening of one
tunnel doesn't end works on two), or the same source and title stem (a PIN notice's "… - Activate" and
"… - De-activate"). Events still in effect go into the brief's `still_in_effect`, shown in a compact
section below the numbered news: never numbered and never "new". A later article about the same event
updates the event's "latest report" link and is not shown as a new item, and neither is a **repeat**: a
story re-published under a new link (stories.repeats, like RTV Rijnmond's 112 roundup on 2 Dec).
Published briefs don't change; no map markers (owner, 2 Dec 2026).
"""

from __future__ import annotations

import json
import re
from datetime import date, datetime, timedelta
from pathlib import Path

from haven import stories
from haven.summarise import published_day

LOOK_BACK_DAYS = 14
NO_END_DAYS = 3
_LASTING = re.compile(r"\b(closed|closes|closure|shut|restrict\w*|suspended|out of order|roadworks|road works|"
                      r"maintenance|works|disrupt\w*|low water|strikes?|striking|walkout|blocked|diversions?|"
                      r"detours?|in force|arrangement)\b", re.I)
_SHORT = re.compile(r"\b(accident|crash\w*|collision|collided|hits?|broke down|breaks down|broken-down|breakdown|"
                    r"stuck|jam|tailback|queue|loses|lost (?:part of )?its load)\b", re.I)
_OVER = re.compile(r"\b(reopen\w*|re-open\w*|lifted|ended|is over|cleared|resumed|de-activat\w*|deactivat\w*|"
                   r"no longer|completed|finished)\b", re.I)
_STEM = re.compile(r"\s*[-–—]\s*(?:de-?)?activate[sd]?\s*$", re.I)
repeats = stories.repeats  # the same headline part from the same source: one story (#199)


def _words(item: dict) -> str:
    return " ".join(part for part in (item.get("headline_en") or item.get("headline"), item.get("summary")) if part)


def _ends_on(item: dict) -> date | None:
    end = item.get("ends_on") or ((item.get("strike") or {}).get("end") if isinstance(item.get("strike"), dict) else None)
    try:
        return date.fromisoformat(end) if end else None
    except ValueError:
        return None


def _over(item: dict) -> bool:
    return bool(_OVER.search(_words(item)))


def _kind(item: dict) -> str:
    return "planned" if stories._PLANNED.search(_words(item)) else "incident"


def lasting(item: dict) -> bool:
    """A lasting event: something in effect beyond the day it was reported, and not already over."""
    if _over(item):
        return False
    if _ends_on(item):
        return True
    words = _words(item)
    return (item.get("severity") in ("high", "medium") and bool(_LASTING.search(words))
            and not _SHORT.search(words))


def _stem(item: dict) -> str | None:
    headline = item.get("headline") or ""
    stem = _STEM.sub("", headline).strip()
    return stem.casefold() if stem != headline.strip() and len(stem.split()) >= 2 else None


def same_event(a: dict, b: dict) -> bool:
    names_a, names_b = stories.structures(_words(a)), stories.structures(_words(b))
    if names_a and names_a == names_b:
        return True
    stem_a, stem_b = _stem(a), _stem(b)
    return bool(stem_a) and stem_a == stem_b and a.get("source") == b.get("source")


def _when(item: dict, day: str) -> datetime:
    try:
        moment = datetime.fromisoformat(item["published"]) if item.get("published") else None
    except ValueError:
        moment = None
    return moment.replace(tzinfo=None) if moment else datetime.fromisoformat(day)


def previous_items(today: date, briefs_dir: Path) -> list[tuple[str, dict]]:
    """(brief date, item) for every item in the briefs of the 14 days before today."""
    found = []
    for offset in range(LOOK_BACK_DAYS, 0, -1):
        day = (today - timedelta(days=offset)).isoformat()
        path = Path(briefs_dir) / f"{day}.json"
        if path.exists():
            brief = json.loads(path.read_text(encoding="utf-8"))
            found += [(day, item) for item in brief.get("items", [])]
    return found


def apply(today: date, todays: list[dict], previous: list[tuple[str, dict]]) -> tuple[list[dict], list[dict], dict]:
    """Today's items without repeats and updates; the events still in effect; and how many of each."""
    counts = {"repeats": 0, "updates": 0}
    events: list[dict] = []

    def open_event(item):
        return next((e for e in reversed(events) if not e["ended"]
                     and any(same_event(x, item) for x in e["items"])), None)

    for day, item in sorted(previous, key=lambda pair: _when(pair[1], pair[0])):
        event = open_event(item)
        if event is not None:
            if _over(item):
                event["ended"] = _kind(item) == event["kind"] or bool(_stem(item))
                continue
            event["items"].append(item)
            event["latest"] = item
            continue
        if lasting(item):
            events.append({"day": day, "first": item, "items": [item], "latest": item, "kind": _kind(item),
                           "ended": False})

    kept = []
    for item in todays:
        earlier = next((x for _, x in previous if repeats(x, item)), None)
        if earlier is not None:
            counts["repeats"] += 1
            event = next((e for e in events if not e["ended"] and earlier in e["items"]), None)
            if event is not None:
                event["latest"] = item
            continue
        event = open_event(item)
        if event is not None and not _over(item):
            event["items"].append(item)
            event["latest"] = item
            counts["updates"] += 1
            continue
        if event is not None and (_kind(item) == event["kind"] or _stem(item)):
            event["ended"] = True
        kept.append(item)

    still = []
    for event in events:
        if event["ended"]:
            continue
        ends = max((d for d in map(_ends_on, event["items"]) if d), default=None)
        last_day = published_day(event["latest"].get("published")) or date.fromisoformat(event["day"])
        if ends is not None and ends < today:
            continue
        if ends is None and (today - last_day).days > NO_END_DAYS:
            continue
        first, latest = event["first"], event["latest"]
        since = published_day(first.get("published")) or date.fromisoformat(event["day"])
        still.append({
            "title": first.get("headline_en") or first.get("headline"),
            "source": first.get("source"),
            "url": first.get("url"),
            "day": event["day"],
            "since": since.isoformat(),
            "until": ends.isoformat() if ends else None,
            "place": (first.get("map") or {}).get("label"),
            "latest": None if latest is first else {"source": latest.get("source"), "url": latest.get("url"),
                                                    "published": latest.get("published")},
            "_last": _when(latest, event["day"]),
        })
    still.sort(key=lambda entry: entry["_last"], reverse=True)
    for entry in still:
        del entry["_last"]
    return kept, still, counts
