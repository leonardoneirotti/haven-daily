"""The guard: first step of the daily job, decides whether this run builds (spec §5.1.1, issue #26).

GitHub cron runs in UTC only, often starts late and sometimes drops a run, so the daily workflow
has three scheduled triggers (04:45, 05:45, 06:45 UTC) and a manual one. This decides, for one
run:

1. **Every run, whatever started it** (#227, owner 13 Dec 2026): outside 06:00–12:00 in Amsterdam
   → stop. GitHub's scheduled runs fired 13–17 hours late on 10–13 Dec, and a late Morning check
   started a run that built the brief at night. Only a manual run with **force** ticked skips this
   rule (the owner's corrections by hand).
2. **Scheduled runs only:** before 06:30 in Amsterdam → stop (in winter the 04:45 UTC trigger is
   05:45 Amsterdam, too early).
3. **Every run, manual too:** `data/briefs/<today>.json` already exists → stop (the brief is the
   file that says "today is done", §5.13 point 7). Force doesn't skip this one.
4. Otherwise → build.

**Ships only** (#207, owner 3 Dec 2026): on the day's last scheduled trigger (06:45 UTC, 07:45 in
Amsterdam in winter), a brief that exists with `"ships": null` and a failure line from the ship step
(the morning read failed) gives `build` and `ships_only`, if the ships switch is on: the run reads
ships only and adds them to that brief (haven/ships_now.py). Any other run stops, as in rule 2.

"Today" is the Amsterdam date (`haven.clock`), so the summer/winter time change needs no code.
A stop is **not** an error: the run ends green, so GitHub sends no failure notification.

**The last trigger** (§5.6): the 06:45 UTC cron is the day's last scheduled run, so the runner
gets `--last-trigger` and publishes a reduced brief instead of failing if the AI is down. A manual
run counts as the last trigger only when the owner ticks the box when starting it.

`python -m haven.guard --event <schedule|workflow_dispatch> [--schedule CRON]
[--manual-last-trigger true|false] [--force true|false] [--data-dir DIR]` prints the decision and
writes `build`, `last_trigger`, `day` and `ships_only` to `$GITHUB_OUTPUT` for the next steps. Refused input (an unknown event
or cron) exits 1, so a typo in the workflow fails loudly instead of quietly skipping the reduced
brief.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import dataclass
from datetime import date, time
from pathlib import Path

from haven import clock, storage
from haven.ais import FAILURE_SOURCE as SHIPS_FAILURE_SOURCE

__all__ = ["EARLIEST", "LAST_TRIGGER_CRON", "SCHEDULE_CRONS", "WINDOW_END", "WINDOW_START", "Decision", "GuardError",
           "decide", "main"]

# The three scheduled triggers, in order; the workflow's cron lines must be exactly these (tested).
SCHEDULE_CRONS = ("45 4 * * *", "45 5 * * *", "45 6 * * *")
LAST_TRIGGER_CRON = SCHEDULE_CRONS[-1]
EARLIEST = time(6, 30)  # Amsterdam time; a scheduled run before it stops
# Amsterdam time; any run outside [WINDOW_START, WINDOW_END) stops, unless forced by hand (#227).
WINDOW_START = time(6, 0)
WINDOW_END = time(12, 0)

SCHEDULE = "schedule"
MANUAL = "workflow_dispatch"


class GuardError(ValueError):
    """The workflow gave the guard something it doesn't know (a changed cron, another event)."""


@dataclass(frozen=True)
class Decision:
    build: bool
    last_trigger: bool  # only meaningful when build is True
    day: date  # today in Amsterdam: the brief this run would write
    reason: str
    ships_only: bool = False  # add ships to today's existing brief, nothing else (#207)


def _ships_on(day) -> bool:
    """The ships switch and its end date (config/site.toml, #207): whether ships are read for `day`."""
    from haven.config import load_site

    return load_site().reads_ships(day)


def _ships_failed(brief: Path) -> bool:
    """Today's brief has no ships because the morning ship read failed (not: ships were never read)."""
    try:
        data = json.loads(brief.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    if not isinstance(data, dict) or "ships" not in data or data["ships"] is not None:
        return False
    failures = (data.get("build") or {}).get("failures") or []
    return any(isinstance(f, dict) and f.get("source") == SHIPS_FAILURE_SOURCE for f in failures)


def decide(event: str, *, schedule: str | None = None, manual_last_trigger: bool = False,
           force: bool = False, data_dir: Path = storage.DATA_DIR, utc_now: clock.Clock = clock.system_clock,
           ships_on: bool | None = None) -> Decision:
    """Whether this run builds today's brief, and whether it is the day's last trigger.
    `force`: the manual run's box that skips the 06:00–12:00 window (ignored on a scheduled run).
    `ships_on`: the ships switch for today (None: read from config/site.toml with its end date, only
    when it matters)."""
    if event == SCHEDULE:
        if schedule not in SCHEDULE_CRONS:
            raise GuardError(f"scheduled run with cron {schedule!r}, expected one of {', '.join(SCHEDULE_CRONS)} "
                             "(haven/guard.py and .github/workflows/daily.yml must list the same triggers)")
        last_trigger = schedule == LAST_TRIGGER_CRON
    elif event == MANUAL:
        last_trigger = bool(manual_last_trigger)
    else:
        raise GuardError(f"unknown event {event!r}: the daily job runs on {SCHEDULE} or {MANUAL} only")

    now = clock.now(utc_now)
    today = now.date()
    forced = event == MANUAL and bool(force)
    if event == SCHEDULE and now.time() < EARLIEST:
        return Decision(False, False, today,
                        f"it is {now:%H:%M} in Amsterdam, before {EARLIEST:%H:%M}: too early for a scheduled run")
    if not forced and not WINDOW_START <= now.time() < WINDOW_END:
        return Decision(False, False, today,
                        f"it is {now:%H:%M} in Amsterdam, outside {WINDOW_START:%H:%M}-{WINDOW_END:%H:%M}: "
                        "a brief is only built in the morning (a manual run can tick force)")
    brief = storage.path("briefs", today, data_dir)
    if brief.exists():
        if event == SCHEDULE and last_trigger and _ships_failed(brief) and (
                _ships_on(today) if ships_on is None else ships_on):
            return Decision(True, False, today, f"the brief for {today.isoformat()} is there but has no ships "
                                                "(the morning ship read failed): this run reads ships only",
                            ships_only=True)
        return Decision(False, False, today, f"the brief for {today.isoformat()} is already there")
    which = "the last trigger" if last_trigger else "not the last trigger"
    if forced:
        which += ", forced by hand"
    return Decision(True, last_trigger, today,
                    f"no brief for {today.isoformat()} yet, {now:%H:%M} in Amsterdam ({which})")


def _flag(text: str) -> bool:
    """A workflow input as text: 'true' (any case) is true, anything else (incl. empty) is false."""
    return text.strip().lower() == "true"


def main(argv=None, utc_now: clock.Clock = clock.system_clock) -> int:
    parser = argparse.ArgumentParser(prog="python -m haven.guard", description=__doc__.splitlines()[0])
    parser.add_argument("--event", required=True, help="github.event_name: schedule or workflow_dispatch")
    parser.add_argument("--schedule", default="", help="github.event.schedule: the cron of a scheduled run")
    parser.add_argument("--manual-last-trigger", default="false",
                        help="the manual run's tick box: 'true' = reduced brief if the AI is down")
    parser.add_argument("--force", default="false",
                        help="the manual run's tick box: 'true' = build outside 06:00-12:00 Amsterdam")
    parser.add_argument("--data-dir", type=Path, default=storage.DATA_DIR)
    args = parser.parse_args(argv)
    try:
        decision = decide(args.event, schedule=args.schedule or None,
                          manual_last_trigger=_flag(args.manual_last_trigger), force=_flag(args.force),
                          data_dir=args.data_dir, utc_now=utc_now)
    except GuardError as error:
        print(f"Guard: {error}", file=sys.stderr)
        return 1
    print(f"{'Build' if decision.build else 'Stop'}: {decision.reason}")
    outputs = os.environ.get("GITHUB_OUTPUT")
    if outputs:
        with open(outputs, "a", encoding="utf-8", newline="\n") as file:
            file.write(f"build={str(decision.build).lower()}\n")
            file.write(f"last_trigger={str(decision.last_trigger).lower()}\n")
            file.write(f"day={decision.day.isoformat()}\n")
            file.write(f"ships_only={str(decision.ships_only).lower()}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
