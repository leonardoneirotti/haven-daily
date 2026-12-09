"""Same news, one card (#230, owner 8 Dec 2026): reports that say the same thing share one card.

On 8 Dec, 17 of the 23 items were about the Maasvlakte hydrogen pipeline fire and none were merged:
the word rules (#193, #199, #211) can't see that three sources wrote the same news in other words. So,
once a run, after the brief's items are put together (today's and the last 24 hours, carry.combine):

**1. Labels from the AI.** One Claude Haiku 5.5 call. It sees only Haven Daily's own words for each
item (title, summary, impact) with its source, time, map place, rating and tags: no article text, so
no publisher's text goes to an AI here (hard rule 12). For each item it gives, from fixed lists
(§5.10): `event` (a name, the same for every item about one real-world event; used as a key only,
never shown), `effect` (what the item tells a planner: road access, terminal operations, shipping,
..., "the incident itself", or "background": cause, damage, side news), `state` (started or ongoing /
ended or reopened) and, for a background item, `background_joins` (the effect whose card it goes
with). Then `newest`: for every event and effect two or more items share, the item that describes the
newest situation. It reads the text, not only the time: a page dated 09:48 may say the road reopened
at 17:00.

**2. The code decides** (the owner's rule, option B): one card per event *and effect*, so different
effects of one event stay separate cards and none is hidden behind "Also reported by":

- a PIN notice to shipping is never merged (it keeps #211's one-card rule); an item the AI calls a
  single event stays alone;
- the card's lead is the AI's newest report, if it is in the group, is not background, and no later
  report in the group says the situation ended while it says it is ongoing. **Otherwise the group is
  not merged at all**: no guess from dates, which can be out of date (owner, 8 Dec 2026: "no merge
  rather than a wrong lead");
- a report at another map place than the lead, or more than 36 hours from it, keeps its own card;
- a background item goes with its event's card for `background_joins`; if its event has no such card
  (Haiku's labels vary from run to run), with the event's "the incident itself" card, else with the
  event's card with the most reports; if its event has no card at all, it stays alone. It never leads.

**3. The card** is the lead as it is (its own rating: the situation at brief time); the others go to
its `also`, the "Also reported by" line, so every source stays linked (hard rule 1). The page itself
is unchanged (templates, CSS and scripts).

**4. Failure** (hard rule 9, #229): no answer (timeout, HTTP error) or one that can't be used, and
nothing is grouped: the brief is published unmerged with one failure line. The cost: about $0.0006 a
day (1 to 8 Dec 2026: 1,700 to 7,200 input and 100 to 1,800 output tokens, $0.0002 to $0.0016), at most
about $0.002 on a big news day.
"""

from __future__ import annotations

import copy
import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta

import anthropic

from haven import stories

MODEL = "claude-haiku-5-5"
SOURCE = "Same-news grouping"  # the failure line's source (render.STEP_FAULTS says what it means)
PIN = "PIN notices to shipping"
MAX_APART = timedelta(hours=36)
INCIDENT = "the incident itself"
BACKGROUND = "background"
EFFECTS = [INCIDENT, "road access", "terminal operations", "shipping", "rail", "barge", "pipeline or liquid bulk",
           "weather", "low water", "strike", "costs or surcharges", "other", BACKGROUND]
ONGOING, ENDED = "started or ongoing", "ended or reopened"

SYSTEM = (
    "You label the items of a daily brief for logistics planners at the Port of Rotterdam, so that reports "
    "saying the same thing can share one card. The items are in our own words (title, summary, impact). "
    "For every item give:\n\n"
    "- event: a short name for the real-world event the item is about. Write exactly the same name for every "
    "item about the same event (for example \"Maasvlakte hydrogen pipeline fire, 7 Dec\"). An item about an "
    "event no other item covers gets \"single <id>\". The cause, the damage and the side news of an event are "
    "the same event: give them its name.\n"
    "- effect: what the item mainly tells a planner, from the list. Different effects of one event (roads "
    "closed, terminals stopped, shipping restricted) are different effects. Use \"the incident itself\" for "
    "the state of the incident: a fire still burning or out, a leak stopped, a pipeline not yet safe, and when "
    "that is expected. Use \"background\" only for its cause, its damage, explainers and side news no planner "
    "acts on.\n"
    "- state: \"started or ongoing\", or \"ended or reopened\".\n"
    "- background_joins: for a background item, the effect of the same event whose card it belongs with (the "
    "main effect that event had on the port); for any other item \"none\".\n\n"
    "Then, in \"newest\", give for every event and effect that two or more items share (not background) the id "
    "of the one item that describes the newest situation. Read the text, not only the time: a page may have "
    "been updated after it was first published.\n\n"
    "Use only what the items say."
)

SCHEMA = {
    "type": "object",
    "properties": {
        "items": {"type": "array", "items": {
            "type": "object",
            "properties": {
                "id": {"type": "integer"},
                "event": {"type": "string"},
                "effect": {"type": "string", "enum": EFFECTS},
                "state": {"type": "string", "enum": [ONGOING, ENDED]},
                "background_joins": {"type": "string", "enum": [e for e in EFFECTS if e != BACKGROUND] + ["none"]},
            },
            "required": ["id", "event", "effect", "state", "background_joins"],
            "additionalProperties": False,
        }},
        "newest": {"type": "array", "items": {
            "type": "object",
            "properties": {
                "event": {"type": "string"},
                "effect": {"type": "string", "enum": [e for e in EFFECTS if e != BACKGROUND]},
                "id": {"type": "integer"},
            },
            "required": ["event", "effect", "id"],
            "additionalProperties": False,
        }},
    },
    "required": ["items", "newest"],
    "additionalProperties": False,
}

# The page shows "Same-news grouping: <error>." (render.plain_failure).
NO_ANSWER = "the AI did not answer ({problem}), so reports of the same news may show on separate cards"
UNUSABLE = "the AI's answer could not be used ({problem}), so reports of the same news may show on separate cards"


@dataclass(frozen=True)
class GroupResult:
    items: list[dict]
    merged: int = 0  # reports now listed under another report's card
    failures: list[dict] = field(default_factory=list)
    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0


def _is_pin(item: dict) -> bool:
    return item.get("source") == PIN or stories.notice_number(item) is not None


def _place(item: dict):
    return (item.get("map") or {}).get("label")


def payload(items: list[dict]) -> list[dict]:
    """What the AI sees: Haven Daily's own words for each item, numbered from 1. No article text."""
    return [{"id": n, "source": item.get("source"), "published": item.get("published"), "place": _place(item),
             "rating": item.get("severity"), "affects": item.get("affects"),
             "title": item.get("headline_en") or item.get("headline"), "summary": item.get("summary"),
             "impact": item.get("impact")} for n, item in enumerate(items, start=1)]


def request(items: list[dict]) -> dict:
    """The Messages API request: structured output, thinking off (a labelling task)."""
    return {
        "model": MODEL,
        "max_tokens": 300 + 90 * len(items),  # 1-8 Dec 2026 used at most ~55 per item
        "system": SYSTEM,
        "messages": [{"role": "user", "content": "The items of today's brief:\n"
                                                 + json.dumps(payload(items), ensure_ascii=False)}],
        "output_config": {"format": {"type": "json_schema", "schema": SCHEMA}},
        "thinking": {"type": "disabled"},
    }


def group(items: list[dict], client) -> GroupResult:
    """The items with one card per event and effect (see the module text). Never raises for an API
    problem: then the items come back as they were, with one failure line."""
    items = list(items)
    if client is None or sum(not _is_pin(item) for item in items) < 2:
        return GroupResult(items=items)  # nothing that could share a card: no call
    try:
        response = client.messages.create(**request(items))
    except anthropic.APITimeoutError:  # before APIConnectionError, its parent class
        return _failed(items, NO_ANSWER.format(problem="timeout"))
    except anthropic.APIConnectionError:
        return _failed(items, NO_ANSWER.format(problem="connection error"))
    except anthropic.APIStatusError as error:
        return _failed(items, NO_ANSWER.format(problem=f"HTTP {error.status_code}"))
    usage = getattr(response, "usage", None)
    spent = {"calls": 1, "input_tokens": getattr(usage, "input_tokens", 0) or 0,
             "output_tokens": getattr(usage, "output_tokens", 0) or 0}
    if response.stop_reason != "end_turn":
        return _failed(items, UNUSABLE.format(problem=f"stopped: {response.stop_reason}"), **spent)
    try:
        answer = json.loads(next(block.text for block in response.content if block.type == "text"))
        found = cards(items, answer["items"], answer["newest"])
    except (StopIteration, ValueError, KeyError, TypeError):
        found = None
    if found is None:
        return _failed(items, UNUSABLE.format(problem="not every item labelled once"), **spent)
    shown, merged = build(items, found)
    return GroupResult(items=shown, merged=merged, **spent)


def _failed(items: list[dict], error: str, **spent) -> GroupResult:
    return GroupResult(items=items, failures=[{"source": SOURCE, "error": error}], **spent)


def _when(item: dict) -> datetime | None:
    return stories._moment(item)


def _contradicted(items, labels, lead: int, members: list[int]) -> bool:
    """The named newest report says ongoing, but a later report in the group says it ended or reopened."""
    start = _when(items[lead - 1])
    if labels[lead]["state"] != ONGOING or start is None:
        return False
    return any(labels[n]["state"] == ENDED and (_when(items[n - 1]) or start) > start for n in members if n != lead)


def cards(items: list[dict], labels: list[dict], newest: list[dict]) -> list[dict] | None:
    """The cards from the AI's labels, as {"lead": id, "under": [ids]} (ids count from 1), in no set
    order; None when an item has no label or a label names no item. An item labelled twice (Haiku gave
    one 7 Dec report two effects, in both test runs) keeps its own card."""
    by_id = {label["id"]: label for label in labels}
    if sorted(by_id) != list(range(1, len(items) + 1)):
        return None
    twice = {n for n in by_id if sum(label["id"] == n for label in labels) > 1}
    groupable = {n for n in by_id if n not in twice and not _is_pin(items[n - 1])
                 and not by_id[n]["event"].startswith("single")}
    size: dict[tuple, int] = {}
    for n in sorted(groupable):
        if by_id[n]["effect"] != BACKGROUND:
            key = (by_id[n]["event"], by_id[n]["effect"])
            size[key] = size.get(key, 0) + 1
    groups: dict[tuple, list[int]] = {}
    for n in range(1, len(items) + 1):
        label = by_id[n]
        if n not in groupable:
            key = ("own", n)
        elif label["effect"] == BACKGROUND:
            key = _background_card(label, size) or ("own", n)
        else:
            key = (label["event"], label["effect"])
        groups.setdefault(key, []).append(n)
    named = {(x["event"], x["effect"]): x["id"] for x in newest}
    found = []
    for key, members in groups.items():
        lead = named.get(key)
        if len(members) == 1 or lead not in members or by_id[lead]["effect"] == BACKGROUND \
                or _contradicted(items, by_id, lead, members):
            found += [{"lead": n, "under": []} for n in members]  # no valid newest report: not merged
            continue
        under = []
        for n in members:
            if n == lead:
                continue
            a, b = items[lead - 1], items[n - 1]
            far = _when(a) is not None and _when(b) is not None and abs(_when(a) - _when(b)) > MAX_APART
            # A background item goes with its own event's card, wherever the damage or the cause was.
            elsewhere = by_id[n]["effect"] != BACKGROUND and _place(a) and _place(b) and _place(a) != _place(b)
            if far or elsewhere:
                found.append({"lead": n, "under": []})
            else:
                under.append(n)
        found.append({"lead": lead, "under": under})
    return found


def _background_card(label: dict, size: dict[tuple, int]) -> tuple | None:
    """The card a background item goes with: its `background_joins`; else its event's "the incident
    itself"; else its event's card with the most reports (the first on a tie); None if it has none."""
    event = label["event"]
    for effect in (label["background_joins"], INCIDENT):
        if (event, effect) in size:
            return event, effect
    own = [key for key in size if key[0] == event]
    return max(own, key=lambda key: size[key]) if own else None


def build(items: list[dict], found: list[dict]) -> tuple[list[dict], int]:
    """The brief's items with each card in its first report's place; the others in its `also`."""
    first = {}
    merged = 0
    for card in found:
        members = [card["lead"], *card["under"]]
        lead = copy.deepcopy(items[card["lead"] - 1])
        if card["under"]:
            also = list(lead.get("also") or [])
            for n in sorted(card["under"]):
                other = items[n - 1]
                also += [{"source": other.get("source"), "url": other.get("url")}, *(other.get("also") or [])]
            lead["also"] = also
            merged += len(card["under"])
        first[min(members)] = lead
    return [first[n] for n in sorted(first)], merged
