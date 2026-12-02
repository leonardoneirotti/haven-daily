"""Scheduled runs (#197, owner 2 Dec 2026).

On 2 Dec no scheduled "Daily brief" run started, and no workflow here had ever been started by a
schedule. So:
1. the schedule is re-registered with a real change to daily.yml on main;
2. a temporary workflow proves that schedules fire here: every 15 minutes it prints the time, nothing
   else (no keys, no checkout); it is removed once the result is known;
3. a safety net at 07:30 UTC: if main has no brief for today (Amsterdam date) and no "Daily brief" run is
   queued or running, it starts "Daily brief" (last_trigger: a reduced brief if the AI is down) and ends
   red, so GitHub emails the owner.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORKFLOWS = ROOT / ".github" / "workflows"
DAILY = (WORKFLOWS / "daily.yml").read_text(encoding="utf-8")
CHECK = WORKFLOWS / "schedule-check.yml"
WATCH = (WORKFLOWS / "morning-check.yml").read_text(encoding="utf-8")
SPEC = (ROOT / "docs" / "SPEC.md").read_text(encoding="utf-8")


def test_daily_yml_says_why_its_schedule_was_re_registered():
    assert "#197" in DAILY and "re-registered" in DAILY
    assert re.findall(r'cron:\s*"([^"]+)"', DAILY) == ["45 4 * * *", "45 5 * * *", "45 6 * * *"]   # unchanged


def test_the_temporary_check_only_prints_the_time_every_15_minutes():
    text = CHECK.read_text(encoding="utf-8")
    assert re.search(r'cron:\s*"\*/15 \* \* \* \*"', text)
    assert "permissions: {}" in text
    assert "secrets." not in text and "uses:" not in text and "github.token" not in text
    runs = re.findall(r"run: (.+)", text)
    assert runs == ['date -u +"%Y-%m-%d %H:%M:%S UTC"']


def test_the_morning_check_runs_at_07_30_utc_and_by_hand():
    assert re.search(r'cron:\s*"30 7 \* \* \*"', WATCH)
    assert "workflow_dispatch:" in WATCH


def test_the_morning_check_can_only_read_the_code_and_start_a_workflow():
    assert re.search(r"permissions:\s*\n\s*actions: write\s*\n\s*contents: read", WATCH)
    assert "secrets." not in WATCH and "uses:" not in WATCH                   # no checkout, no other action
    assert "GH_TOKEN: ${{ github.token }}" in WATCH


def test_the_morning_check_looks_for_todays_brief_by_its_amsterdam_date():
    assert 'TZ=Europe/Amsterdam date +%F' in WATCH
    assert 'contents/data/briefs/$DAY.json?ref=main' in WATCH


def test_the_morning_check_leaves_a_running_daily_brief_alone():
    assert re.search(r"gh run list --workflow daily\.yml --status (queued|in_progress)", WATCH)
    assert WATCH.count("gh run list --workflow daily.yml") == 2               # queued and in progress


def test_without_a_brief_it_starts_daily_brief_and_ends_red():
    assert "gh workflow run daily.yml --ref main -f last_trigger=true" in WATCH
    start = WATCH.index("gh workflow run daily.yml")
    assert "exit 1" in WATCH[start:]


def test_the_spec_records_it():
    assert "**Scheduled runs and the morning check** *(#197" in SPEC
