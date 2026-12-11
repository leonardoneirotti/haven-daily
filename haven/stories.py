"""Same-story duplicates (#193, owner 1 Dec 2026): one item per story when a brief is built.

The collect step drops links seen before, but two articles about the same event have different links:
on 1 Dec the Blankenburgverbinding closure was kept twice, from two RTV Rijnmond articles. A simple,
safe rule, on Haven Daily's own words (the English title and summary): two items are one story only
when all of these hold:

- the same map place (e.g. A20);
- published within 24 hours of each other;
- the same named structure in both: a tunnel, bridge or lock ("Blankenburg…", "Botlek…");
- an incident in both (fault, closure, accident, …);
- neither is planned work, and neither is a reopening (news of its own).

The more severe item is kept, in the first one's place; on a tie the more complete one (the longer
summary). The other's source and link go to the kept item's `also`, shown on the card as "Also reported
by …", so both sources stay linked (hard rule 1). Published briefs don't change (hard rule 11).
"""

from __future__ import annotations

import copy
import re
from datetime import datetime, timedelta

from haven.clock import AMSTERDAM

SAME_DAY = timedelta(hours=24)
_STRUCTURE = r"tunnels?|verbinding|brug|bridges?|sluis|locks?|viaduct|aquaduct"
# "Blankenburgverbinding", "Botlektunnel", "Spijkenisserbrug": the name and the structure in one word.
_COMPOUND = re.compile(rf"\b([A-Z][a-zà-ÿ]+?)(?:{_STRUCTURE})\b")
# "Blankenburg toll tunnel", "Caland Bridge": the name, then the structure.
_SEPARATE = re.compile(rf"\b([A-Z][a-zà-ÿ]+)(?:\s+(?:toll|road|rail|ring))?\s+(?i:{_STRUCTURE})\b")
_NOT_A_NAME = {"the", "a", "an", "this", "that", "both", "its", "their", "new", "old"}
_INCIDENT = re.compile(r"\b(faults?|malfunction\w*|failures?|breakdown|broke down|accidents?|crash\w*|collision|collided|"
                       r"closed|closes|closure|shut|blocked|blocks|gridlock\w*|congest\w*|storing|ongeluk|dicht)\b", re.I)
_PLANNED = re.compile(r"\b(planned|scheduled|maintenance|roadworks|road works|works?|renovation|onderhoud|werkzaamheden)\b", re.I)
_REOPENED = re.compile(r"\b(reopen\w*|re-open\w*|open again|lifted|cleared|resumed)\b", re.I)
_SEVERITY = {"high": 3, "medium": 2, "low": 1}
# PIN notices to shipping (#210): each notice has its own number in its link, and the port reuses titles
# ("Capacity Arrangement Pilots - Activate" on 1 Dec, pin-16885, and 4 Dec, pin-16899: two notices).
# Any form of the same link is the same notice (as the collect step's url_key: http/https, www., host case,
# default port, trailing /, query and #fragment), so an old notice can never come back as new.
_NOTICE = re.compile(r"^https?://(?:www\.)?pin\.portofrotterdam\.com(?::(?:80|443))?/pin-(\d+)/?(?:[?#].*)?$", re.I)
# A PIN title's "… - Activate" / "… - De-activate" ending (#199, #211); what is left is the title stem.
_SWITCH = re.compile(r"\s*[-–—]\s*(?:de-?)?activate[sd]?\s*$", re.I)
_SWITCH_OFF = re.compile(r"[-–—]\s*de-?activate[sd]?\s*$", re.I)
# A title stem's "… for small vessels" / "… for all vessels" ending (11 Dec 2026): one measure, first
# for some ships, then widened to all ("Amended Pilot Service", 10 Dec 18:35 and 22:10; 17 Nov as well).
_SCOPE = re.compile(r"\s+for\s+(\w+)\s+vessels$", re.I)
WIDEST = "all"
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def _words(item: dict) -> str:
    """Haven Daily's own words about the item: its English title (a Dutch item's) and its summary."""
    return " ".join(part for part in (item.get("headline_en"), item.get("summary")) if part)


def structures(text: str) -> set[str]:
    """The named tunnels, bridges and locks in a text, by name: {"blankenburg"}."""
    names = {m.group(1) for m in _COMPOUND.finditer(text)} | {m.group(1) for m in _SEPARATE.finditer(text)}
    return {name.lower() for name in names if name.lower() not in _NOT_A_NAME}


def _published(item: dict) -> datetime | None:
    try:
        moment = datetime.fromisoformat(item["published"]) if item.get("published") else None
    except ValueError:
        return None
    if moment is not None and (moment.tzinfo is None or moment.utcoffset() is None):
        # A date alone (a page source, e.g. Contargo "2026-12-03") has no time zone: Amsterdam time, as in
        # carry.py. Without it, comparing it with a full time stopped the 8 Dec morning run.
        moment = moment.replace(tzinfo=AMSTERDAM)
    return moment


def _segments(headline: str | None) -> set[str]:
    """A headline's parts (split on " | ", as in a news roundup), each as lower-case words, 4 words or more."""
    parts = re.split(r"\s+\|\s+", headline or "")
    words = (" ".join(re.findall(r"\w+", part.casefold())) for part in parts)
    return {part for part in words if len(part.split()) >= 4}


def notice_number(item: dict) -> str | None:
    """A PIN notice's number, from its link (pin-16899); None for any other item."""
    match = _NOTICE.match(item.get("url") or "")
    return match.group(1) if match else None


def repeats(a: dict, b: dict) -> bool:
    """The same story re-published under a new link (#199): the same headline part from the same source,
    like RTV Rijnmond's 112 roundup repeating "13 kilo cocaïne onderschept in Rotterdamse haven".
    A PIN notice is matched on its number, never its title (#210): the port reuses titles."""
    if notice_number(a) or notice_number(b):
        return notice_number(a) == notice_number(b)
    return bool(a.get("source")) and a.get("source") == b.get("source") and bool(
        _segments(a.get("headline")) & _segments(b.get("headline")))


def same_story(a: dict, b: dict) -> bool:
    if repeats(a, b):
        return True
    place_a, place_b = (a.get("map") or {}).get("label"), (b.get("map") or {}).get("label")
    if not place_a or place_a != place_b:
        return False
    when_a, when_b = _published(a), _published(b)
    if when_a is None or when_b is None or abs(when_a - when_b) > SAME_DAY:
        return False
    text_a, text_b = _words(a), _words(b)
    if not structures(text_a) & structures(text_b):
        return False
    for text in (text_a, text_b):
        if not _INCIDENT.search(text) or _PLANNED.search(text) or _REOPENED.search(text):
            return False
    return True


def title_stem(headline: str | None) -> str | None:
    """A title without its "- Activate" / "- De-activate" ending, lower case; None for any other title."""
    headline = (headline or "").strip()
    stem = _SWITCH.sub("", headline).strip()
    return stem.casefold() if stem != headline and len(stem.split()) >= 2 else None


def _moment(item: dict) -> datetime | None:
    """The item's publication time in Amsterdam time (a time without a zone is Amsterdam time)."""
    moment = _published(item)
    if moment is None:
        return None
    return moment.astimezone(AMSTERDAM) if moment.utcoffset() is not None else moment.replace(tzinfo=AMSTERDAM)


def _ended(item: dict) -> str | None:
    """ "Ended 5 Dec 10:43." from a De-activate's publication time; "Ended 5 Dec." for a date only."""
    moment = _moment(item)
    if moment is None:
        return None
    when = f"{moment.day} {_MONTHS[moment.month - 1]}"
    return f"Ended {when} {moment:%H:%M}." if "T" in (item.get("published") or "") else f"Ended {when}."


def scoped_stem(headline: str | None) -> tuple[str, str | None] | None:
    """A PIN title stem split from the ships it is for: ("amended pilot service", "small"); the scope is
    None for a title without one. None for a title that is not a PIN switch."""
    stem = title_stem(headline)
    if stem is None:
        return None
    match = _SCOPE.search(stem)
    return (stem[:match.start()], match.group(1).casefold()) if match else (stem, None)


def _lead(group: list[dict]) -> dict:
    """The notice that says the situation at brief time, from notices sorted oldest first. One scope: the
    latest. Several (11 Dec 2026): the newest notice of each scope says whether that scope is still on; the card
    is the widest one still on ("all vessels" covers small ones), else the latest one still on, else the
    latest (all ended). On 17 Nov "all vessels - De-activate" (20:18) left "small vessels" on until 18 Nov."""
    newest = {scoped_stem(item.get("headline"))[1]: item for item in group}
    on = [item for item in newest.values() if not _SWITCH_OFF.search(item.get("headline") or "")]
    if not on:
        return group[-1]
    widest = [item for scope, item in newest.items() if scope == WIDEST and item in on]
    return widest[0] if widest else max(on, key=group.index)


def merge_notices(items: list[dict]) -> tuple[list[dict], int]:
    """One card per PIN story (#211, owner 6 Dec 2026): notices with the same source, title stem and map
    place (the map place stands in for the area, which titles don't name) become the latest notice, in the
    first one's place. Latest a De-activate: its summary starts "Ended 5 Dec 10:43." and it keeps its own
    rating, the situation at brief time. Latest an Activate: still ongoing. A stem "… for small vessels" and
    "… for all vessels" is one story (11 Dec 2026); the card is the notice `_lead` picks. The notices it replaces
    go to `earlier_notices` (data only, not the "Also reported by" line). Returns the items and how many
    merged."""
    groups: dict[tuple, list[int]] = {}
    for n, item in enumerate(items):
        stem = scoped_stem(item.get("headline"))
        if stem and item.get("source"):
            groups.setdefault((item["source"], stem[0], (item.get("map") or {}).get("label")), []).append(n)
    cards: dict[int, dict] = {}
    gone: set[int] = set()
    for members in groups.values():
        if len(members) < 2:
            continue
        group = sorted((items[n] for n in members), key=lambda item: _moment(item) or datetime.min.replace(tzinfo=AMSTERDAM))
        latest = _lead(group)
        card = copy.deepcopy(latest)
        earlier = {}
        for item in group:
            for old in item.get("earlier_notices") or []:
                earlier[old["url"]] = old
            if item is not latest:
                earlier[item["url"]] = {key: item.get(key) for key in ("headline", "url", "published", "severity")}
        earlier.pop(card["url"], None)
        card["earlier_notices"] = sorted(earlier.values(), key=lambda old: _moment(old) or datetime.min.replace(tzinfo=AMSTERDAM))
        ended = _ended(latest) if _SWITCH_OFF.search(latest.get("headline") or "") else None
        if ended and card.get("summary") and not card["summary"].startswith("Ended "):
            card["summary"] = f"{ended} {card['summary']}"
        cards[members[0]] = card
        gone.update(members[1:])
    return [cards.get(n, item) for n, item in enumerate(items) if n not in gone], len(gone)


def _rank(item: dict) -> tuple[int, int]:
    return _SEVERITY.get(item.get("severity"), 0), len(item.get("summary") or "")


def merge_same_stories(items: list[dict]) -> tuple[list[dict], int]:
    """The items with one item per story, and how many were merged into another."""
    kept: list[dict] = []
    merged = 0
    for item in items:
        twin = next((n for n, earlier in enumerate(kept) if same_story(earlier, item)), None)
        if twin is None:
            kept.append(item)
            continue
        earlier = kept[twin]
        winner, loser = (item, earlier) if _rank(item) > _rank(earlier) else (earlier, item)
        winner["also"] = (list(winner.get("also") or []) + [{"source": loser["source"], "url": loser["url"]}]
                          + list(loser.get("also") or []))
        kept[twin] = winner
        merged += 1
    return kept, merged
