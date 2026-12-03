"""Add ships to today's published brief when the morning ship read failed (3 Dec 2026 hotfix).

`python -m haven.ships_now` reads one ship snapshot from aisstream.io now (the same read as the
morning job, haven/ais.py) and puts it into today's existing brief in data/briefs/, with one
correction note (hard rule 11). Nothing else in the brief changes; the morning failure line stays,
because it is still true. It never creates a brief and never calls the AI.

It writes nothing, and says why, when: there is no brief for today, the brief already has ships,
the ships switch (config/site.toml) is off, or the read fails or breaks the snapshot format.
Exit 0 = ships added, 1 = the read failed or was refused, 2 = nothing to do.

The file goes to main only through the owner's pull request (the ships-now workflow uploads it, it
never pushes), so the owner sees the change and the note before it is published.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable

from haven import ais, storage
from haven.clock import AMSTERDAM, now as amsterdam_now
from haven.ships import check_snapshot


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
    if ships_on is None:
        from haven.config import load_site

        ships_on = load_site().ships
    read_at = clock()
    day = read_at.date()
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
    from haven.config import load_places

    problems = check_snapshot(found.snapshot, {place.id for place in load_places()})
    if problems:
        return Added(1, f"The snapshot breaks the format ({problems[0]}). Nothing written.")

    snap = found.snapshot
    window = f"{_hhmm(snap['snapshot_start'])}–{_hhmm(snap['snapshot_end'])}"
    brief["ships"] = snap
    brief.setdefault("corrections", []).append({
        "at": clock().replace(microsecond=0).isoformat(),
        "note": f"Ships added: the morning ship read from aisstream.io failed, so the ships were read later, "
                f"{window} Amsterdam time.",
    })
    _replace_brief(day, brief, data_dir)
    vessels = snap["vessels"]
    return Added(0, f"Ships added to the brief for {day.isoformat()}: {len(vessels)} kept, "
                    f"{sum(1 for v in vessels if v['place'])} matched to places, read {window}.")


def _replace_brief(day, brief: dict, data_dir: Path) -> None:
    """Overwrite the existing brief in the storage format (same checks, same bytes as a first write).
    storage.write refuses an existing file on purpose; this is the owner's correction, made by hand."""
    storage._check("briefs", day, brief)
    content = storage._serialise("briefs", brief)
    target = storage.path("briefs", day, data_dir)
    spare = target.with_suffix(".json.tmp")
    spare.write_bytes(content)
    os.replace(spare, target)  # all or nothing: never a half-written brief


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    from haven.env import load_env

    load_env()
    added = add_ships()
    print(added.message)  # counts only: names and positions stay in the brief (#156)
    return added.exit_code


if __name__ == "__main__":
    sys.exit(main())
