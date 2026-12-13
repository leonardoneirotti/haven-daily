"""aisstream.io: retries when the connection fails, and the retry run that fills in missing ships (#207).

aisstream.io shuts down on 31 Dec 2026, and on 1 and 3 Dec the morning connection failed before any
data arrived (a 503, then "The read operation timed out"). So, kept small:

1. `haven/ais.py` waits up to 60 s for the connection (was 30 s) and tries up to 3 times, pausing 30 s
   then 60 s, when the connection fails before any data. Still one successful connection per run.
2. The day's last trigger (06:45 UTC = 07:45 Amsterdam in winter): if today's brief exists with
   `"ships": null` and a ship failure line, the run reads ships only and adds them to that brief with
   one correction note. No AI, no second brief. A brief with ships: nothing, as before.

The aisstream connection here is fake (no network, no key, no paid API).
"""

import json
import shutil
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from haven import ais, guard, publish, ships_now, storage
from haven.clock import AMSTERDAM

import test_ais
import test_publish

ROOT = Path(__file__).resolve().parent.parent
UTC = timezone.utc
DAY = date(2026, 12, 1)  # a real brief whose morning ship read failed ("ships": null, a 503 failure line)
LAST = guard.LAST_TRIGGER_CRON
TIMED_OUT = "The read operation timed out"


# --- a fake aisstream connection ------------------------------------------------------------------------


class FakeStream(test_ais.FakeSocket):
    """An open aisstream WebSocket: the server's frames (the test messages, then a close)."""

    def __init__(self, messages=test_ais.MESSAGES):
        frames = b"".join(test_ais.server_frame(json.dumps(m).encode()) for m in messages)
        super().__init__(frames + test_ais.server_frame(b"", opcode=0x8))
        self.closed = False

    def settimeout(self, seconds):
        pass

    def close(self):
        self.closed = True


class FakeConnect:
    """`ais._connect`: fails `failures` times (as on 3 Dec), then opens a FakeStream; or always fails."""

    def __init__(self, failures=0, always_fail=False, error=None):
        self.failures, self.always_fail, self.calls, self.opened = failures, always_fail, 0, []
        self.error = error or TimeoutError(TIMED_OUT)

    def __call__(self):
        self.calls += 1
        if self.always_fail or self.calls <= self.failures:
            raise self.error
        stream = FakeStream()
        self.opened.append(stream)
        return stream


def fake_listen(connect, pauses):
    """`ais.listen` on the fake connection; the pauses are recorded, never slept."""
    return lambda key, seconds: ais.listen(key, seconds, connect=connect, sleep=pauses.append)


def read_with(connect, pauses):
    """What the retry run's read does, on the fake connection."""
    def read(read_at):
        return ais.read_ais("invented-key", read_at, listen=fake_listen(connect, pauses), seconds=600,
                            clock=lambda: read_at + timedelta(minutes=10))
    return read


# --- 1. the connection: 60 s, up to 3 tries --------------------------------------------------------------


def test_the_connection_waits_up_to_60_seconds(monkeypatch):
    seen = {}

    def create_connection(address, timeout=None):
        seen.update(address=address, timeout=timeout)
        raise ConnectionRefusedError("refused")

    monkeypatch.setattr(ais.socket, "create_connection", create_connection)
    with pytest.raises(ConnectionRefusedError):
        ais._connect()
    assert seen == {"address": (ais.HOST, 443), "timeout": 60.0}


def test_a_connection_that_fails_then_works_gives_the_ships_after_one_pause(capsys):
    connect, pauses = FakeConnect(failures=1), []
    found = ais.read_ais("invented-key", datetime(2026, 12, 4, 6, 50, tzinfo=AMSTERDAM),
                         listen=fake_listen(connect, pauses), places=test_ais.PLACES)

    assert found.failures == []
    assert [v["name"] for v in found.snapshot["vessels"]] == ["Invented Two", "Invented One", "Invented Three"] or \
        len(found.snapshot["vessels"]) == 3
    assert connect.calls == 2 and pauses == [30]
    assert len(connect.opened) == 1 and connect.opened[0].closed  # one successful connection, closed cleanly
    log = capsys.readouterr().err
    assert "attempt 1 of 3 failed" in log and TIMED_OUT in log and "next try in 30 s" in log
    assert "invented-key" not in log


def test_two_failures_pause_30_then_60_seconds_and_the_third_try_works():
    connect, pauses = FakeConnect(failures=2), []
    found = ais.read_ais("invented-key", datetime(2026, 12, 4, 6, 50, tzinfo=AMSTERDAM),
                         listen=fake_listen(connect, pauses), places=test_ais.PLACES)
    assert found.snapshot is not None and connect.calls == 3 and pauses == [30, 60]


def test_a_connection_that_always_fails_stops_after_3_tries_with_one_failure_line(capsys):
    connect, pauses = FakeConnect(always_fail=True), []
    found = ais.read_ais("invented-key", datetime(2026, 12, 4, 6, 50, tzinfo=AMSTERDAM),
                         listen=fake_listen(connect, pauses), places=test_ais.PLACES)

    assert found.snapshot is None
    assert connect.calls == 3 and pauses == [30, 60]
    assert found.failures == [{"source": ais.FAILURE_SOURCE, "error": f"3 connection attempts failed; the last: {TIMED_OUT}"}]
    assert "invented-key" not in capsys.readouterr().err


def test_a_failure_after_data_arrived_is_not_retried():
    """Only a connection that fails before any data is tried again: one connection that worked is the day's."""
    class Broken(FakeStream):
        def __init__(self):
            super().__init__()
            self.data = self.data[:40]  # the stream breaks in the middle of the first message

    calls, pauses = [], []

    def connect():
        calls.append(1)
        return Broken()

    found = ais.read_ais("invented-key", datetime(2026, 12, 4, 6, 50, tzinfo=AMSTERDAM),
                         listen=fake_listen(connect, pauses), places=test_ais.PLACES)
    assert found.snapshot is None and len(calls) == 1 and pauses == []


# --- 2. the retry run: the guard ---------------------------------------------------------------------------


def copy_brief(data_dir, day=DAY):
    """The real 1 Dec brief: "ships": null, and the ship step's failure line (a 503)."""
    target = storage.path("briefs", day, data_dir)
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(storage.path("briefs", day, ROOT / "data"), target)
    return target


def at(*args):
    instant = datetime(*args, tzinfo=UTC)
    return lambda: instant


def test_the_last_trigger_reads_ships_only_when_the_brief_has_none_after_a_failed_read(tmp_path):
    copy_brief(tmp_path)
    decision = guard.decide("schedule", schedule=LAST, data_dir=tmp_path, utc_now=at(2026, 12, 1, 6, 50),
                            ships_on=True)
    assert decision.build is True and decision.ships_only is True and decision.last_trigger is False
    assert "ships only" in decision.reason


@pytest.mark.parametrize("why", ["not the last trigger", "manual run", "ships switch off", "ships already there",
                                 "no ship read tried"])
def test_otherwise_a_brief_that_exists_still_stops_the_run(tmp_path, why):
    path = copy_brief(tmp_path)
    event, cron, ships_on = "schedule", LAST, True
    if why == "not the last trigger":
        cron = guard.SCHEDULE_CRONS[1]
    elif why == "manual run":
        event, cron = "workflow_dispatch", None
    elif why == "ships switch off":
        ships_on = False
    else:
        brief = json.loads(path.read_text(encoding="utf-8"))
        if why == "ships already there":
            brief["ships"] = {"vessels": []}
        else:
            brief["build"]["failures"] = [f for f in brief["build"]["failures"] if f["source"] != ais.FAILURE_SOURCE]
        path.write_text(json.dumps(brief), encoding="utf-8")
    decision = guard.decide(event, schedule=cron, data_dir=tmp_path, utc_now=at(2026, 12, 1, 6, 50), ships_on=ships_on)
    assert decision.build is False and decision.ships_only is False


def test_the_guard_writes_ships_only_for_the_workflow(tmp_path, monkeypatch):
    copy_brief(tmp_path)
    outputs = tmp_path / "github_output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(outputs))
    monkeypatch.setattr(guard, "_ships_on", lambda day: True)  # the switch for that day (#207: with its end date)
    assert guard.main(["--event", "schedule", "--schedule", LAST, "--data-dir", str(tmp_path)],
                      utc_now=at(2026, 12, 1, 6, 50)) == 0
    assert outputs.read_text(encoding="utf-8").splitlines() == [
        "build=true", "last_trigger=false", "day=2026-12-01", "ships_only=true"]


# --- 2. the retry run: adding the ships --------------------------------------------------------------------


def amsterdam(hour, minute):
    moment = datetime(2026, 12, 1, hour, minute, tzinfo=AMSTERDAM)
    return lambda: moment


def test_the_retry_fills_in_null_ships_exactly_once(tmp_path):
    path = copy_brief(tmp_path)
    before = json.loads(path.read_text(encoding="utf-8"))
    connect, pauses = FakeConnect(failures=1), []

    added = ships_now.add_ships(data_dir=tmp_path, read=read_with(connect, pauses), clock=amsterdam(7, 52),
                                ships_on=True)

    assert added.exit_code == 0
    after = json.loads(path.read_text(encoding="utf-8"))
    assert after["ships"]["snapshot_start"] == "2026-12-01T07:52:00+01:00"
    assert after["ships"]["snapshot_end"] == "2026-12-01T08:02:00+01:00"
    assert len(after["ships"]["vessels"]) == 3
    assert after["corrections"][:-1] == before["corrections"]
    note = after["corrections"][-1]
    assert note["at"] == "2026-12-01T07:52:00+01:00"
    assert "07:52–08:02" in note["note"] and "aisstream.io" in note["note"]
    assert {k: v for k, v in after.items() if k not in ("ships", "corrections")} == \
        {k: v for k, v in before.items() if k not in ("ships", "corrections")}  # nothing else changed
    assert sorted(p.name for p in tmp_path.rglob("*") if p.is_file()) == ["2026-12-01.json"]  # no second brief

    # The guard now stops (ships are there), and a second call writes nothing: exactly once.
    decision = guard.decide("schedule", schedule=LAST, data_dir=tmp_path, utc_now=at(2026, 12, 1, 6, 55), ships_on=True)
    assert decision.build is False
    again = ships_now.add_ships(data_dir=tmp_path, read=read_with(FakeConnect(), []), clock=amsterdam(8, 30),
                                ships_on=True)
    assert again.exit_code == 2
    assert json.loads(path.read_text(encoding="utf-8")) == after


def test_a_retry_that_always_fails_writes_nothing_and_the_brief_stays_as_it_was(tmp_path):
    path = copy_brief(tmp_path)
    before = path.read_bytes()
    connect, pauses = FakeConnect(always_fail=True), []

    added = ships_now.add_ships(data_dir=tmp_path, read=read_with(connect, pauses), clock=amsterdam(7, 52),
                                ships_on=True)

    assert added.exit_code == 1 and TIMED_OUT in added.message
    assert path.read_bytes() == before  # still "ships": null, the morning failure line, no correction
    assert sorted(p.name for p in tmp_path.rglob("*") if p.is_file()) == ["2026-12-01.json"]
    assert connect.calls == 3


def test_a_window_with_no_messages_is_not_written_as_zero_ships(tmp_path):
    path = copy_brief(tmp_path)
    before = path.read_bytes()

    def silent():
        return FakeStream(messages=[])

    added = ships_now.add_ships(data_dir=tmp_path, read=read_with(silent, []), clock=amsterdam(7, 52), ships_on=True)
    assert added.exit_code == 1 and "no messages" in added.message
    assert path.read_bytes() == before


def test_the_retry_never_calls_the_ai(tmp_path, monkeypatch):
    from haven import run as runner

    copy_brief(tmp_path)
    monkeypatch.setattr(runner, "run", lambda **kw: pytest.fail("the AI pipeline ran"))
    monkeypatch.setattr(runner.ships_now, "add_ships",
                        lambda data_dir: ships_now.Added(0, f"added to {Path(data_dir).name}"))
    assert runner.main(["--ships-only", "--data-dir", str(tmp_path)]) == 0


# --- 2. the retry run: publishing the changed brief ------------------------------------------------------


@pytest.fixture
def repo_with_brief(tmp_path, monkeypatch):
    """Like test_publish's checkout, with the 1 Dec brief already on main, as on the morning of the retry."""
    for name, value in (("GIT_CONFIG_GLOBAL", str(tmp_path / "empty-gitconfig")), ("GIT_CONFIG_NOSYSTEM", "1")):
        monkeypatch.setenv(name, value)
    (tmp_path / "empty-gitconfig").write_text("", encoding="utf-8")
    origin, work = tmp_path / "origin.git", tmp_path / "work"
    test_publish.git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    test_publish.git(tmp_path, "clone", "-q", str(origin), str(work))
    test_publish.git(work, "switch", "-q", "-c", "main")
    copy_brief(work / "data")
    test_publish.git(work, "add", "data")
    test_publish.owner_commit(work, "Brief 2026-12-01 (automatic)")
    test_publish.git(work, "push", "-q", "origin", "main")
    monkeypatch.setattr(publish, "_today", lambda: DAY)
    return work


def add_ships_to(work):
    return ships_now.add_ships(data_dir=work / "data", read=read_with(FakeConnect(), []), clock=amsterdam(7, 52),
                               ships_on=True)


def brief_path(work):
    return storage.path("briefs", DAY, work / "data")


def edit_brief(work, change):
    path = brief_path(work)
    brief = json.loads(path.read_text(encoding="utf-8"))
    change(brief)
    path.write_text(json.dumps(brief), encoding="utf-8")


def test_publish_commits_the_ships_added_to_todays_brief(repo_with_brief):
    assert add_ships_to(repo_with_brief).exit_code == 0
    result = publish.publish(repo_with_brief)
    assert result.day == "2026-12-01" and result.files == ("data/briefs/2026-12-01.json",)
    test_publish.git(repo_with_brief, "fetch", "-q", "origin")
    assert test_publish.git(repo_with_brief, "log", "-1", "--format=%an|%s", "origin/main") ==         "github-actions[bot]|Brief 2026-12-01: ships added (automatic)"


REFUSED = {
    "an item edited too": lambda b: b["items"][0].update(headline_en="Something else"),
    "two corrections": lambda b: b["corrections"].append({"at": "2026-12-01T07:53:00+01:00", "note": "another"}),
    "no correction": lambda b: b["corrections"].pop(),
    "no ships after all": lambda b: b.update(ships=None),
}


@pytest.mark.parametrize("change", sorted(REFUSED))
def test_publish_refuses_any_other_change_to_a_published_brief(repo_with_brief, change):
    add_ships_to(repo_with_brief)
    edit_brief(repo_with_brief, REFUSED[change])
    before = test_publish.git(repo_with_brief, "rev-parse", "HEAD")
    with pytest.raises(publish.PublishError, match="2026-12-01"):
        publish.publish(repo_with_brief)
    assert test_publish.git(repo_with_brief, "rev-parse", "HEAD") == before
    assert test_publish.git(repo_with_brief, "diff", "--cached", "--name-only") == ""  # unstaged again


def test_publish_refuses_ships_added_to_another_days_brief(repo_with_brief, monkeypatch):
    add_ships_to(repo_with_brief)
    monkeypatch.setattr(publish, "_today", lambda: date(2026, 12, 2))
    with pytest.raises(publish.PublishError, match="2026-12-01"):
        publish.publish(repo_with_brief)


def test_publish_refuses_to_replace_ships_that_were_already_published(repo_with_brief):
    edit_brief(repo_with_brief, lambda b: b.update(ships={"vessels": []}))
    test_publish.git(repo_with_brief, "add", "data")
    test_publish.owner_commit(repo_with_brief, "ships by hand")
    edit_brief(repo_with_brief, lambda b: (b.update(ships={"vessels": [{"name": "Invented"}]}),
                                           b["corrections"].append({"at": "2026-12-01T07:53:00+01:00", "note": "x"})))
    with pytest.raises(publish.PublishError, match="2026-12-01"):
        publish.publish(repo_with_brief)


def test_the_daily_job_passes_the_guards_ships_only_to_the_build_step():
    daily = (ROOT / ".github" / "workflows" / "daily.yml").read_text(encoding="utf-8")
    assert "SHIPS_ONLY: ${{ steps.guard.outputs.ships_only }}" in daily
    assert 'if [ "$SHIPS_ONLY" = "true" ]; then ARGS="--ships-only"; fi' in daily
