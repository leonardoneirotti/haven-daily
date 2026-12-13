"""The workflow files and the ruleset stay in step with the code (issue #26).

Plain-text checks (no YAML library needed): the logic itself lives in tested
Python (`haven.guard`, `haven.publish`); these checks make sure the workflows
call it and don't grow their own copy of it.
"""

import json
import re
from pathlib import Path

from haven import guard

ROOT = Path(__file__).resolve().parent.parent
WORKFLOWS = ROOT / ".github" / "workflows"
DAILY = (WORKFLOWS / "daily.yml").read_text(encoding="utf-8")
PAGES = (WORKFLOWS / "pages.yml").read_text(encoding="utf-8")
TESTS = (WORKFLOWS / "tests.yml").read_text(encoding="utf-8")


def code_lines(text):
    """The file without its comment lines, so explanations can mention commands freely."""
    return "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))


def test_daily_crons_are_the_guards_three_triggers_in_order():
    assert tuple(re.findall(r'cron:\s*"([^"]+)"', DAILY)) == guard.SCHEDULE_CRONS


def test_daily_can_be_started_by_hand():
    assert "workflow_dispatch:" in DAILY


def test_daily_publishes_only_through_haven_publish():
    code = code_lines(DAILY)
    assert "python -m haven.publish" in code
    assert not re.search(r"\bgit\s+(add|commit|push)\b", code)


def test_daily_guards_first_and_passes_the_last_trigger_to_the_runner():
    code = code_lines(DAILY)
    assert code.index("python -m haven.guard") < code.index("python -m haven.run")
    assert "--last-trigger" in code


def test_daily_runs_only_on_main_and_checks_out_main():
    code = code_lines(DAILY)
    assert "github.ref == 'refs/heads/main'" in code
    # A real run checks out main; only a dry run checks out the commit it was started from.
    assert "ref: main" in code_lines(PAGES)
    assert "ref: ${{ inputs.dry_run && github.sha || 'main' }}" in code


def test_the_only_secrets_are_the_claude_and_aisstream_keys_in_the_daily_runner_step():
    # The aisstream key since #156 (owner, 29 Nov 2026): read only when ships are on.
    for text in (PAGES, TESTS):
        assert "secrets." not in code_lines(text)
    assert re.findall(r"secrets\.\w+", code_lines(DAILY)) == ["secrets.ANTHROPIC_API_KEY", "secrets.AISSTREAM_API_KEY"]
    assert not re.search(r"echo[^\n]*secrets", DAILY)


def test_pages_renders_real_briefs_or_samples_never_samples_by_name():
    # The renderer picks the briefs (real once there is one, else the samples); the workflow never
    # names a briefs folder. --with-sample adds the sample site at sample/ (owner, 25 Nov 2026).
    code = code_lines(PAGES)
    assert "python -m haven.render --out site --with-sample" in code
    assert "--briefs" not in code and "data/sample" not in code


def test_pages_is_reused_by_the_daily_job_and_deploys_from_the_latest_main():
    assert "workflow_call:" in PAGES
    assert "uses: ./.github/workflows/pages.yml" in DAILY
    assert "ref: main" in code_lines(PAGES)


def test_one_pages_deployment_at_a_time_never_cancelled():
    code = code_lines(PAGES)
    assert re.search(r"concurrency:\s*\n\s*group: pages\s*\n\s*cancel-in-progress: false", code)


def test_the_daily_job_never_cancels_a_running_daily_job():
    assert re.search(r"concurrency:\s*\n\s*group: daily\s*\n\s*cancel-in-progress: false", code_lines(DAILY))


def test_the_ruleset_only_blocks_force_pushes_and_deletion_of_the_default_branch():
    ruleset = json.loads((ROOT / ".github" / "rulesets" / "main.json").read_text(encoding="utf-8"))
    assert ruleset["target"] == "branch"
    assert ruleset["enforcement"] == "active"
    assert ruleset["conditions"]["ref_name"]["include"] == ["~DEFAULT_BRANCH"]
    assert sorted(rule["type"] for rule in ruleset["rules"]) == ["deletion", "non_fast_forward"]
    assert ruleset.get("bypass_actors", []) == []


# --- #227: the time windows, and the schedules kept as a backup ----------------------

MORNING_CHECK = (WORKFLOWS / "morning-check.yml").read_text(encoding="utf-8")


def test_daily_has_a_force_box_off_by_default_and_passes_it_to_the_guard():
    assert re.search(r"force:\s*\n\s*description: [^\n]+\n\s*type: boolean\s*\n\s*default: false", DAILY)
    code = code_lines(DAILY)
    assert "FORCE: ${{ inputs.force }}" in code
    assert '--force "$FORCE"' in code


def test_the_morning_check_runs_the_tested_python_and_has_no_logic_of_its_own():
    code = code_lines(MORNING_CHECK)
    assert "python -m haven.morning_check" in code
    assert "gh workflow run" not in code and "gh api" not in code
    assert "07:30 UTC" not in code


def test_the_github_schedules_stay_as_a_backup():
    assert re.findall(r'cron:\s*"([^"]+)"', MORNING_CHECK) == ["30 7 * * *"]
    assert "workflow_dispatch:" in MORNING_CHECK


def test_the_morning_check_keeps_only_the_permissions_it_needs_and_no_secrets():
    code = code_lines(MORNING_CHECK)
    assert "secrets." not in code
    assert re.search(r"permissions:\s*\n\s*actions: write\s*\n\s*contents: read", code)
    assert "persist-credentials: false" in code
