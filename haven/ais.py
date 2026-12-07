"""The aisstream.io adapter (#156): about 10 minutes of AIS each morning, the Rotterdam area only.

Permission: aisstream.io, 29 Nov 2026 (docs/permissions/2026-11-29-aisstream.md), with the owner's
conditions: one connection of about 10 minutes each morning; the chart sheet only (LISTEN_BBOX: the
sheet less 1.5 km on every side since #220); a
non-commercial project; credit and a link to aisstream.io; **no ship ids shown or stored** (an MMSI is
used only in memory, to join a ship's position and its static data); stop if aisstream objects.

What it returns is the shared morning snapshot (haven/ships.py), `kind = "positions"`:
- only seagoing cargo ships and tankers (AIS type 70-79 "cargo", 80-89 "tanker"; AIS can't tell container
  from bulk, owner #156). "Seagoing" = at least SEAGOING_WIDTH_M wide or SEAGOING_LENGTH_M long; with no
  width sent, SEAGOING_LENGTH_M long or SEAGOING_DRAUGHT_M deep. Inland tankers and barges are often
  110-135 m long but at most about 11.45 m wide (the Rhine's limit), so the width is what leaves them
  out (owner, 30 Nov 2026: the 29 Nov dry run kept 51 tankers, many of them inland ones);
- status from the ship's own navigational status (5 moored, 1 at anchor), else from its speed and place;
- `place`: the nearest listed terminal, area or anchorage within its radius (PLACE_RADIUS_KM), or None.
  Roads, tunnels, bridges, locks and fairways are never a ship's place.

The WebSocket client is the standard library only (RFC 6455, text and binary frames, ping/pong,
fragments): the job that holds the API keys installs no extra package for it (#125).
`python -m haven.ais --check --seconds 120` is the connection test: it prints counts only.

**Connecting (#207, owner 3 Dec 2026):** up to CONNECT_TIMEOUT (60 s) for the connection, and up to 3
tries, pausing 30 s then 60 s (RETRY_PAUSES), when it fails before any data arrives (1 Dec: a 503;
3 Dec: "The read operation timed out"). Still one successful connection per run; a connection that
breaks after data arrived is not tried again. The log gets the attempt and aisstream's error only.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import math
import os
import re
import socket
import ssl
import struct
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable, Iterator

from haven.clock import AMSTERDAM
from haven.config import SHEET_BBOX, Place, load_places

__all__ = ["LISTEN_SECONDS", "AisResult", "Ships", "counts", "main", "place_for", "read_ais", "read_message",
           "send_text", "snapshot", "subscription"]

HOST = "stream.aisstream.io"
PATH = "/v0/stream"
LISTEN_SECONDS = 600  # about 10 minutes each morning (owner's condition; #156 plan)
MESSAGE_TYPES = ["PositionReport", "ShipStaticData"]
USER_AGENT = "HavenDaily-ais/1.0"  # no personal details (owner's rule, 2 Nov 2026)
SOURCE_ID, SOURCE_NAME = "aisstream", "aisstream.io"
FAILURE_SOURCE = "Ship positions (aisstream.io)"

CARGO, TANKER = range(70, 80), range(80, 90)
SEAGOING_WIDTH_M = 12.0  # inland vessels: at most ~11.45 m (Rhine); seagoing feeders and tankers are wider
SEAGOING_LENGTH_M = 140  # longer than any inland vessel (135 m), whatever its width
SEAGOING_DRAUGHT_M = 5.0  # only when no width is sent
MOORED, AT_ANCHOR = 5, 1  # AIS navigational status
STOPPED_KN = 0.5
PLACE_RADIUS_KM = {"terminal": 1.5, "area": 3.0, "anchorage": 4.0}
_KIND_ORDER = ("terminal", "area", "anchorage")  # a terminal before the area around it
NO_HEADING = 511
CONNECT_TIMEOUT = 60.0  # seconds for TCP, TLS and the WebSocket upgrade answer (was 30 s, #207)
RETRY_PAUSES = (30, 60)  # seconds before the 2nd and the 3rd try, after a failed connection (#207)

# The area listened to (#220, owner's option (b), 6 Dec 2026): the chart's sheet less 1.5 km on every
# side. A ship at the very edge of the sheet could never be shown whole, because the chart ends there.
LISTEN_MARGIN_KM = 1.5
_KM_PER_DEGREE = 111.32


def _listen_bbox(margin_km: float) -> tuple[float, float, float, float]:
    south, west, north, east = SHEET_BBOX
    lat = margin_km / _KM_PER_DEGREE
    lon = margin_km / (_KM_PER_DEGREE * math.cos(math.radians((south + north) / 2)))
    return (round(south + lat, 4), round(west + lon, 4), round(north - lat, 4), round(east - lon, 4))


LISTEN_BBOX = _listen_bbox(LISTEN_MARGIN_KM)  # (51.7535, 3.4219, 52.1465, 4.5981)


def _listened(lat: float, lon: float) -> bool:
    south, west, north, east = LISTEN_BBOX
    return south <= lat <= north and west <= lon <= east


class AisError(Exception):
    """aisstream refused or broke the connection (the message is aisstream's own, never the key)."""


# --- the subscription -----------------------------------------------------------------------------------


def subscription(key: str) -> dict:
    south, west, north, east = LISTEN_BBOX
    return {"APIKey": key, "BoundingBoxes": [[[south, west], [north, east]]], "FilterMessageTypes": MESSAGE_TYPES}


# --- the ships seen in the window ---------------------------------------------------------------------


@dataclass
class Ships:
    """What the window saw, per ship, in memory only. The MMSI is only the key of this dict."""

    messages: int = 0
    by_id: dict = field(default_factory=dict)

    def add(self, message: dict) -> None:
        self.messages += 1
        kind = message.get("MessageType")
        meta = message.get("MetaData") or {}
        body = (message.get("Message") or {}).get(kind) or {}
        ship_id = meta.get("MMSI") or body.get("UserID")
        if ship_id is None:
            return
        ship = self.by_id.setdefault(ship_id, {})
        name = _clean(body.get("Name")) or _clean(meta.get("ShipName"))
        if name:
            ship["name"] = name
        if kind == "PositionReport":
            lat = body.get("Latitude", meta.get("latitude"))
            lon = body.get("Longitude", meta.get("longitude"))
            if _number(lat) and _number(lon):
                heading = body.get("TrueHeading")
                ship.update(lat=lat, lon=lon, nav=body.get("NavigationalStatus"), sog=_float(body.get("Sog")),
                            heading=heading if _number(heading) and heading != NO_HEADING else _float(body.get("Cog")))
        elif kind == "ShipStaticData":
            size = body.get("Dimension") or {}
            length = (size.get("A") or 0) + (size.get("B") or 0)
            width = (size.get("C") or 0) + (size.get("D") or 0)
            ship.update(type=body.get("Type"), length=length or None, width=width or None,
                        draught=_float(body.get("MaximumStaticDraught")), destination=_clean(body.get("Destination")))


# UN/LOCODEs that ships often type as their destination, and the port each one is (#185). A code not
# in this table is left out, never guessed. Add a code only with its port checked in the UN/LOCODE list.
DESTINATION_CODES = {
    "NLRTM": "Rotterdam", "NLEUR": "Europoort", "NLAMS": "Amsterdam", "NLVLI": "Vlissingen",
    "NLMOE": "Moerdijk", "NLDOR": "Dordrecht", "NLTNZ": "Terneuzen", "NLIJM": "IJmuiden", "NLDZL": "Delfzijl",
    "BEANR": "Antwerp", "BEZEE": "Zeebrugge", "BEGNE": "Ghent", "BEOST": "Ostend",
    "DEHAM": "Hamburg", "DEBRV": "Bremerhaven", "DEBRE": "Bremen", "DEWVN": "Wilhelmshaven", "DEEME": "Emden",
    "DEDUI": "Duisburg",
    "GBFXT": "Felixstowe", "GBLGP": "London Gateway", "GBLON": "London", "GBTIL": "Tilbury",
    "GBSOU": "Southampton", "GBIMM": "Immingham", "GBHUL": "Hull", "GBTEE": "Teesport",
    "FRLEH": "Le Havre", "FRDKK": "Dunkirk", "DKAAR": "Aarhus", "DKCPH": "Copenhagen", "SEGOT": "Gothenburg",
    "NOOSL": "Oslo", "PLGDN": "Gdansk", "ESALG": "Algeciras", "ESVLC": "Valencia", "ESBCN": "Barcelona",
    "ITGOA": "Genoa", "IEORK": "Cork", "IEDUB": "Dublin", "CASEI": "Sept-Îles", "USNYC": "New York",
    "USHOU": "Houston", "SGSIN": "Singapore", "CNSHA": "Shanghai",
}
_CODE = re.compile(r"([A-Z]{2})[ _-]?([A-Z0-9]{3})")
# Countries whose codes ships here use. A bare five-letter word is a code only when it starts with one
# of these ("GBEAM"); otherwise it is a name ("BASEL").
_CODE_COUNTRIES = {code[:2] for code in DESTINATION_CODES} | {
    "FI", "EE", "LV", "LT", "RU", "PT", "GR", "TR", "MT", "GI", "IS", "MA", "EG", "AE", "IN", "JP", "KR", "BR",
    "ZA", "NG", "HR", "RO", "BG", "UA"}
AIS_DESTINATION_LENGTH = 20  # AIS sends at most 20 characters: a destination that long was likely cut


def clean_destination(raw) -> str | None:
    """The AIS destination as a reader can read it (#185), or None: not sent, or nothing readable in it.

    Trimmed and in title case; a UN/LOCODE from the table becomes its port ("NL RTM" → "Rotterdam");
    "A>B" gives the next port, "A<>B" both ends ("Europoort – Immingham"). A code not in the table, or
    text with fewer than three letters, is left out: never a guess."""
    text = _clean(raw)
    if not text:
        return None
    cut = len(text) == AIS_DESTINATION_LENGTH
    text = text.upper()
    if "<>" in text:
        ends = [_port(part) for part in text.split("<>")]
        ends = [end for end in ends if end]
        return " – ".join(ends) or None
    if ">" in text:
        parts = [part for part in text.split(">") if part.strip(" -=")]
        return _port(parts[-1].strip(" -=")) if parts else None
    port = _port(text)
    return port + "…" if port and cut else port


def _port(part: str) -> str | None:
    part = " ".join(part.replace("_", " ").split())
    code = part.replace(" ", "").replace("-", "")
    if code in DESTINATION_CODES:
        return DESTINATION_CODES[code]
    if _CODE.fullmatch(part) and (part != code or part[:2] in _CODE_COUNTRIES):
        return None                                                   # a code we can't read: never a guess
    words = part.split(" ")
    if len(words) > 1 and words[0] in DESTINATION_CODES:            # "NLRTM WAALHAVEN"
        return DESTINATION_CODES[words[0]] + " " + _title(" ".join(words[1:]))
    if not _readable(part):
        return None
    return _title(part)[:40].rstrip() or None


def _readable(part: str) -> bool:
    """A name a reader can read: four letters or more and a vowel; no word that mixes letters and digits
    (a reference such as "NLTLB00124…"), except an ordinal ("3E"); not only short codes ("VLA-IMM-VLA")."""
    if len(re.findall(r"[A-Z]", part)) < 4 or not re.search(r"[AEIOUY]", part):
        return False
    words = part.split(" ")
    if any(re.search(r"[A-Z]", w) and re.search(r"\d", w) and not re.fullmatch(r"\d+(E|STE|DE)", w) for w in words):
        return False
    return not all(len(chunk) <= 3 for w in words for chunk in w.split("-"))


def _title(text: str) -> str:
    """ "ROTTERDAM 3E PETROHAVEN" → "Rotterdam 3e Petrohaven"."""
    return " ".join(word.lower() if word[:1].isdigit() else "-".join(p[:1].upper() + p[1:].lower() for p in word.split("-"))
                    for word in text.split(" "))


def _clean(value) -> str | None:
    if not isinstance(value, str):
        return None
    text = " ".join(value.replace("@", " ").split())
    return text or None


def _number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _float(value) -> float | None:
    return float(value) if _number(value) else None


def _km(lat1, lon1, lat2, lon2) -> float:
    dlat, dlon = math.radians(lat2 - lat1), math.radians(lon2 - lon1)
    a = math.sin(dlat / 2) ** 2 + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(dlon / 2) ** 2
    return 6371.0 * 2 * math.asin(math.sqrt(a))


def place_for(lat: float, lon: float, places) -> str | None:
    """The listed terminal, area or anchorage the position is at, or None."""
    near = [(_KIND_ORDER.index(p.kind), _km(lat, lon, p.lat, p.lon), p.id) for p in places
            if p.kind in PLACE_RADIUS_KM and _km(lat, lon, p.lat, p.lon) <= PLACE_RADIUS_KM[p.kind]]
    return min(near)[2] if near else None


def _status(ship: dict, place: Place | None) -> str:
    if ship.get("nav") == MOORED:
        return "moored"
    if ship.get("nav") == AT_ANCHOR:
        return "anchored"
    stopped = ship.get("sog") is not None and ship["sog"] < STOPPED_KN
    if stopped and place is not None:
        return "anchored" if place.kind == "anchorage" else "moored"
    return "underway"


def _kept(ship: dict) -> str | None:
    """The snapshot type of a seagoing cargo ship or tanker with a position, else None."""
    kind = ship.get("type")
    if "lat" not in ship or not isinstance(kind, int):
        return None
    if kind not in CARGO and kind not in TANKER:
        return None
    length, width = ship.get("length") or 0, ship.get("width")
    if width:
        seagoing = width >= SEAGOING_WIDTH_M or length >= SEAGOING_LENGTH_M
    else:
        seagoing = length >= SEAGOING_LENGTH_M or (ship.get("draught") or 0) >= SEAGOING_DRAUGHT_M
    if not seagoing:
        return None
    return "tanker" if kind in TANKER else "cargo"


def snapshot(seen: Ships, start: datetime, end: datetime, places) -> dict:
    """The shared morning snapshot (haven/ships.py), with no ship id in it."""
    by_id = {p.id: p for p in places}
    vessels = []
    for ship in seen.by_id.values():
        kind = _kept(ship)
        if kind is None or not _listened(ship["lat"], ship["lon"]):
            continue
        place_id = place_for(ship["lat"], ship["lon"], places)
        vessels.append({
            "name": ship.get("name") or "Unnamed ship",
            "type": kind,
            "status": _status(ship, by_id.get(place_id)),
            "place": place_id,
            "lat": round(ship["lat"], 5), "lon": round(ship["lon"], 5),
            "heading": ship.get("heading"),
            "speed_kn": round(ship["sog"], 1) if ship.get("sog") is not None else None,
            "length_m": ship.get("length"), "width_m": ship.get("width"),
            "flag": None, "area": None,
            "destination_raw": ship.get("destination"), "destination": clean_destination(ship.get("destination")),
            "news_item": None,
        })
    vessels.sort(key=lambda v: (v["place"] is None, v["place"] or "", v["name"]))
    return {"source_id": SOURCE_ID, "source_name": SOURCE_NAME, "kind": "positions",
            "snapshot_start": _iso(start), "snapshot_end": _iso(end), "vessels": vessels, "expected": None}


def _iso(moment: datetime) -> str:
    return moment.astimezone(AMSTERDAM).replace(microsecond=0).isoformat()


def counts(seen: Ships, snap: dict | None) -> dict:
    vessels = (snap or {}).get("vessels") or []
    return {"messages": seen.messages, "ships": len(seen.by_id), "ships_kept": len(vessels),
            "ships_matched_to_places": sum(1 for v in vessels if v["place"])}


# --- the WebSocket (RFC 6455), standard library only --------------------------------------------------

_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


def _recv_exact(sock, n: int) -> bytes:
    data = b""
    while len(data) < n:
        chunk = sock.recv(n - len(data))
        if not chunk:
            raise AisError("the connection closed")
        data += chunk
    return data


def _send_frame(sock, opcode: int, payload: bytes) -> None:
    head = bytes([0x80 | opcode])
    n = len(payload)
    if n < 126:
        head += bytes([0x80 | n])
    elif n < 65536:
        head += bytes([0x80 | 126]) + struct.pack(">H", n)
    else:
        head += bytes([0x80 | 127]) + struct.pack(">Q", n)
    mask = os.urandom(4)
    sock.sendall(head + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(payload)))


def send_text(sock, text: str) -> None:
    _send_frame(sock, 0x1, text.encode("utf-8"))


def read_message(sock) -> str | None:
    """The next whole text (or binary UTF-8) message, or None when the server closes. Pings are answered."""
    parts: list[bytes] = []
    while True:
        first, second = _recv_exact(sock, 2)
        fin, opcode = first & 0x80, first & 0x0F
        n = second & 0x7F
        if n == 126:
            n = struct.unpack(">H", _recv_exact(sock, 2))[0]
        elif n == 127:
            n = struct.unpack(">Q", _recv_exact(sock, 8))[0]
        mask = _recv_exact(sock, 4) if second & 0x80 else None
        payload = _recv_exact(sock, n) if n else b""
        if mask:
            payload = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        if opcode == 0x8:
            return None
        if opcode == 0x9:
            _send_frame(sock, 0xA, payload)
            continue
        if opcode == 0xA:
            continue
        parts.append(payload)
        if fin:
            return b"".join(parts).decode("utf-8")


def _connect(timeout: float = CONNECT_TIMEOUT):
    raw = socket.create_connection((HOST, 443), timeout=timeout)
    sock = ssl.create_default_context().wrap_socket(raw, server_hostname=HOST)
    key = base64.b64encode(os.urandom(16)).decode()
    sock.sendall((f"GET {PATH} HTTP/1.1\r\nHost: {HOST}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                  f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\nUser-Agent: {USER_AGENT}\r\n\r\n").encode())
    head = b""
    while b"\r\n\r\n" not in head:
        chunk = sock.recv(1024)
        if not chunk:
            raise AisError("no answer to the WebSocket handshake")
        head += chunk
    status, *lines = head.split(b"\r\n\r\n", 1)[0].decode("latin-1").split("\r\n")
    if " 101 " not in f"{status} ":
        raise AisError(f"handshake refused ({status.strip()})")
    accept = base64.b64encode(hashlib.sha1((key + _GUID).encode()).digest()).decode()
    headers = {k.strip().lower(): v.strip() for k, v in (line.split(":", 1) for line in lines if ":" in line)}
    if headers.get("sec-websocket-accept") != accept:
        raise AisError("handshake answer doesn't match")
    return sock


def _log(line: str) -> None:
    print(f"aisstream: {line}", file=sys.stderr)  # attempts and errors only, never the key


def connect_with_retries(connect: Callable = _connect, sleep: Callable = time.sleep, pauses=RETRY_PAUSES):
    """An open connection, after at most len(pauses) + 1 tries; the last error if every try failed."""
    tries = len(pauses) + 1
    for attempt in range(1, tries + 1):
        try:
            sock = connect()
        except (OSError, AisError) as error:
            why = str(error) or type(error).__name__
            if attempt == tries:
                raise AisError(f"{tries} connection attempts failed; the last: {why}") from error
            _log(f"connection attempt {attempt} of {tries} failed ({why[:120]}); next try in {pauses[attempt - 1]} s")
            sleep(pauses[attempt - 1])
            continue
        if attempt > 1:
            _log(f"connected on attempt {attempt} of {tries}")
        return sock


def listen(key: str, seconds: float, *, connect: Callable = _connect, sleep: Callable = time.sleep) -> Iterator[dict]:
    """aisstream's messages for `seconds` from the moment it connects, one successful connection (owner's
    condition, retried only when it fails before any data), then a clean close."""
    sock = connect_with_retries(connect, sleep)
    deadline = time.monotonic() + seconds
    try:
        send_text(sock, json.dumps(subscription(key)))  # within 3 s of connecting, as aisstream asks
        while True:
            left = deadline - time.monotonic()
            if left <= 0:
                return
            sock.settimeout(max(1.0, left))
            try:
                text = read_message(sock)
            except (socket.timeout, TimeoutError):
                return
            if text is None:
                return
            message = json.loads(text)
            if isinstance(message, dict) and "error" in message:
                raise AisError(str(message["error"])[:200])
            yield message
    finally:
        try:
            _send_frame(sock, 0x8, b"")
        except OSError:
            pass
        sock.close()


# --- for the morning job ------------------------------------------------------------------------------


@dataclass(frozen=True)
class AisResult:
    snapshot: dict | None
    failures: list
    counts: dict


def read_ais(key: str | None, read_at: datetime, *, listen: Callable = listen, clock: Callable = None,
             seconds: float = LISTEN_SECONDS, places=None) -> AisResult:
    """One morning snapshot, or None and a failure line (the brief still builds: hard rule 9)."""
    if not key:
        return AisResult(None, [{"source": FAILURE_SOURCE, "error": "no AISSTREAM_API_KEY: ship positions not read"}], {})
    places = load_places() if places is None else places
    seen = Ships()
    try:
        for message in listen(key, seconds):
            seen.add(message)
    except (OSError, ValueError, AisError) as error:
        return AisResult(None, [{"source": FAILURE_SOURCE, "error": str(error) or type(error).__name__}], counts(seen, None))
    end = clock() if clock else datetime.now(AMSTERDAM)
    snap = snapshot(seen, read_at, end, places)
    return AisResult(snap, [], counts(seen, snap))


_FROM_ENV = object()


def main(argv=None, *, listen: Callable = listen, key=_FROM_ENV) -> int:
    parser = argparse.ArgumentParser(description="aisstream.io connection check: prints counts only.")
    parser.add_argument("--check", action="store_true", help="connect once and print counts (no names, no ids)")
    parser.add_argument("--seconds", type=float, default=120.0, help="how long to listen (default 120)")
    args = parser.parse_args(argv)
    if key is _FROM_ENV:
        from haven.env import load_env

        load_env()
        key = os.environ.get("AISSTREAM_API_KEY")
    if not key:
        print("AISSTREAM_API_KEY is not set (GitHub Actions secret, or .env locally).", file=sys.stderr)
        return 2
    start = datetime.now(AMSTERDAM)
    seen = Ships()
    try:
        for message in listen(key, args.seconds):
            seen.add(message)
    except (OSError, ValueError, AisError) as error:
        print(f"connection failed: {type(error).__name__}: {str(error)[:120]}", file=sys.stderr)
        print(_line(counts(seen, None)))
        return 1
    print(_line(counts(seen, snapshot(seen, start, datetime.now(AMSTERDAM), load_places()))))
    return 0


def _line(c: dict) -> str:
    return (f"messages {c['messages']} · ships {c['ships']} · ships kept {c['ships_kept']} · "
            f"ships matched to places {c['ships_matched_to_places']}")


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
