"""Ships added later to today's published brief (haven/ships_now.py), when the morning ship read
failed: the snapshot and one correction note go into the existing brief, nothing else changes,
and nothing is written when anything is wrong. No network: the ship read is a fake."""

from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path

from haven import ais, ships_now, storage
from haven.clock import AMSTERDAM

ROOT = Path(__file__).resolve().parent.parent
DAY = date(2026, 12, 3)
READ_START = datetime(2026, 12, 3, 9, 41, 7, tzinfo=AMSTERDAM)
READ_END = datetime(2026, 12, 3, 9, 51, 7, tzinfo=AMSTERDAM)
WRITTEN_AT = datetime(2026, 12, 3, 9, 51, 9, tzinfo=AMSTERDAM)
FAILURE = {"source": "Ship positions (aisstream.io)", "error": "The read operation timed out"}


def published_brief() -> dict:
    """Today's brief as the morning job wrote it, with the ship read failed."""
    return {
        "date": DAY.isoformat(), "sample": False, "built_at": "2026-12-03T06:28:19+01:00", "corrections": [],
        "status": [], "items": [], "still_in_effect": [],
        "build": {"failures": [FAILURE], "items_kept": 0}, "ships": None,
    }


def snapshot(start=READ_START, end=READ_END) -> dict:
    vessel = {"name": "INVENTED CARRIER", "type": "container", "status": "moored", "place": None,
              "lat": 51.95, "lon": 4.05, "heading": 90, "speed_kn": 0.0, "length_m": 300, "width_m": 48,
              "flag": None, "area": None, "destination_raw": "NLRTM", "destination": "Rotterdam", "news_item": None}
    return {"source_id": "aisstream", "source_name": "aisstream.io", "kind": "positions",
            "snapshot_start": start.isoformat(), "snapshot_end": end.isoformat(), "vessels": [vessel], "expected": None}


def good_read(read_at):
    assert read_at == READ_START  # the read starts at the clock's first time
    return ais.AisResult(snapshot=snapshot(), failures=[], counts={})


def failed_read(read_at):
    return ais.AisResult(snapshot=None, failures=[FAILURE], counts={})


def clock():
    times = iter([READ_START, WRITTEN_AT])
    return lambda: next(times)


def add(tmp_path, read=good_read, ships_on=True):
    return ships_now.add_ships(data_dir=tmp_path, read=read, clock=clock(), ships_on=ships_on)


def brief_file(tmp_path) -> Path:
    return storage.path("briefs", DAY, tmp_path)


def test_the_snapshot_and_one_correction_go_into_the_brief_and_nothing_else_changes(tmp_path):
    storage.write("briefs", DAY, published_brief(), tmp_path)
    outcome = add(tmp_path)
    assert outcome.exit_code == 0
    stored = storage.read("briefs", DAY, tmp_path)
    assert stored["ships"] == snapshot()
    assert len(stored["corrections"]) == 1
    expected = published_brief() | {"ships": snapshot(), "corrections": stored["corrections"]}
    assert stored == expected  # built_at, items, status and the failure line are all as published


def test_the_correction_has_the_real_time_and_the_real_read_window(tmp_path):
    storage.write("briefs", DAY, published_brief(), tmp_path)
    add(tmp_path)
    [correction] = storage.read("briefs", DAY, tmp_path)["corrections"]
    assert correction["at"] == "2026-12-03T09:51:09+01:00"
    assert "09:41–09:51" in correction["note"]
    assert "aisstream.io" in correction["note"]
    assert "\n" not in correction["note"]  # one line


def test_the_file_keeps_the_storage_format(tmp_path):
    storage.write("briefs", DAY, published_brief(), tmp_path)
    add(tmp_path)
    raw = brief_file(tmp_path).read_bytes()
    data = json.loads(raw)
    assert raw == (json.dumps(data, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")
    assert b"\r\n" not in raw


def test_a_failed_read_writes_nothing(tmp_path):
    storage.write("briefs", DAY, published_brief(), tmp_path)
    before = brief_file(tmp_path).read_bytes()
    outcome = add(tmp_path, read=failed_read)
    assert outcome.exit_code == 1
    assert "The read operation timed out" in outcome.message
    assert brief_file(tmp_path).read_bytes() == before


def test_a_snapshot_that_breaks_the_format_writes_nothing(tmp_path):
    storage.write("briefs", DAY, published_brief(), tmp_path)
    before = brief_file(tmp_path).read_bytes()
    broken = snapshot()
    broken["vessels"][0]["type"] = "submarine"
    outcome = add(tmp_path, read=lambda read_at: ais.AisResult(snapshot=broken, failures=[], counts={}))
    assert outcome.exit_code == 1
    assert brief_file(tmp_path).read_bytes() == before


def must_not_read(read_at):
    raise AssertionError("contacted the ship source")


def test_no_brief_for_today_refuses_and_creates_none(tmp_path):
    outcome = add(tmp_path, read=must_not_read)
    assert outcome.exit_code == 2
    assert not brief_file(tmp_path).exists()  # never a second (or a first) brief for the day
    assert list(tmp_path.rglob("*")) == []


def test_a_brief_that_already_has_ships_is_left_alone(tmp_path):
    storage.write("briefs", DAY, published_brief() | {"ships": snapshot()}, tmp_path)
    before = brief_file(tmp_path).read_bytes()
    outcome = add(tmp_path, read=must_not_read)
    assert outcome.exit_code == 2
    assert brief_file(tmp_path).read_bytes() == before


def test_with_the_ships_switch_off_no_ship_source_is_contacted(tmp_path):
    storage.write("briefs", DAY, published_brief(), tmp_path)
    before = brief_file(tmp_path).read_bytes()
    outcome = add(tmp_path, read=must_not_read, ships_on=False)
    assert outcome.exit_code == 2
    assert brief_file(tmp_path).read_bytes() == before


def test_only_the_brief_file_is_touched(tmp_path):
    storage.write_day(DAY, {"items": [], "status": [], "briefs": published_brief()}, tmp_path)
    others = {p: p.read_bytes() for p in tmp_path.rglob("*.json*") if p.parent.name != "briefs"}
    add(tmp_path)
    assert {p: p.read_bytes() for p in others} == others
    assert sorted(p.name for p in tmp_path.rglob("*.json*")) == ["2026-12-03.json", "2026-12-03.json",
                                                                 "2026-12-03.jsonl"]


# --- the workflow -------------------------------------------------------------------------------------


FLOW = ROOT / ".github" / "workflows" / "ships-now.yml"


def test_the_workflow_is_manual_read_only_and_never_pushes():
    flow = FLOW.read_text(encoding="utf-8")
    assert "workflow_dispatch" in flow and "schedule:" not in flow and "push:" not in flow
    assert "contents: read" in flow and ": write" not in flow
    assert "persist-credentials: false" in flow
    assert "git push" not in flow and "haven.publish" not in flow
    assert "github.ref == 'refs/heads/main'" in flow


def test_the_workflow_gives_the_aisstream_key_to_one_step_only():
    flow = FLOW.read_text(encoding="utf-8")
    assert flow.count("secrets.") == 1
    assert "AISSTREAM_API_KEY: ${{ secrets.AISSTREAM_API_KEY }}" in flow
    assert "python -m haven.ships_now" in flow
