"""The aisstream.io adapter (#156): about 10 minutes of AIS each morning, Rotterdam area only.

Permission: the AISstream Team, 29 Nov 2026 (docs/permissions/2026-11-29-aisstream.md). The owner's
conditions: one connection of about 10 minutes each morning; the Rotterdam area only (the chart sheet);
non-commercial; credit and a link to aisstream.io; **no ship ids shown or stored** (an MMSI is only used
in memory, to join a ship's position and its static data); stop if aisstream objects.

Messages here are invented, in aisstream's documented JSON format (PositionReport, ShipStaticData). No
test touches the network: the WebSocket is a fake socket.
"""

import json
import math
import struct
from datetime import datetime, timezone
from pathlib import Path

import pytest

from haven import ais
from haven.config import SHEET_BBOX, load_places
from haven.ships import check_snapshot

ROOT = Path(__file__).resolve().parent.parent
PLACES = load_places()
PLACE_IDS = {p.id for p in PLACES}
START = datetime(2026, 11, 30, 5, 47, tzinfo=timezone.utc)
END = datetime(2026, 11, 30, 5, 57, tzinfo=timezone.utc)


def place(place_id):
    return next(p for p in PLACES if p.id == place_id)


def position(mmsi, lat, lon, nav=0, sog=0.0, cog=90.0, heading=90, name="INVENTED"):
    return {"MessageType": "PositionReport",
            "MetaData": {"MMSI": mmsi, "ShipName": name, "latitude": lat, "longitude": lon,
                         "time_utc": "2026-11-30 05:50:00.000000 +0000 UTC"},
            "Message": {"PositionReport": {"UserID": mmsi, "Latitude": lat, "Longitude": lon, "NavigationalStatus": nav,
                                           "Sog": sog, "Cog": cog, "TrueHeading": heading, "Valid": True}}}


def static(mmsi, ship_type, name="INVENTED CARRIER", length=(150, 30), draught=9.5, destination="NLRTM", width=(10, 12)):
    return {"MessageType": "ShipStaticData",
            "MetaData": {"MMSI": mmsi, "ShipName": name, "time_utc": "2026-11-30 05:51:00.000000 +0000 UTC"},
            "Message": {"ShipStaticData": {"UserID": mmsi, "Name": name + "@@@@", "Type": ship_type,
                                           "Dimension": {"A": length[0], "B": length[1], "C": width[0], "D": width[1]},
                                           "MaximumStaticDraught": draught, "Destination": destination,
                                           "CallSign": "INV123", "ImoNumber": 9000001, "Valid": True}}}


ECT = place("ect-delta")
ANCHORAGE = place("anchorage-3-east")
MESSAGES = [
    # 1. A cargo ship moored at ECT Delta (AIS can't tell container from bulk: "cargo").
    position(244000001, ECT.lat + 0.001, ECT.lon, nav=5), static(244000001, 71, name="INVENTED ONE"),
    # 2. A tanker at anchor at 3 East Anchorage.
    position(244000002, ANCHORAGE.lat, ANCHORAGE.lon + 0.002, nav=1), static(244000002, 84, name="INVENTED TWO"),
    # 3. A cargo ship under way, far from every listed terminal, area and anchorage.
    position(244000003, 51.995, 3.80, nav=0, sog=12.5, cog=95.0), static(244000003, 70, name="INVENTED THREE"),
    # 4. A passenger ship: not cargo or tanker, left out.
    position(244000004, ECT.lat, ECT.lon, nav=5), static(244000004, 60, name="INVENTED FERRY"),
    # 5. An inland barge (short and shallow): not seagoing, left out.
    position(244000005, ECT.lat, ECT.lon, nav=5), static(244000005, 79, name="INVENTED BARGE", length=(60, 25), draught=3.2,
                                                         width=(5, 6)),
    # 6. A position with no static data in the window: type unknown, left out.
    position(244000006, ECT.lat, ECT.lon, nav=5, name="INVENTED SIX"),
    # 7. Static data with no position: nowhere to put it, left out.
    static(244000007, 71, name="INVENTED SEVEN"),
]


def snapshot_of(messages=MESSAGES):
    seen = ais.Ships()
    for message in messages:
        seen.add(message)
    return seen, ais.snapshot(seen, START, END, PLACES)


# --- the subscription -----------------------------------------------------------------------------


def test_the_subscription_asks_for_the_listen_area_and_two_message_types_only():
    sub = ais.subscription("invented-key")
    south, west, north, east = ais.LISTEN_BBOX
    assert sub == {"APIKey": "invented-key", "BoundingBoxes": [[[south, west], [north, east]]],
                   "FilterMessageTypes": ["PositionReport", "ShipStaticData"]}


def test_the_listen_area_is_the_chart_sheet_less_1_5_km_on_every_side():
    # #220, owner's option (b), 6 Dec 2026: a ship at the very edge of the sheet could never be shown
    # whole (the chart ends there), so ships are collected 1.5 km inside it, from the next morning on.
    assert ais.LISTEN_MARGIN_KM == 1.5
    south, west, north, east = SHEET_BBOX
    lat_km = 111.32
    lon_km = 111.32 * math.cos(math.radians((south + north) / 2))
    expected = (round(south + 1.5 / lat_km, 4), round(west + 1.5 / lon_km, 4),
                round(north - 1.5 / lat_km, 4), round(east - 1.5 / lon_km, 4))
    assert ais.LISTEN_BBOX == expected
    assert ais.LISTEN_BBOX == (51.7535, 3.4219, 52.1465, 4.5981)


def test_a_ship_outside_the_listen_area_is_left_out():
    # aisstream sends only positions inside the box; a ship whose position is outside it anyway (6 Dec:
    # FLAG FILIA at 4.6166 E, 230 m from the sheet's east edge) is not kept.
    edge = [position(244000008, 51.80188, 4.61664, nav=0), static(244000008, 71, name="INVENTED EDGE")]
    _, snap = snapshot_of(MESSAGES + edge)
    assert "INVENTED EDGE" not in [v["name"] for v in snap["vessels"]]
    _, inner = snapshot_of(MESSAGES + [position(244000008, 51.80188, 4.59, nav=0),
                                       static(244000008, 71, name="INVENTED EDGE")])
    assert "INVENTED EDGE" in [v["name"] for v in inner["vessels"]]


def test_about_ten_minutes_each_morning():
    assert ais.LISTEN_SECONDS == 600


# --- the snapshot -----------------------------------------------------------------------------------


def test_only_seagoing_cargo_ships_and_tankers_with_a_position_are_kept():
    _, snap = snapshot_of()
    assert sorted(v["name"] for v in snap["vessels"]) == ["INVENTED ONE", "INVENTED THREE", "INVENTED TWO"]


def test_type_status_and_place():
    _, snap = snapshot_of()
    ships = {v["name"]: v for v in snap["vessels"]}
    assert (ships["INVENTED ONE"]["type"], ships["INVENTED ONE"]["status"], ships["INVENTED ONE"]["place"]) == (
        "cargo", "moored", "ect-delta")
    assert (ships["INVENTED TWO"]["type"], ships["INVENTED TWO"]["status"], ships["INVENTED TWO"]["place"]) == (
        "tanker", "anchored", "anchorage-3-east")
    assert (ships["INVENTED THREE"]["status"], ships["INVENTED THREE"]["place"]) == ("underway", None)
    assert ships["INVENTED THREE"]["speed_kn"] == 12.5 and ships["INVENTED THREE"]["heading"] == 90
    assert ships["INVENTED ONE"]["length_m"] == 180  # A + B
    assert ships["INVENTED ONE"]["width_m"] == 22  # C + D (#156: inland vessels are narrow)


# Inland tankers and barges (owner, 30 Nov 2026): the 29 Nov dry run kept 51 tankers, many at
# Waalhaven, Vondelingenplaat and Botlek; inland tankers are often 110-135 m long but at most about
# 11.45 m wide (the Rhine's limit), so a length test alone let them in.
@pytest.mark.parametrize("size, draught, kept", [
    (((80, 30), (5, 6)), 3.8, False),     # 110 x 11 m inland tanker, even loaded: left out
    (((100, 35), (5, 6)), 4.2, False),    # 135 x 11 m, the largest Rhine size: left out
    (((90, 30), (8, 9)), 6.5, True),      # 120 x 17 m seagoing tanker: kept
    (((150, 50), (5, 6)), 4.0, True),     # 200 m long: seagoing whatever its width
    (((0, 0), (0, 0)), 7.0, True),        # no sizes sent, but 7 m deep: seagoing
    (((0, 0), (0, 0)), 3.0, False),       # no sizes and shallow: not shown
])
def test_inland_vessels_are_left_out_by_their_width(size, draught, kept):
    length, width = size
    messages = [position(244000010, ECT.lat, ECT.lon, nav=5),
                static(244000010, 80, name="INVENTED SIZE", length=length, width=width, draught=draught)]
    _, snap = snapshot_of(messages)
    assert bool(snap["vessels"]) is kept


def test_the_snapshot_has_the_shared_format():
    _, snap = snapshot_of()
    assert snap["source_id"] == "aisstream" and snap["source_name"] == "aisstream.io"
    assert snap["kind"] == "positions" and snap["expected"] is None
    assert check_snapshot(snap, PLACE_IDS) == []


def test_no_ship_id_is_kept():
    # MMSI, IMO number and call sign never leave memory (owner's condition, 29 Nov 2026).
    _, snap = snapshot_of()
    text = json.dumps(snap)
    for gone in ("244000001", "9000001", "INV123", "MMSI", "Imo", "CallSign"):
        assert gone not in text


def test_counts_are_numbers_only():
    seen, snap = snapshot_of()
    counts = ais.counts(seen, snap)
    assert counts == {"messages": 12, "ships": 7, "ships_kept": 3, "ships_matched_to_places": 2}


def test_a_place_needs_to_be_near_and_of_a_kind_ships_use():
    assert ais.place_for(ECT.lat, ECT.lon, PLACES) == "ect-delta"
    assert ais.place_for(51.995, 3.80, PLACES) is None
    road = place("a15")
    assert ais.place_for(road.lat, road.lon, PLACES) != "a15"  # roads, tunnels and bridges are never a ship's place


# --- the WebSocket, standard library only -----------------------------------------------------------


def server_frame(payload: bytes, opcode=0x1, fin=True):
    head = bytes([(0x80 if fin else 0) | opcode])
    n = len(payload)
    if n < 126:
        head += bytes([n])
    elif n < 65536:
        head += bytes([126]) + struct.pack(">H", n)
    else:
        head += bytes([127]) + struct.pack(">Q", n)
    return head + payload


class FakeSocket:
    def __init__(self, data: bytes):
        self.data, self.sent = data, b""

    def recv(self, n):
        chunk, self.data = self.data[:n], self.data[n:]
        return chunk

    def sendall(self, data):
        self.sent += data


@pytest.mark.parametrize("size", [5, 300, 70000])
def test_text_frames_of_every_length_are_read(size):
    text = "x" * size
    sock = FakeSocket(server_frame(text.encode()))
    assert ais.read_message(sock) == text


def test_a_fragmented_message_is_joined_and_a_ping_is_answered():
    sock = FakeSocket(server_frame(b"he", opcode=0x1, fin=False) + server_frame(b"!", opcode=0x9)
                      + server_frame(b"llo", opcode=0x0, fin=True))
    assert ais.read_message(sock) == "hello"
    assert sock.sent[0] == 0x8A and sock.sent[1] & 0x80  # a masked pong


def test_a_close_frame_ends_the_stream():
    assert ais.read_message(FakeSocket(server_frame(b"", opcode=0x8))) is None


def test_the_client_masks_what_it_sends():
    sock = FakeSocket(b"")
    ais.send_text(sock, '{"a": 1}')
    assert sock.sent[0] == 0x81 and sock.sent[1] & 0x80
    mask, body = sock.sent[2:6], sock.sent[6:]
    assert bytes(b ^ mask[i % 4] for i, b in enumerate(body)) == b'{"a": 1}'


# --- the check run: counts only ---------------------------------------------------------------------


def test_the_check_prints_counts_only(capsys):
    def fake_listen(key, seconds):
        yield from MESSAGES

    assert ais.main(["--check", "--seconds", "120"], listen=fake_listen, key="invented-key") == 0
    out = capsys.readouterr().out
    assert out.strip().splitlines()[-1] == "messages 12 · ships 7 · ships kept 3 · ships matched to places 2"
    assert "INVENTED" not in out and "244000001" not in out and "invented-key" not in out


def test_the_check_refuses_without_a_key(capsys):
    assert ais.main(["--check"], listen=None, key=None) == 2
    assert "AISSTREAM_API_KEY" in capsys.readouterr().err


def test_read_ais_turns_a_failure_into_a_failure_line():
    def broken(key, seconds):
        raise OSError("connection refused")
        yield  # pragma: no cover

    result = ais.read_ais("invented-key", START, listen=broken, clock=lambda: END)
    assert result.snapshot is None
    assert result.failures == [{"source": "Ship positions (aisstream.io)", "error": "connection refused"}]


def test_read_ais_without_a_key_contacts_nothing():
    result = ais.read_ais(None, START, listen=None)
    assert result.snapshot is None and result.failures[0]["error"].startswith("no AISSTREAM_API_KEY")


# --- the permission and the job ---------------------------------------------------------------------


def test_the_permission_is_saved_with_the_owners_conditions():
    text = (ROOT / "docs" / "permissions" / "2026-11-29-aisstream.md").read_text(encoding="utf-8")
    # Minimal since #181: organisation, date, what is allowed, the conditions.
    assert "- **Organisation:** aisstream.io" in text and "29 November 2026" in text
    assert "one short connection" in text and "morning ship snapshot" in text
    for condition in ("about 10 minutes", "Rotterdam area only", "non-commercial", "credit", "no ship ids",
                      "stop"):
        assert condition in text.lower() or condition in text, condition


def test_the_daily_job_reads_ships_only_on_a_dry_run_preview_or_with_the_switch_on():
    daily = (ROOT / ".github" / "workflows" / "daily.yml").read_text(encoding="utf-8")
    assert "ships_preview:" in daily
    assert "AISSTREAM_API_KEY: ${{ secrets.AISSTREAM_API_KEY }}" in daily
    assert '--ships-preview' in daily and "inputs.dry_run" in daily


def test_the_connection_check_workflow_is_manual_and_prints_counts_only():
    flow = (ROOT / ".github" / "workflows" / "ais-check.yml").read_text(encoding="utf-8")
    assert "workflow_dispatch" in flow and "schedule" not in flow and "push" not in flow
    assert "python -m haven.ais --check --seconds" in flow
    assert "AISSTREAM_API_KEY: ${{ secrets.AISSTREAM_API_KEY }}" in flow


# --- the morning job: ships only when asked, during the batch wait ---------------------------------


def run_job(tmp_path, ships, ship_step):
    from dataclasses import replace as dc_replace
    from datetime import timedelta

    import test_run
    from haven import run as runner

    fake = test_run.Fake()
    ticks = iter(test_run.START + timedelta(seconds=10 * n) for n in range(1000))
    steps = dc_replace(fake.steps(), ships=ship_step)
    return runner.run(data_dir=tmp_path, utc_now=lambda: next(ticks), client=object(), fetcher=object(),
                      sources=test_run.SOURCES, filter_config=object(), steps=steps, ships=ships)


def test_without_ships_no_ship_source_is_contacted(tmp_path):
    def must_not_run(read_at):
        raise AssertionError("contacted a ship source with ships off")

    outcome = run_job(tmp_path, False, must_not_run)
    assert outcome.brief["ships"] is None


def test_with_ships_the_snapshot_goes_into_the_brief(tmp_path):
    _, snap = snapshot_of()
    outcome = run_job(tmp_path, True, lambda read_at: ais.AisResult(snapshot=snap, failures=[], counts={}))
    assert outcome.brief["ships"] == snap
    assert check_snapshot(outcome.brief["ships"], PLACE_IDS) == []


def test_a_failed_snapshot_is_a_failure_line_and_the_brief_still_builds(tmp_path):
    failed = ais.AisResult(snapshot=None, failures=[{"source": "Ship positions (aisstream.io)", "error": "timed out"}],
                           counts={})
    outcome = run_job(tmp_path, True, lambda read_at: failed)
    assert outcome.brief["ships"] is None
    assert {"source": "Ship positions (aisstream.io)", "error": "timed out"} in outcome.brief["build"]["failures"]


def test_the_ships_dial_credits_and_links_aisstream(tmp_path):
    # The owner's condition "credit and a link" (29 Nov 2026): rendered with the ship layer on.
    from dataclasses import replace as dc_replace

    from haven import config, render
    from test_render_real import make_brief

    _, snap = snapshot_of()
    briefs = tmp_path / "briefs"
    briefs.mkdir()
    (briefs / "2026-11-30.json").write_text(json.dumps(make_brief("2026-11-30", ships=snap)), encoding="utf-8")
    original = render.load_site
    render.load_site = lambda: dc_replace(config.load_site(), ships=True)
    try:
        render.render_site(briefs, tmp_path / "site")
    finally:
        render.load_site = original
    page = (tmp_path / "site" / "days" / "2026-11-30.html").read_text(encoding="utf-8")
    assert '<a href="https://aisstream.io">aisstream.io' in page
