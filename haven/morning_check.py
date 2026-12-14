"""The morning check: the safety net for a day with no brief (spec §5.1.1; #197, #227).

`.github/workflows/morning-check.yml` runs `python -m haven.morning_check`, started by cron-job.org
(08:35 Amsterdam) and by GitHub's own schedule (07:30 UTC), which is kept as a backup.

1. **The real time first** (#227, owner 13 Dec 2026): outside 07:00–11:00 in Amsterdam → end green
   and ask GitHub nothing. On 10–13 Dec GitHub's scheduled check fired 13–17 hours late
   (00:20–01:45 Amsterdam), found no brief for the new day and started a Daily brief, which built
   it at night. A late run now does nothing; an on-time one still helps.
2. Today's brief (Amsterdam date) on `main` → green.
3. A "Daily brief" run queued or running → green, left alone.
4. Otherwise start one (`last_trigger`: a reduced brief if the AI is down) and end red, so GitHub
   emails the owner. The message gives the real run time.

Standard library only (plus the `gh` command on the runner), so nothing needs installing. The
GitHub calls sit behind a small object so tests can answer them.
"""

from __future__ import annotations

import os
import subprocess
import sys
from datetime import date, time
from typing import Protocol

from haven import clock

__all__ = ["WINDOW_END", "WINDOW_START", "GhCli", "GitHub", "check", "main"]

# Amsterdam time; the check only acts in [WINDOW_START, WINDOW_END).
WINDOW_START = time(7, 0)
WINDOW_END = time(11, 0)

DAILY_WORKFLOW = "daily.yml"


class GitHub(Protocol):
    def brief_on_main(self, day: date) -> bool: ...
    def runs_under_way(self) -> int: ...
    def start_daily_brief(self) -> None: ...


class GhCli:
    """The real GitHub, through the `gh` command (GH_TOKEN and GH_REPO come from the workflow)."""

    def __init__(self, run=subprocess.run):
        self._run = run

    def brief_on_main(self, day: date) -> bool:
        repo = os.environ["GH_REPO"]
        done = self._run(["gh", "api", f"repos/{repo}/contents/data/briefs/{day.isoformat()}.json?ref=main",
                          "--silent"], capture_output=True, text=True)
        return done.returncode == 0

    def runs_under_way(self) -> int:
        total = 0
        for status in ("queued", "in_progress"):
            done = self._run(["gh", "run", "list", "--workflow", DAILY_WORKFLOW, "--status", status,
                              "--json", "databaseId", "-q", "length"], capture_output=True, text=True, check=True)
            total += int(done.stdout.strip() or 0)
        return total

    def start_daily_brief(self) -> None:
        self._run(["gh", "workflow", "run", DAILY_WORKFLOW, "--ref", "main", "-f", "last_trigger=true"], check=True)


def check(github: GitHub, utc_now: clock.Clock = clock.system_clock) -> tuple[int, str]:
    """(exit code, message): 0 = green, 1 = red (a Daily brief was started because none was there)."""
    now = clock.now(utc_now)
    if not WINDOW_START <= now.time() < WINDOW_END:
        return 0, (f"It is {now:%H:%M} in Amsterdam, outside {WINDOW_START:%H:%M}-{WINDOW_END:%H:%M}: "
                   "a late or early run, so nothing to check and no brief started.")
    day = now.date()
    if github.brief_on_main(day):
        return 0, f"The brief for {day.isoformat()} is on main ({now:%H:%M} Amsterdam time)."
    if github.runs_under_way() > 0:
        return 0, (f"No brief for {day.isoformat()} yet at {now:%H:%M} Amsterdam time, but a Daily brief run "
                   "is under way: leaving it alone.")
    github.start_daily_brief()
    return 1, (f"No brief for {day.isoformat()} on main at {now:%H:%M} Amsterdam time and no Daily brief run "
               "under way: started one. Check the live site.")


def main(github: GitHub | None = None, utc_now: clock.Clock = clock.system_clock) -> int:
    code, message = check(github or GhCli(), utc_now=utc_now)
    # A red result as a GitHub error line, so it shows on the run's summary page.
    print(f"::error::{message}" if code else message)
    return code


if __name__ == "__main__":
    sys.exit(main())
