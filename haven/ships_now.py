"""Add ships to today's brief when the morning ship read failed (#207; from draft PR #205).

The daily job's last trigger (06:45 UTC, 07:45 Amsterdam in winter) runs `python -m haven.run
--ships-only` when the guard finds today's brief with `"ships": null` and a failure line from the
ship step (haven/guard.py). This reads one ship snapshot from aisstream.io now (the morning job's own
read, haven/ais.py: one successful connection of about 10 minutes) and puts it into that brief, with
one correction note (hard rule 11). Nothing else in the brief changes; the morning failure line stays,
because it is still true. It never creates a brief and never calls the AI.

It writes nothing, and says why, when: there is no brief for today, the brief already has ships, the
ships switch (config/site.toml) is off, the read fails, the window had no messages at all, or the
snapshot breaks the format. Exit 0 = ships added, 1 = the read failed, 2 = nothing to do.

`haven.publish` accepts this one change to a published brief and nothing else (ships from null to a
snapshot, plus exactly one new correction, today's brief only).
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable

from haven import ais, storage
from haven.clock import AMSTERDAM
from haven.clock import now as amsterdam_now
from haven.ships import check_snapshot

__all__ = ["Added", "add_ships"]


@dataclass(frozen=True)
class Added:
    exit_code: int
    message: str


def _read(read_at: datetime) -> ais.AisResult:
    return ais.read_ais(os.environ.get("AISSTREAM_API_KEY"), read_at)


def _hhmm(moment: str) -> str:
    return datetime.fromisoformat(moment).astimezone(AMSTERDAM).strftime("%H:%M")


def add_ships(*, data_dir: Path = storage.DATA_DIR, read: Callable = _read, clock: Callable = amsterdam_now,
              ships_on: bool | None = None) -> Added:
    """Today's brief with ships added and one correction, or nothing written (the message says why)."""
    read_at = clock().replace(microsecond=0)
    day = read_at.date()
    if ships_on is None:  # the switch and its end date (config/site.toml, #207)
        from haven.config import load_site

        ships_on = load_site().reads_ships(day)
    brief = storage.read("briefs", day, data_dir)
    if brief is None:
        return Added(2, f"No brief for {day.isoformat()}: nothing to add ships to. Nothing written.")
    if brief.get("ships"):
        return Added(2, f"The brief for {day.isoformat()} already has ships. Nothing written.")
    if not ships_on:
        return Added(2, "The ships switch (config/site.toml) is off: no ship source contacted. Nothing written.")

    found = read(read_at)
    if found.snapshot is None:
        errors = "; ".join(f"{f['source']}: {f['error']}" for f in found.failures) or "no snapshot"
        return Added(1, f"Ship read failed ({errors}). Nothing written.")
    if not found.counts.get("messages"):
        return Added(1, "Ship read failed (aisstream.io sent no messages in the window). Nothing written.")
    from haven.config import load_places

    problems = check_snapshot(found.snapshot, {place.id for place in load_places()})
    if problems:
        return Added(1, f"The snapshot breaks the format ({problems[0]}). Nothing written.")

    snap = found.snapshot
    window = f"{_hhmm(snap['snapshot_start'])}–{_hhmm(snap['snapshot_end'])}"
    brief["ships"] = snap
    brief.setdefault("corrections", []).append({
        "at": clock().replace(microsecond=0).isoformat(),  # when the note is written, after the read
        "note": f"Ships added: the morning ship read from aisstream.io failed, so the ships were read again "
                f"by the day's last run, {window} Amsterdam time.",
    })
    _replace_brief(day, brief, data_dir)
    vessels = snap["vessels"]
    return Added(0, f"Ships added to the brief for {day.isoformat()}: {len(vessels)} kept, "
                    f"{sum(1 for v in vessels if v['place'])} matched to places, read {window}.")


def _replace_brief(day, brief: dict, data_dir: Path) -> None:
    """Overwrite the existing brief in the storage format (same checks, same bytes as a first write).
    storage.write refuses an existing file on purpose; this is the one change the retry may make."""
    storage._check("briefs", day, brief)
    content = storage._serialise("briefs", brief)
    target = storage.path("briefs", day, data_dir)
    spare = target.with_suffix(".json.tmp")
    spare.write_bytes(content)
    os.replace(spare, target)  # all or nothing: never a half-written brief
