"""Read and check the config files in config/ (spec §5.2.1).

The files are TOML, read with Python's built-in `tomllib`, so no extra
dependency. Every check fails with a ConfigError that names the file, the
source and what is wrong, so a typo stops the run at once instead of
silently dropping a source.
"""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

CONFIG_DIR = Path(__file__).resolve().parent.parent / "config"

VERDICTS = ("use", "headline-only", "drop")
ACCESS_TYPES = ("rss", "html")

_SOURCE_FIELDS = {"id", "name", "verdict", "urls", "access", "language", "auto_keep", "note", "why", "home",
                  "permission", "enabled"}
_PERMISSION_FIELDS = ("file", "granted", "max_sentences", "impact")
_PERMISSION_FILE = re.compile(r"^docs/permissions/[\w.-]+\.md$")
_LANGUAGE = re.compile(r"^[a-z]{2}$")

# Place list (spec §5.10). "barrier" and "bridge" are Claude's additions to the
# spec's five kinds, confirmed by the owner (spec §5.10.1, 2 Nov 2026). "road" since #138:
# the A15/A20 road works of 23 Nov 2026 had no place to pick. "tunnel" and "junction" since #170 (the
# road tunnels and Kethelplein): neither is a road, so both are more specific than the A15/A20.
PLACE_KINDS = ("terminal", "area", "anchorage", "lock", "barrier", "bridge", "fairway", "road", "tunnel", "junction")
LABEL_SIDES = ("right", "left")
# The chart sheet (south, west, north, east), spec §8.1: every place must be on it.
SHEET_BBOX = (51.74, 3.40, 52.16, 4.62)
_PLACE_FIELDS = {"id", "label", "kind", "lat", "lon", "side", "osm"}
_PLACE_ID = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
_OSM_ID = re.compile(r"^(node|way|relation)/[1-9][0-9]*$")


class ConfigError(Exception):
    """A config file is missing, unreadable or breaks one of the rules."""


@dataclass(frozen=True)
class Permission:
    """A publisher's written permission for AI summaries (spec §3 rule 12, owner's decision 19 Nov 2026).

    It overrides the publisher's own robots.txt AI block, for that publisher only. In
    config/sources.toml it is one line on a headline-only source; deleting that line withdraws it.
    """

    file: str  # the saved reply, e.g. "docs/permissions/2026-11-19-rtv-rijnmond.md"
    granted: date  # the day the written permission was received
    max_sentences: int  # the summary's limit, checked in code (haven/summarise.py)
    impact: bool  # False: no "impact for planners" line for this publisher's items


@dataclass(frozen=True)
class Source:
    """One source from config/sources.toml (vocabulary: GLOSSARY.md)."""

    id: str
    name: str
    verdict: str  # "use" / "headline-only" / "drop" (spec §4)
    urls: tuple[str, ...] = ()
    access: str | None = None  # "rss" / "html"; None for dropped sources
    language: str | None = None  # two-letter code, e.g. "en", "nl"
    auto_keep: bool = False  # skips the AI relevance check (spec §5.4)
    note: str | None = None  # for people reading the config only, never shown
    why: str | None = None  # one public line on the Method page: why it is headline-only or dropped (#24)
    home: str | None = None  # the source's normal public page, linked from its name on the Method page (PR #76)
    permission: Permission | None = None  # written permission that lifts a headline-only source (#107)
    # false = paused: kept in the config with its verdict and URLs, but not read (#138)
    enabled: bool = True

    @property
    def effective_verdict(self) -> str:
        """What Haven Daily does with the source: its verdict, or "use" with written permission."""
        if self.verdict == "headline-only" and self.permission is not None:
            return "use"
        return self.verdict

    @property
    def dutch_without_permission(self) -> bool:
        """A headline-only source in another language than English (Nieuwsblad Transport): nothing of it
        is shown, because a title on the site is always English and only a summary gives Haven Daily
        something to write one from (#153, owner 26 Nov 2026). Written permission lifts it."""
        return self.effective_verdict == "headline-only" and (self.language or "en") != "en"

    @property
    def fetched(self) -> bool:
        """Dropped, paused and Dutch headline-only sources are listed for the record but never fetched."""
        return self.verdict != "drop" and self.enabled and not self.dutch_without_permission


@dataclass(frozen=True)
class FilterConfig:
    """Word lists for the rule stage of the relevance filter (spec §5.4)."""

    off_topic: dict[str, tuple[str, ...]] = field(default_factory=dict)  # language -> words


@dataclass(frozen=True)
class Place:
    """One place from config/places.toml (GLOSSARY: Place). Coordinates come from OpenStreetMap."""

    id: str
    label: str
    kind: str  # one of PLACE_KINDS
    lat: float
    lon: float
    side: str  # "right" / "left": which side of the pin number the label goes
    osm: str  # the OSM element the coordinates were taken from, e.g. "way/145614140"


@dataclass(frozen=True)
class RhineThresholds:
    """Kaub thresholds in cm from config/rhine.toml (spec §2.2). Alert/Watch at or below the low
    edges, above the high edges; Normal in between."""

    alert_at_or_below: int
    watch_at_or_below: int
    watch_above: int
    alert_above: int


_RHINE_FIELDS = ("alert_at_or_below", "watch_at_or_below", "watch_above", "alert_above")  # lowest first


@dataclass(frozen=True)
class RhineMeanings:
    """What each Kaub level means for a planner, from [kaub.meaning] in config/rhine.toml (issue #83,
    design review S6): written next to the thresholds they describe, shown next to the level."""

    normal: str
    watch_low: str
    alert_low: str
    watch_high: str
    alert_high: str


_RHINE_MEANINGS = ("normal", "watch_low", "alert_low", "watch_high", "alert_high")


def _read_toml(path: Path) -> dict:
    path = Path(path)
    try:
        with path.open("rb") as f:
            return tomllib.load(f)
    except FileNotFoundError:
        raise ConfigError(f"{path}: config file not found") from None
    except tomllib.TOMLDecodeError as e:
        raise ConfigError(f"{path.name}: not valid TOML ({e})") from None


def load_sources(path: Path = CONFIG_DIR / "sources.toml") -> tuple[Source, ...]:
    """All sources in file order, checked. Raises ConfigError on the first problem."""
    path = Path(path)
    data = _read_toml(path)
    unknown_top = set(data) - {"source"}
    if unknown_top:
        raise ConfigError(f"{path.name}: unknown section {sorted(unknown_top)[0]!r} (only [[source]] is allowed)")
    entries = data.get("source")
    if not entries:
        raise ConfigError(f"{path.name}: no [[source]] entries")
    if not isinstance(entries, list):
        raise ConfigError(f"{path.name}: 'source' must be written as [[source]] tables")

    sources: list[Source] = []
    seen: set[str] = set()
    for number, entry in enumerate(entries, start=1):
        source = _check_source(path.name, number, entry)
        if source.id in seen:
            raise ConfigError(f"{path.name}: duplicate id {source.id!r} (source #{number})")
        seen.add(source.id)
        sources.append(source)
    return tuple(sources)


def load_filter(path: Path = CONFIG_DIR / "filter.toml") -> FilterConfig:
    """Off-topic word lists, one per language. Empty lists are fine (nothing dropped by words)."""
    path = Path(path)
    data = _read_toml(path)
    unknown_top = sorted(set(data) - {"off_topic"})
    if unknown_top:
        raise ConfigError(f"{path.name}: unknown section {unknown_top[0]!r} (allowed: off_topic)")
    if "off_topic" not in data:
        raise ConfigError(f"{path.name}: missing [off_topic] section")

    off_topic: dict[str, tuple[str, ...]] = {}
    for language, words in data["off_topic"].items():
        where = f"{path.name}, off_topic.{language}"
        if not _LANGUAGE.match(language):
            raise ConfigError(f"{where}: {language!r} must be a two-letter language code such as 'en' or 'nl'")
        if not isinstance(words, list) or not all(isinstance(w, str) for w in words):
            raise ConfigError(f"{where}: must be a list of words, e.g. [\"football\"]")
        if any(not w.strip() for w in words):
            raise ConfigError(f"{where}: contains an empty word, which would match every headline")
        for word in words:
            if "*" in word[:-1] or not word.rstrip("*").strip():
                raise ConfigError(
                    f"{where}: {word!r}: a * is only allowed once, at the end of a word "
                    f"(\"voetbal*\" matches voetbalclub)")
        off_topic[language] = tuple(words)
    return FilterConfig(off_topic=off_topic)


def load_rhine(path: Path = CONFIG_DIR / "rhine.toml") -> RhineThresholds:
    """The Kaub thresholds, checked: four whole numbers of centimetres, lowest first."""
    path = Path(path)
    data = _read_toml(path)
    unknown_top = sorted(set(data) - {"kaub"})
    if unknown_top:
        raise ConfigError(f"{path.name}: unknown section {unknown_top[0]!r} (allowed: kaub)")
    if not isinstance(data.get("kaub"), dict):
        raise ConfigError(f"{path.name}: missing [kaub] section")
    kaub = data["kaub"]
    # [kaub.meaning] (the texts shown next to each level) is read by load_rhine_meanings.
    unknown = sorted(set(kaub) - set(_RHINE_FIELDS) - {"meaning"})
    if unknown:
        raise ConfigError(f"{path.name}, [kaub]: unknown field {unknown[0]!r} (allowed: {', '.join(_RHINE_FIELDS)})")
    values = []
    for name in _RHINE_FIELDS:
        if name not in kaub:
            raise ConfigError(f"{path.name}, [kaub]: missing {name!r}")
        value = kaub[name]
        if not isinstance(value, int) or isinstance(value, bool):
            raise ConfigError(f"{path.name}, [kaub]: {name} must be a whole number of centimetres, e.g. 150")
        values.append(value)
    if not all(low < high for low, high in zip(values, values[1:])):
        raise ConfigError(
            f"{path.name}, [kaub]: thresholds must be in order, each higher than the one before: "
            + " < ".join(_RHINE_FIELDS)
        )
    return RhineThresholds(*values)


def load_rhine_meanings(path: Path = CONFIG_DIR / "rhine.toml") -> RhineMeanings:
    """The planner meaning of each Kaub level, checked: five one-line texts, none missing or extra.
    Only the page needs them; the morning pipeline reads the numbers with load_rhine."""
    path = Path(path)
    load_rhine(path)  # the same file must hold good thresholds too
    meaning = _read_toml(path)["kaub"].get("meaning")
    if not isinstance(meaning, dict):
        raise ConfigError(f"{path.name}: missing [kaub.meaning] section")
    where = f"{path.name}, [kaub.meaning]"
    unknown = sorted(set(meaning) - set(_RHINE_MEANINGS))
    if unknown:
        raise ConfigError(f"{where}: unknown field {unknown[0]!r} (allowed: {', '.join(_RHINE_MEANINGS)})")
    texts = []
    for name in _RHINE_MEANINGS:
        if name not in meaning:
            raise ConfigError(f"{where}: missing {name!r}")
        text = meaning[name]
        if not isinstance(text, str) or not text.strip() or "\n" in text:
            raise ConfigError(f"{where}: {name} must be one line of text")
        texts.append(text.strip())
    return RhineMeanings(*texts)


def load_places(path: Path = CONFIG_DIR / "places.toml") -> tuple[Place, ...]:
    """The fixed place list, in file order, checked. Raises ConfigError on the first problem."""
    path = Path(path)
    data = _read_toml(path)
    unknown_top = sorted(set(data) - {"place"})
    if unknown_top:
        raise ConfigError(f"{path.name}: unknown section {unknown_top[0]!r} (only [[place]] is allowed)")
    entries = data.get("place")
    if not entries or not isinstance(entries, list):
        raise ConfigError(f"{path.name}: no [[place]] entries")

    places: list[Place] = []
    ids: set[str] = set()
    labels: set[str] = set()
    for number, entry in enumerate(entries, start=1):
        place = _check_place(path.name, number, entry)
        if place.id in ids:
            raise ConfigError(f"{path.name}: duplicate id {place.id!r} (place #{number})")
        if place.label.casefold() in labels:
            raise ConfigError(f"{path.name}: duplicate label {place.label!r} (place #{number})")
        ids.add(place.id)
        labels.add(place.label.casefold())
        places.append(place)
    return tuple(places)


def _check_place(file: str, number: int, entry: dict) -> Place:
    where = f"{file}, place #{number}"
    if isinstance(entry.get("id"), str) and entry["id"]:
        where = f"{file}, place {entry['id']!r}"

    def fail(problem: str):
        raise ConfigError(f"{where}: {problem}")

    unknown = sorted(set(entry) - _PLACE_FIELDS)
    if unknown:
        fail(f"unknown field {unknown[0]!r} (allowed: {', '.join(sorted(_PLACE_FIELDS))})")
    for name in ("id", "label", "kind", "lat", "lon", "side", "osm"):
        if name not in entry:
            fail(f"missing {name!r}")
    for name in ("id", "label", "kind", "side", "osm"):
        if not isinstance(entry[name], str) or not entry[name].strip():
            fail(f"{name!r} must be non-empty text")
    if entry["id"] == "none":
        fail("'none' can't be an id: it is the AI's answer for \"no place\"")
    if not _PLACE_ID.match(entry["id"]):
        fail(f"id {entry['id']!r} may only use lowercase letters, digits and - (e.g. \"ect-delta\")")
    if entry["kind"] not in PLACE_KINDS:
        fail(f"unknown kind {entry['kind']!r} (allowed: {', '.join(PLACE_KINDS)})")
    if entry["side"] not in LABEL_SIDES:
        fail(f"side {entry['side']!r} must be one of: {', '.join(LABEL_SIDES)}")
    if not _OSM_ID.match(entry["osm"]):
        fail(f"osm {entry['osm']!r} must name an OpenStreetMap element, e.g. \"way/145614140\"")
    for name in ("lat", "lon"):
        if isinstance(entry[name], bool) or not isinstance(entry[name], (int, float)):
            fail(f"{name!r} must be a number")
    south, west, north, east = SHEET_BBOX
    if not (south <= entry["lat"] <= north and west <= entry["lon"] <= east):
        fail(f"({entry['lat']}, {entry['lon']}) is outside the chart sheet {SHEET_BBOX} (spec §8.1)")
    return Place(id=entry["id"], label=entry["label"], kind=entry["kind"], lat=float(entry["lat"]),
                 lon=float(entry["lon"]), side=entry["side"], osm=entry["osm"])


TAG_MEANING_MAX = 240  # characters: one line in the summariser prompt
_TAG_FIELDS = {"name", "meaning"}


@dataclass(frozen=True)
class Tag:
    """One "affects" tag from config/tags.toml and what it means (spec §5.10; issue #67)."""

    name: str
    meaning: str  # one line, sent with the tag in the summariser prompt


def load_tag_list(path: Path = CONFIG_DIR / "tags.toml") -> tuple[Tag, ...]:
    """The fixed "affects" tags with their meanings, in file order (place labels are added by haven/places.py)."""
    path = Path(path)
    data = _read_toml(path)
    unknown_top = sorted(set(data) - {"tag"})
    if unknown_top:
        raise ConfigError(f"{path.name}: unknown key {unknown_top[0]!r} (only [[tag]] entries are allowed)")
    entries = data.get("tag")
    if not isinstance(entries, list) or not all(isinstance(e, dict) for e in entries):
        raise ConfigError(f"{path.name}: missing the [[tag]] list (each tag: name = ..., meaning = ...)")
    tags: list[Tag] = []
    seen: set[str] = set()
    for number, entry in enumerate(entries, start=1):
        name = entry.get("name")
        if not isinstance(name, str) or not name.strip():
            raise ConfigError(f"{path.name}: tag #{number} has no name")
        where = f"{path.name}: tag {name!r}"
        unknown = sorted(set(entry) - _TAG_FIELDS)
        if unknown:
            raise ConfigError(f"{where}: unknown field {unknown[0]!r}")
        if name.casefold() in seen:
            raise ConfigError(f"{path.name}: duplicate tag {name!r} (tags are matched ignoring upper/lower case)")
        seen.add(name.casefold())
        meaning = entry.get("meaning")
        if meaning is not None and not isinstance(meaning, str):
            raise ConfigError(f"{where}: 'meaning' must be text")
        meaning = " ".join((meaning or "").split())
        if not meaning:
            raise ConfigError(f"{where} has no meaning (one line saying what the tag is for)")
        if len(meaning) > TAG_MEANING_MAX:
            raise ConfigError(f"{where}: meaning longer than {TAG_MEANING_MAX} characters")
        tags.append(Tag(name=name, meaning=meaning))
    return tuple(tags)


def load_tags(path: Path = CONFIG_DIR / "tags.toml") -> tuple[str, ...]:
    """The tag names only, as `places.pick` matches them."""
    return tuple(tag.name for tag in load_tag_list(path))


def _check_source(file: str, number: int, entry: dict) -> Source:
    where = f"{file}, source #{number}"
    if isinstance(entry.get("id"), str) and entry["id"]:
        where = f"{file}, source {entry['id']!r}"

    def fail(problem: str):
        raise ConfigError(f"{where}: {problem}")

    unknown = sorted(set(entry) - _SOURCE_FIELDS)
    if unknown:
        fail(f"unknown field {unknown[0]!r} (allowed: {', '.join(sorted(_SOURCE_FIELDS))})")

    for name in ("id", "name", "verdict"):
        if name not in entry:
            fail(f"missing {name!r}")
        if not isinstance(entry[name], str) or not entry[name].strip():
            fail(f"{name!r} must be non-empty text")

    verdict = entry["verdict"]
    if verdict not in VERDICTS:
        fail(f"unknown verdict {verdict!r} (allowed: {', '.join(VERDICTS)})")

    urls = entry.get("urls", [])
    if not isinstance(urls, list) or not all(isinstance(u, str) for u in urls):
        fail("'urls' must be a list of web addresses")
    for url in urls:
        if not url.startswith(("https://", "http://")):
            fail(f"URL {url!r} must start with https:// or http://")

    access = entry.get("access")
    if access is not None and access not in ACCESS_TYPES:
        fail(f"unknown access {access!r} (allowed: {', '.join(ACCESS_TYPES)})")

    language = entry.get("language")
    if language is not None and (not isinstance(language, str) or not _LANGUAGE.match(language)):
        fail(f"language {language!r} must be a two-letter code such as 'en' or 'nl'")

    auto_keep = entry.get("auto_keep", False)
    if not isinstance(auto_keep, bool):
        fail("'auto_keep' must be true or false")

    note = entry.get("note")
    if note is not None and not isinstance(note, str):
        fail("'note' must be text")

    why = entry.get("why")
    if why is not None and (not isinstance(why, str) or not why.strip() or "\n" in why):
        fail("'why' must be one line of text (it is shown on the Method page)")

    home = entry.get("home")
    if home is not None and (not isinstance(home, str) or not home.startswith(("https://", "http://"))):
        fail("'home' must be one web address starting with https:// or http://")

    if verdict != "drop":
        if not urls:
            fail(f"has no URL (a {verdict!r} source is fetched, so it needs at least one)")
        for name in ("access", "language"):
            if entry.get(name) is None:
                fail(f"missing {name!r} (needed to fetch a {verdict!r} source)")

    permission = None
    if "permission" in entry:
        if verdict != "headline-only":
            fail("a permission only lifts a headline-only source (its own verdict stays headline-only)")
        permission = _check_permission(entry["permission"], fail)

    enabled = entry.get("enabled", True)
    if not isinstance(enabled, bool):
        fail("'enabled' must be true or false")

    return Source(
        id=entry["id"],
        name=entry["name"],
        verdict=verdict,
        urls=tuple(urls),
        access=access,
        language=language,
        auto_keep=auto_keep,
        note=note,
        why=why,
        home=home,
        permission=permission,
        enabled=enabled,
    )


def _check_permission(value, fail) -> Permission:
    """The one-line `permission = { file, granted, max_sentences, impact }` table (#107)."""
    if not isinstance(value, dict):
        fail("'permission' must be written as permission = { file = ..., granted = ..., "
             "max_sentences = ..., impact = ... }")
    unknown = sorted(set(value) - set(_PERMISSION_FIELDS))
    if unknown:
        fail(f"permission: unknown field {unknown[0]!r} (allowed: {', '.join(_PERMISSION_FIELDS)})")
    for name in _PERMISSION_FIELDS:
        if name not in value:
            fail(f"permission: missing {name!r}")
    file, granted, max_sentences, impact = (value[name] for name in _PERMISSION_FIELDS)
    if not isinstance(file, str) or not _PERMISSION_FILE.match(file):
        fail("permission: file must be a .md file in docs/permissions/, e.g. docs/permissions/2026-11-19-x.md")
    if not isinstance(granted, date) or isinstance(granted, datetime):
        fail("permission: granted must be a date, written as 2026-11-19 (no quotes)")
    if not isinstance(max_sentences, int) or isinstance(max_sentences, bool) or max_sentences < 1:
        fail("permission: max_sentences must be a whole number of 1 or more")
    if not isinstance(impact, bool):
        fail("permission: impact must be true or false")
    return Permission(file=file, granted=granted, max_sentences=max_sentences, impact=impact)


# ---------- config/site.toml: the site's own addresses (spec §2.3, issue #28) ----------

_SITE_FIELDS = ("base_url", "linkedin_url", "repo_url", "social_image", "social_image_alt")
# The ships switch (#156): optional fields; off when left out. `ships_ended` (#207): the first brief
# date without ships (aisstream.io shut down); from then on the PortWatch port calls take their slots.
_SITE_SWITCHES = ("ships", "ships_permission", "ships_ended")
# One https web address: a host with a dot, no spaces.
_HTTPS_URL = re.compile(r"^https://[^\s/]+\.[^\s/]+(/\S*)?$")
# A PNG file name in static/: no folders, no spaces.
_IMAGE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*\.png$")


@dataclass(frozen=True)
class SiteConfig:
    base_url: str  # where the site is published, ending with "/"
    linkedin_url: str
    repo_url: str
    social_image: str  # file name of the 1200 x 630 PNG preview card in static/
    social_image_alt: str
    # Ships on the chart (#156): off on the live site until a ship source gives written permission;
    # on needs that permission's saved reply, a .md file in docs/permissions/.
    ships: bool = False
    ships_permission: str | None = None
    # The first brief date without ships (#207, owner 11 Dec 2026: 31 Dec 2026, when aisstream.io shuts
    # down). None: no end. The switch stops new ship reads only; past briefs keep their ships.
    ships_ended: date | None = None

    def reads_ships(self, day: date) -> bool:
        """Whether the morning run for `day` reads ships (and may retry them, #207)."""
        return self.ships and (self.ships_ended is None or day < self.ships_ended)

    def port_calls_on(self, day: date) -> bool:
        """Whether the morning run for `day` reads PortWatch's port calls (#207): from `ships_ended` on."""
        return self.ships_ended is not None and day >= self.ships_ended


def load_site(path: Path = CONFIG_DIR / "site.toml") -> SiteConfig:
    """The site's own addresses and its preview image, checked. Raises ConfigError on the first problem."""
    path = Path(path)
    data = _read_toml(path)
    unknown = sorted(set(data) - set(_SITE_FIELDS) - set(_SITE_SWITCHES))
    if unknown:
        raise ConfigError(f"{path.name}: unknown field {unknown[0]!r} "
                          f"(allowed: {', '.join(_SITE_FIELDS + _SITE_SWITCHES)})")
    for name in _SITE_FIELDS:
        if name not in data:
            raise ConfigError(f"{path.name}: missing {name!r}")
    for name in ("base_url", "linkedin_url", "repo_url"):
        if not isinstance(data[name], str) or not _HTTPS_URL.match(data[name]):
            raise ConfigError(f"{path.name}: {name} must be one https:// web address, got {data[name]!r}")
    if not data["base_url"].endswith("/"):
        raise ConfigError(f"{path.name}: base_url must end with / (page addresses are added to it)")
    if not isinstance(data["social_image"], str) or not _IMAGE_NAME.match(data["social_image"]):
        raise ConfigError(f"{path.name}: social_image must be the file name of a .png in static/, "
                          f"e.g. \"social-preview.png\", got {data['social_image']!r}")
    alt = data["social_image_alt"]
    if not isinstance(alt, str) or not alt.strip() or "\n" in alt:
        raise ConfigError(f"{path.name}: social_image_alt must be one line of text")
    ships, permission = _check_ships(data, path.name)
    ended = data.get("ships_ended")
    if ended is not None and (not isinstance(ended, date) or isinstance(ended, datetime)):
        raise ConfigError(f"{path.name}: ships_ended must be a date, written as 2026-12-31 (no quotes), "
                          f"got {ended!r}")
    return SiteConfig(**{name: data[name].strip() if name == "social_image_alt" else data[name]
                         for name in _SITE_FIELDS}, ships=ships, ships_permission=permission, ships_ended=ended)


def _check_ships(data: dict, name: str) -> tuple[bool, str | None]:
    """The ships switch (#156): true or false; true only with `ships_permission`, the saved written
    permission of the ship source (docs/permissions/<file>.md, which must exist), as for RTV Rijnmond (#107)."""
    ships = data.get("ships", False)
    if not isinstance(ships, bool):
        raise ConfigError(f"{name}: ships must be true or false, got {ships!r}")
    permission = data.get("ships_permission")
    if permission is not None and (not isinstance(permission, str) or not _PERMISSION_FILE.match(permission)):
        raise ConfigError(f"{name}: ships_permission must be a .md file in docs/permissions/, "
                          f"e.g. docs/permissions/2026-12-01-aisstream.md, got {permission!r}")
    if ships and permission is None:
        raise ConfigError(f"{name}: ships = true needs ships_permission, the ship source's written permission "
                          f"(docs/permissions/<file>.md). Without one, ships stay off (#156).")
    if ships and not (CONFIG_DIR.parent / permission).is_file():
        raise ConfigError(f"{name}: ships = true, but the permission file {permission} doesn't exist")
    return ships, permission


def preview_image_size(path: Path) -> tuple[int, int] | None:
    """Width and height of a PNG, read from its header (no Pillow); None if it isn't a PNG."""
    try:
        with Path(path).open("rb") as f:
            head = f.read(24)
    except OSError:
        return None
    if len(head) < 24 or head[:8] != b"\x89PNG\r\n\x1a\n" or head[12:16] != b"IHDR":
        return None
    return int.from_bytes(head[16:20], "big"), int.from_bytes(head[20:24], "big")
