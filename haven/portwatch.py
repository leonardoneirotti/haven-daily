"""Port calls in Rotterdam from IMF PortWatch, weekly (#207, owner 11 Dec 2026).

aisstream.io shuts down on 31 Dec 2026, so from the 31 Dec brief on (`ships_ended` in
`config/site.toml`) the Ships slots on the page show the week's port calls instead.

**One request per run** (the fetcher reads the host's robots.txt first, as for every source; ArcGIS
answers it with HTTP 403, which RFC 9309 reads as "no rules"): a GET of PortWatch's public ArcGIS
service `Daily_Ports_Data` (not `Daily_Trade_Data`, which no longer exists although PortWatch's FAQ
still names it), port `port1114` (Rotterdam), the last 35 days, four fields only. No key, no login.

**The week:** the latest 7 days in the answer, newest first, as stored rows (date, total, cargo,
tankers), and the 7 days before as one total, for the change. A day without a row, or without a
number, is no data, never 0. PortWatch updates once a week (Tuesdays, 9 AM ET, after the morning
run), so the week is 5 to 11 days old on a brief: the page always shows its dates.

**Terms** (IMF copyright and usage, the licence of the dataset; PortWatch FAQ, read 11 Dec 2026):
statistical data may be published with attribution and without alteration; commercial redistribution
needs the IMF's permission (Haven Daily is non-commercial). The credit is PortWatch's recommended one,
`CREDIT`; no IMF logo, nothing suggesting the IMF endorses the site.

**Failure** (hard rule 9): no answer, an error answer or one that can't be used is No data with one
failure line, and the brief is published anyway.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from urllib.parse import urlencode

from haven.fetch import Fetcher, FetchError

QUERY_URL = ("https://services9.arcgis.com/weJ1QsnbMYJlCHdG/arcgis/rest/services/Daily_Ports_Data/"
             "FeatureServer/0/query")
PORT_ID = "port1114"  # Rotterdam, The Netherlands (PortWatch_ports_database)
PAGE_URL = "https://portwatch.imf.org"
FAILURE_SOURCE = "Port calls (IMF PortWatch)"
CREDIT = "Sources: Kpler; UN Global Platform; IMF PortWatch (portwatch.imf.org)."  # PortWatch's own wording
LOOK_BACK = timedelta(days=35)  # two full weeks even when the data is three weeks behind
WEEK = 7
FIELDS = ("date", "portcalls", "portcalls_cargo", "portcalls_tanker")
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
_DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


class PortWatchDataError(Exception):
    """An answer that can't be used safely. One line, naming the kind of problem only."""


@dataclass(frozen=True)
class PortCallsResult:
    snapshot: dict | None  # None: no data today
    failures: list[dict] = field(default_factory=list)


def query_url(day: date) -> str:
    """The one request: Rotterdam's daily port calls from `day` − 35 days on, newest first."""
    since = (day - LOOK_BACK).isoformat()
    return QUERY_URL + "?" + urlencode({
        "where": f"portid='{PORT_ID}' AND date >= DATE '{since}'",
        "outFields": ",".join(FIELDS),
        "orderByFields": "date DESC",
        "returnGeometry": "false",
        "f": "json",
    })


def read_port_calls(fetcher: Fetcher, read_at: datetime) -> PortCallsResult:
    """One GET, then the week. Never raises for a source problem: No data and one failure line."""
    url = query_url(read_at.date())
    try:
        response = fetcher.fetch(url)
        try:
            data = json.loads(response.body.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            raise PortWatchDataError("not JSON") from None
        return PortCallsResult(snapshot=from_answer(data, read_at))
    except FetchError as error:
        problem = str(error)
    except PortWatchDataError as error:
        problem = f"{QUERY_URL}: {error}"
    return PortCallsResult(snapshot=None, failures=[{"source": FAILURE_SOURCE, "error": problem}])


def _count(value, name: str) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise PortWatchDataError(f"feed shape changed: {name} is not a count")
    return value


def from_answer(data, read_at: datetime) -> dict:
    """The brief's `port_calls` from an ArcGIS answer. Raises PortWatchDataError."""
    if not isinstance(data, dict):
        raise PortWatchDataError("feed shape changed: the answer is not an object")
    if "error" in data:
        code = (data["error"] or {}).get("code") if isinstance(data["error"], dict) else None
        raise PortWatchDataError(f"HTTP {code} (an error in the answer)" if isinstance(code, int) and 100 <= code <= 599
                                 else "feed shape changed: an error without a code")
    features = data.get("features")
    if not isinstance(features, list):
        raise PortWatchDataError("feed shape changed: no features")
    rows: dict[date, dict] = {}
    for feature in features:
        attributes = feature.get("attributes") if isinstance(feature, dict) else None
        if not isinstance(attributes, dict) or not isinstance(attributes.get("date"), str):
            raise PortWatchDataError("feed shape changed: a row without a date")
        try:
            day = date.fromisoformat(attributes["date"][:10])
        except ValueError:
            raise PortWatchDataError("feed shape changed: a date that can't be read") from None
        if day in rows:
            raise PortWatchDataError("feed shape changed: a date twice")
        rows[day] = {"total": _count(attributes.get("portcalls"), "portcalls"),
                     "cargo": _count(attributes.get("portcalls_cargo"), "portcalls_cargo"),
                     "tankers": _count(attributes.get("portcalls_tanker"), "portcalls_tanker")}
    if not any(row["total"] is not None for row in rows.values()):
        raise PortWatchDataError(f"no port calls for Rotterdam in the last {LOOK_BACK.days} days")
    newest = max(day for day, row in rows.items() if row["total"] is not None)
    empty = {"total": None, "cargo": None, "tankers": None}
    days = [{"date": (newest - timedelta(days=n)).isoformat(), **rows.get(newest - timedelta(days=n), empty)}
            for n in range(WEEK)]
    before = [rows.get(newest - timedelta(days=n), empty)["total"] for n in range(WEEK, 2 * WEEK)]
    known = [total for total in before if total is not None]
    return {"port": PORT_ID, "read_at": read_at.isoformat(), "days": days,
            "previous_week": {"total": sum(known), "days_with_data": len(known)}}


# --- what the page shows (render.py) ----------------------------------------------------------------


def _day_month(day: date) -> str:
    return f"{day.day} {_MONTHS[day.month - 1]}"


def change_text(total: int, previous: int) -> str:
    """ "−3% vs prior week": whole percent, half away from zero, with a real minus sign."""
    percent = (total - previous) / previous * 100
    whole = int(math.floor(abs(percent) + 0.5))
    sign = "" if whole == 0 else "−" if percent < 0 else "+"
    return f"{sign}{whole}% vs prior week"


def week(snapshot: dict) -> dict:
    """The weekly line and the Details rows from a stored `port_calls`. The change only when both
    weeks have all 7 days: a week with a gap against a full one would mislead."""
    days = snapshot["days"]
    known = [row for row in days if row["total"] is not None]
    first, last = date.fromisoformat(days[-1]["date"]), date.fromisoformat(days[0]["date"])
    label = f"Port calls, {_day_month(first)}–{_day_month(last)}"
    total = sum(row["total"] for row in known)
    cargo = sum(row["cargo"] or 0 for row in known)
    tankers = sum(row["tankers"] or 0 for row in known)
    previous = snapshot["previous_week"]
    change = None
    if len(known) == WEEK and previous["days_with_data"] == WEEK and previous["total"] > 0:
        change = change_text(total, previous["total"])
    split = f"cargo {cargo} · tankers {tankers}"
    extra = f" ({change})" if change else f" · {len(known)} of {WEEK} days" if len(known) < WEEK else ""
    rows = []
    for row in days:
        day = date.fromisoformat(row["date"])
        name = f"{_DAYS[day.weekday()]} {_day_month(day)}"
        rows.append(f"{name} · no data" if row["total"] is None else
                    f"{name} · {row['total']} · {row['cargo'] if row['cargo'] is not None else 'no data'} · "
                    f"{row['tankers'] if row['tankers'] is not None else 'no data'}")
    return {"label": label, "total": total, "cargo": cargo, "tankers": tankers, "change": change,
            "days_with_data": len(known), "split": split + extra, "line": f"{label}: {total} · {split}{extra}",
            "rows": rows}
