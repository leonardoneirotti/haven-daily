"""The morning check (#197, #227): the safety net for a day with no brief.

10-13 Dec 2026: GitHub's scheduled Morning check fired 13-17 hours late (00:20-01:45 Amsterdam),
found no brief for the new day and started a Daily brief, which built it at night. Now the check
first reads the real Amsterdam time: outside 07:00-11:00 it ends green and asks GitHub nothing.
Inside, as before: a brief on main or a Daily brief run under way is green; otherwise it starts one
and ends red, with the real run time in the message. Winter = UTC+1, summer = UTC+2.
"""

from datetime import date, datetime, timezone

import pytest

from haven import morning_check

UTC = timezone.utc


def at(*args):
    instant = datetime(*args, tzinfo=UTC)
    return lambda: instant


class FakeGitHub:
    """Records every question; answers as told."""

    def __init__(self, brief=False, under_way=0):
        self.brief, self.under_way = brief, under_way
        self.calls = []

    def brief_on_main(self, day):
        self.calls.append(("brief_on_main", day))
        return self.brief

    def runs_under_way(self):
        self.calls.append(("runs_under_way",))
        return self.under_way

    def start_daily_brief(self):
        self.calls.append(("start_daily_brief",))


def check(utc, **answers):
    github = FakeGitHub(**answers)
    result = morning_check.check(github, utc_now=at(*utc))
    return result, github


# --- outside 07:00-11:00 Amsterdam: green, nothing asked, nothing started ----------


@pytest.mark.parametrize("utc, shown", [
    ((2026, 12, 13, 23, 20), "00:20"),  # the late scheduled runs of 10-13 Dec
    ((2026, 12, 14, 0, 45), "01:45"),
    ((2026, 12, 7, 20, 57), "21:57"),  # 7 Dec (#227)
    ((2026, 12, 6, 16, 31), "17:31"),
    ((2026, 12, 13, 5, 59, 59), "06:59"),
    ((2026, 12, 13, 10, 0), "11:00"),
])
def test_outside_the_window_it_ends_green_and_never_starts_a_brief(utc, shown):
    (code, message), github = check(utc)
    assert code == 0
    assert github.calls == []
    assert shown in message and "07:00" in message and "11:00" in message


def test_the_window_is_amsterdam_time_in_summer_too():
    assert check((2026, 7, 1, 4, 59))[1].calls == []  # 06:59 CEST
    assert check((2026, 7, 1, 5, 0))[1].calls != []  # 07:00 CEST
    assert check((2026, 7, 1, 9, 0))[1].calls == []  # 11:00 CEST


# --- inside the window ------------------------------------------------------------


@pytest.mark.parametrize("utc", [(2026, 12, 13, 6, 0), (2026, 12, 13, 7, 35), (2026, 12, 13, 9, 59, 59)])
def test_inside_the_window_a_brief_on_main_is_green(utc):
    (code, message), github = check(utc, brief=True)
    assert code == 0
    assert github.calls == [("brief_on_main", date(2026, 12, 13))]
    assert "2026-12-13" in message


def test_inside_the_window_a_run_under_way_is_left_alone():
    (code, message), github = check((2026, 12, 13, 7, 35), under_way=1)
    assert code == 0
    assert ("start_daily_brief",) not in github.calls
    assert "under way" in message


def test_no_brief_and_no_run_starts_one_and_ends_red_with_the_real_run_time():
    # cron-job.org's 08:35 Amsterdam = 07:35 UTC in winter.
    (code, message), github = check((2026, 12, 13, 7, 35))
    assert code == 1
    assert github.calls[-1] == ("start_daily_brief",)
    assert github.calls.count(("start_daily_brief",)) == 1
    assert "08:35" in message and "Amsterdam" in message
    assert "07:30 UTC" not in message


def test_the_message_states_summer_time_too():
    (code, message), _ = check((2026, 7, 1, 7, 30))  # 09:30 CEST
    assert code == 1
    assert "09:30" in message


def test_the_day_asked_about_is_the_amsterdam_date():
    # 06:00 UTC on 1 Jan 2027 = 07:00 Amsterdam: the brief asked for is 1 Jan's.
    _, github = check((2027, 1, 1, 6, 0), brief=True)
    assert github.calls == [("brief_on_main", date(2027, 1, 1))]


# --- command line -----------------------------------------------------------------


def test_main_outside_the_window_exits_0_without_an_error_line(capsys):
    code = morning_check.main(github=FakeGitHub(), utc_now=at(2026, 12, 13, 23, 20))
    assert code == 0
    assert "::error::" not in capsys.readouterr().out


def test_main_red_prints_one_github_error_line(capsys):
    github = FakeGitHub()
    code = morning_check.main(github=github, utc_now=at(2026, 12, 13, 7, 35))
    assert code == 1
    out = capsys.readouterr().out
    assert out.startswith("::error::") and "08:35" in out


def test_the_real_github_asks_gh_for_the_brief_on_main_and_starts_daily_yml_with_last_trigger(monkeypatch):
    commands = []

    def run(args, **kwargs):
        commands.append(args)

        class Done:
            returncode = 1  # the brief is not there
            stdout = "0\n"
        return Done()

    monkeypatch.setenv("GH_REPO", "owner/repo")
    github = morning_check.GhCli(run=run)
    assert github.brief_on_main(date(2026, 12, 14)) is False
    assert github.runs_under_way() == 0
    github.start_daily_brief()
    assert commands[0][:3] == ["gh", "api", "repos/owner/repo/contents/data/briefs/2026-12-14.json?ref=main"]
    assert [c for c in commands if "list" in c] and all("daily.yml" in c for c in commands[1:])
    assert commands[-1] == ["gh", "workflow", "run", "daily.yml", "--ref", "main", "-f", "last_trigger=true"]
