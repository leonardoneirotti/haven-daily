"""Port calls from IMF PortWatch take the Ships slots when aisstream.io shuts down (#207, owner 11 Dec 2026).

- **Date switch** (`config/site.toml`, `ships_ended = 2026-12-31`): briefs up to and including 30 Dec read
  ships as before; from the 31 Dec brief on, no aisstream.io connection (and no ships retry), and the run
  reads PortWatch instead. The ships switch stops new ship reads only: past briefs keep their ships.
- **One PortWatch request per run** (`Daily_Ports_Data`, port1114), the latest 7 days in the data with
  the 7 before for the change. The brief stores the 7 daily rows, so each archive page keeps its own week.
- **The page**: the panel row, the chip and the dial show the week ("Port calls, 28 Nov–4 Dec", 570,
  "cargo 272 · tankers 298 (−3% vs prior week)"), the dial the note that ship positions ended, the
  credit PortWatch asks for, and a closed "Details" toggle with one row per day, newest first.
- **Failure** (hard rule 9): no answer, or one that can't be used, is No data and a failure line; the
  brief is published anyway.

The recorded answer (tests/recorded/portwatch_port1114_2026-12-11.json) is PortWatch's real answer to
the query this code sends, read on 11 Dec 2026: 29 days, 6 Nov to 4 Dec. No network in tests.
"""

import copy
import json
import re
from dataclasses import replace
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from haven import portwatch, render
from haven.clock import AMSTERDAM
from haven.config import ConfigError, load_site
from haven.fetch import FetchError, Response
from tests.test_render_real import make_brief, render_days, text_of

ROOT = Path(__file__).resolve().parent.parent
RECORDED = json.loads((ROOT / "tests" / "recorded" / "portwatch_port1114_2026-12-11.json").read_text(encoding="utf-8"))
READ_AT = datetime(2026, 12, 11, 6, 40, tzinfo=AMSTERDAM)
CREDIT = "Sources: Kpler; UN Global Platform; IMF PortWatch (portwatch.imf.org)."
NOTE = "Ship positions on the chart ended on 31 Dec 2026, when the free source (aisstream.io) shut down."


class OneAnswer:
    """A fetcher that answers every request with the same body, and counts the requests."""

    def __init__(self, body=None, error=None):
        self.body, self.error, self.urls = body, error, []

    def fetch(self, url):
        self.urls.append(url)
        if self.error:
            raise self.error
        raw = self.body if isinstance(self.body, bytes) else json.dumps(self.body).encode("utf-8")
        return Response(url=url, status=200, headers={"content-type": "application/json"}, body=raw)


def plain(html):
    """The text as a reader sees it: tags removed without adding spaces, so a link inside a sentence
    ("(<a>portwatch.imf.org</a>)") reads as written."""
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", html))


def read(body=RECORDED, error=None):
    fetcher = OneAnswer(body, error)
    return portwatch.read_port_calls(fetcher, READ_AT), fetcher


def snapshot():
    result, _ = read()
    return result.snapshot


# --- the request ------------------------------------------------------------------------------------


def test_one_request_to_daily_ports_data_for_rotterdam():
    result, fetcher = read()
    assert len(fetcher.urls) == 1 and result.failures == []
    parts = urlsplit(fetcher.urls[0])
    assert parts.netloc == "services9.arcgis.com"
    assert parts.path.endswith("/Daily_Ports_Data/FeatureServer/0/query")
    assert "Daily_Trade_Data" not in fetcher.urls[0]
    query = {key: values[0] for key, values in parse_qs(parts.query).items()}
    assert query["where"] == "portid='port1114' AND date >= DATE '2026-11-06'"  # 35 days back, a full fortnight with room
    assert query["outFields"] == "date,portcalls,portcalls_cargo,portcalls_tanker"
    assert query["orderByFields"] == "date DESC" and query["f"] == "json"


# --- the week ---------------------------------------------------------------------------------------


def test_the_brief_keeps_the_latest_7_days_newest_first_and_the_week_before():
    snap = snapshot()
    assert snap["port"] == "port1114" and snap["read_at"] == READ_AT.isoformat()
    assert snap["days"] == [
        {"date": "2026-12-04", "total": 89, "cargo": 34, "tankers": 55},
        {"date": "2026-12-03", "total": 98, "cargo": 42, "tankers": 56},
        {"date": "2026-12-02", "total": 81, "cargo": 39, "tankers": 42},
        {"date": "2026-12-01", "total": 78, "cargo": 40, "tankers": 38},
        {"date": "2026-11-30", "total": 91, "cargo": 50, "tankers": 41},
        {"date": "2026-11-29", "total": 52, "cargo": 27, "tankers": 25},
        {"date": "2026-11-28", "total": 81, "cargo": 40, "tankers": 41},
    ]
    rows = {f["attributes"]["date"]: f["attributes"]["portcalls"] for f in RECORDED["features"]}
    before = sum(rows[(date(2026, 11, 21) + timedelta(days=n)).isoformat()] for n in range(7))
    assert snap["previous_week"] == {"total": before, "days_with_data": 7}


def test_the_weekly_line_has_the_dates_the_split_and_the_change():
    week = portwatch.week(snapshot())
    assert week["label"] == "Port calls, 28 Nov–4 Dec"
    assert (week["total"], week["cargo"], week["tankers"]) == (570, 272, 298)
    before = snapshot()["previous_week"]["total"]
    change = round((570 - before) / before * 100)
    sign = "−" if change < 0 else "+" if change > 0 else ""
    assert week["change"] == f"{sign}{abs(change)}% vs prior week"
    assert week["line"] == f"Port calls, 28 Nov–4 Dec: 570 · cargo 272 · tankers 298 ({week['change']})"


def test_details_rows_newest_first_and_no_data_instead_of_zero():
    gap = copy.deepcopy(RECORDED)
    gap["features"] = [f for f in gap["features"] if f["attributes"]["date"] != "2026-12-01"]
    result, _ = read(gap)
    week = portwatch.week(result.snapshot)
    assert week["rows"] == ["Fri 4 Dec · 89 · 34 · 55", "Thu 3 Dec · 98 · 42 · 56", "Wed 2 Dec · 81 · 39 · 42",
                            "Tue 1 Dec · no data", "Mon 30 Nov · 91 · 50 · 41", "Sun 29 Nov · 52 · 27 · 25",
                            "Sat 28 Nov · 81 · 40 · 41"]
    # A week with a missing day says so and shows no change: 6 days against 7 would mislead.
    assert week["total"] == 570 - 78 and week["change"] is None and week["days_with_data"] == 6
    assert "6 of 7 days" in week["line"] and "vs prior week" not in week["line"]


def test_the_change_rounds_half_away_from_zero_and_signs_with_a_real_minus():
    assert portwatch.change_text(100, 200) == "−50% vs prior week"
    assert portwatch.change_text(1005, 1000) == "+1% vs prior week"  # 0.5 rounds up
    assert portwatch.change_text(995, 1000) == "−1% vs prior week"
    assert portwatch.change_text(1000, 1000) == "0% vs prior week"


# --- failures (hard rule 9) -------------------------------------------------------------------------


@pytest.mark.parametrize("body, error, words", [
    (None, FetchError(portwatch.QUERY_URL, "HTTP 503"), "HTTP 503"),
    (b"<html>maintenance</html>", None, "not JSON"),
    ({"error": {"code": 499, "message": "Item does not exist or is inaccessible."}}, None, "HTTP 499"),
    ({"features": []}, None, "no port calls"),
    ({"features": [{"attributes": {"day": "2026-12-04"}}]}, None, "feed shape changed"),
])
def test_a_failed_read_is_no_data_and_one_failure_line(body, error, words):
    result, fetcher = read(body, error)
    assert result.snapshot is None and len(fetcher.urls) == 1
    assert len(result.failures) == 1 and result.failures[0]["source"] == "Port calls (IMF PortWatch)"
    assert words in result.failures[0]["error"]


# --- the date switch (config/site.toml) -------------------------------------------------------------


def test_the_cut_off_date_is_in_the_config():
    site = load_site()
    assert site.ships is True and site.ships_ended == date(2026, 12, 31)
    assert site.reads_ships(date(2026, 12, 30)) and not site.reads_ships(date(2026, 12, 31))
    assert not site.port_calls_on(date(2026, 12, 30)) and site.port_calls_on(date(2026, 12, 31))
    assert "ships_ended = 2026-12-31" in (ROOT / "config" / "site.toml").read_text(encoding="utf-8")


def test_the_cut_off_must_be_a_date(tmp_path):
    from haven.config import load_site as load

    text = (ROOT / "config" / "site.toml").read_text(encoding="utf-8").replace(
        "ships_ended = 2026-12-31", 'ships_ended = "31 Dec"')
    (tmp_path / "site.toml").write_text(text, encoding="utf-8")
    with pytest.raises(ConfigError, match="ships_ended"):
        load(tmp_path / "site.toml")


def test_without_a_cut_off_nothing_changes():
    site = replace(load_site(), ships_ended=None)
    assert site.reads_ships(date(2027, 6, 1)) and not site.port_calls_on(date(2027, 6, 1))


# --- the morning run --------------------------------------------------------------------------------


def run_job(tmp_path, *, ships, port_calls, port_step):
    from dataclasses import replace as dc_replace

    import test_run
    from haven import run as runner

    fake = test_run.Fake()
    ticks = iter(test_run.START + timedelta(seconds=10 * n) for n in range(1000))

    def no_ships(read_at):
        raise AssertionError("contacted aisstream.io")

    steps = dc_replace(fake.steps(), ships=no_ships, port_calls=port_step)
    return runner.run(data_dir=tmp_path, utc_now=lambda: next(ticks), client=object(), fetcher=object(),
                      sources=test_run.SOURCES, filter_config=object(), steps=steps, ships=ships,
                      port_calls=port_calls)


def test_from_the_cut_off_the_run_reads_portwatch_once_and_no_ships(tmp_path):
    calls = []

    def port_step(fetcher, read_at):
        calls.append(read_at)
        return portwatch.PortCallsResult(snapshot=snapshot(), failures=[])

    outcome = run_job(tmp_path, ships=False, port_calls=True, port_step=port_step)
    assert len(calls) == 1
    assert outcome.brief["port_calls"] == snapshot() and outcome.brief["ships"] is None


def test_a_failed_portwatch_read_still_publishes_with_a_failure_line(tmp_path):
    line = {"source": portwatch.FAILURE_SOURCE, "error": f"{portwatch.QUERY_URL}: HTTP 503"}
    outcome = run_job(tmp_path, ships=False, port_calls=True,
                      port_step=lambda fetcher, read_at: portwatch.PortCallsResult(snapshot=None, failures=[line]))
    assert outcome.exit_code == 0 and outcome.brief["port_calls"] is None
    assert line in outcome.brief["build"]["failures"]


def test_before_the_cut_off_portwatch_is_not_read_and_the_brief_has_no_port_calls(tmp_path):
    def must_not_run(fetcher, read_at):
        raise AssertionError("read PortWatch before the cut-off")

    outcome = run_job(tmp_path, ships=False, port_calls=False, port_step=must_not_run)
    assert "port_calls" not in outcome.brief


def test_main_takes_both_switches_from_the_brief_date(monkeypatch):
    from haven import run as runner

    seen = {}
    monkeypatch.setattr(runner, "load_env", lambda: None)
    monkeypatch.setattr(runner.clock, "system_clock", lambda: datetime(2026, 12, 31, 5, 45, tzinfo=AMSTERDAM))
    monkeypatch.setattr(runner, "run", lambda **kwargs: seen.update(kwargs) or runner._outcome(
        runner.ALREADY_WRITTEN, "test"))
    runner.main([])
    assert seen["ships"] is False and seen["port_calls"] is True
    monkeypatch.setattr(runner.clock, "system_clock", lambda: datetime(2026, 12, 30, 5, 45, tzinfo=AMSTERDAM))
    runner.main([])
    assert seen["ships"] is True and seen["port_calls"] is False


def test_no_ships_retry_from_the_cut_off(tmp_path):
    from haven import guard, storage

    day = date(2026, 12, 31)
    path = storage.path("briefs", day, tmp_path)
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"ships": None, "build": {"failures": [
        {"source": guard.SHIPS_FAILURE_SOURCE, "error": "timed out"}]}}), encoding="utf-8")
    decision = guard.decide(guard.SCHEDULE, schedule=guard.LAST_TRIGGER_CRON, data_dir=tmp_path,
                            utc_now=lambda: datetime(2026, 12, 31, 6, 45, tzinfo=AMSTERDAM))
    assert not decision.build and not decision.ships_only


# --- the page ---------------------------------------------------------------------------------------


def port_calls_brief(day="2026-12-31", snap="recorded", **fields):
    failures = [] if snap is not None else [{"source": portwatch.FAILURE_SOURCE,
                                            "error": f"{portwatch.QUERY_URL}: HTTP 503"}]
    brief = make_brief(day, port_calls=snapshot() if snap == "recorded" else snap,
                       build={"sources_checked": 8, "items_collected": 10, "items_kept": 0, "failures": failures})
    brief.update(fields)
    return brief


def test_the_port_calls_take_the_ships_slots(tmp_path):
    html = render_days(tmp_path, port_calls_brief())["2026-12-31"]
    week = portwatch.week(snapshot())
    chip = html[html.index('class="status-chip" href="#dial-port-calls"'):]
    assert "Port calls, 28 Nov–4 Dec" in text_of(chip[:chip.index("</li>")]) and "570" in chip[:chip.index("</li>")]
    panel = html[html.index('<ul class="panel-status"'):]
    panel = text_of(panel[:panel.index("</ul>")])
    assert "Port calls, 28 Nov–4 Dec" in panel and "570" in panel
    dial = html[html.index('id="dial-port-calls"'):]
    dial = dial[:dial.index("</li>\n")]
    words = text_of(dial)
    for part in ("Port calls, 28 Nov–4 Dec", "570", "cargo 272 · tankers 298", week["change"], NOTE):
        assert part in words, part
    assert CREDIT in plain(dial)
    assert 'href="https://portwatch.imf.org"' in dial
    assert "IMF logo" not in html and "imf.org/external" not in html and "endorse" not in words.lower()
    assert 'data-key="ships"' not in html and "dials no-ships" not in html


def test_the_details_toggle_is_closed_and_lists_each_day_newest_first(tmp_path):
    html = render_days(tmp_path, port_calls_brief())["2026-12-31"]
    dial = html[html.index('id="dial-port-calls"'):]
    details = dial[dial.index('<details class="dial-details'):dial.index("</details>")]
    assert "<details class=\"dial-details\"><summary>Details</summary>" in details.replace("\n", "")
    assert " open" not in details.split(">", 1)[0]  # closed by default; a native toggle, nothing stored
    rows = re.findall(r"<p>([^<]+)</p>", details)
    assert rows[0] == "Day · total · cargo · tankers"
    assert rows[1:] == portwatch.week(snapshot())["rows"] and rows[1].startswith("Fri 4 Dec")


def test_no_ship_layer_from_the_cut_off(tmp_path):
    html = render_days(tmp_path, port_calls_brief())["2026-12-31"]
    assert "chart-filter" not in html and "ship-list" not in html and '"ship_view"' not in html.split("map-data")[0]
    assert "AIS snapshot failed" not in text_of(html)


def test_a_failed_read_shows_no_data_and_the_failure_line(tmp_path):
    html = render_days(tmp_path, port_calls_brief(snap=None))["2026-12-31"]
    dial = html[html.index('id="dial-port-calls"'):]
    dial = text_of(dial[:dial.index("</li>\n")])
    assert "No data" in dial and NOTE in dial and "Details" not in dial
    assert "Port calls (IMF PortWatch) could not be reached today." in text_of(html)


def test_past_briefs_keep_their_ships_even_with_the_switch_off(tmp_path, monkeypatch):
    # The owner's decision (11 Dec 2026): the switch stops new ship reads only.
    from tests.test_render_real import switch_ships_off

    switch_ships_off(monkeypatch)
    render.render_site(ROOT / "data" / "briefs", tmp_path / "off")
    on = tmp_path / "on"
    monkeypatch.undo()
    render.render_site(ROOT / "data" / "briefs", on)
    for page in ("days/2026-12-02.html", "days/2026-12-03.html", "days/2026-12-11.html", "archive.html"):
        assert (tmp_path / "off" / page).read_bytes() == (on / page).read_bytes(), page


def test_each_archive_page_keeps_its_own_week(tmp_path):
    later = copy.deepcopy(snapshot())
    later["days"][0]["total"] = 100
    pages = render_days(tmp_path, port_calls_brief("2026-12-31"), port_calls_brief("2027-01-01", snap=later))
    assert "570" in text_of(pages["2026-12-31"]) and "581" in text_of(pages["2027-01-01"])


# --- How it works, SOURCES.md and the spec ----------------------------------------------------------


def test_how_it_works_changes_only_from_the_cut_off(tmp_path):
    render_days(tmp_path, make_brief("2026-12-30"))
    before = text_of((tmp_path / "site" / "about.html").read_text(encoding="utf-8"))
    assert "about 10 minutes of AIS each morning from aisstream.io" in before and "PortWatch" not in before
    later = tmp_path / "later"
    render_days(later, port_calls_brief())
    after = (later / "site" / "about.html").read_text(encoding="utf-8")
    assert NOTE in text_of(after) and CREDIT in plain(after)
    assert "once a week" in text_of(after) and "Tuesday" in text_of(after)


def test_sources_and_spec_record_it():
    sources = (ROOT / "SOURCES.md").read_text(encoding="utf-8")
    spec = (ROOT / "docs" / "SPEC.md").read_text(encoding="utf-8")
    for text in (sources, spec):
        assert "Daily_Ports_Data" in text and "port1114" in text and CREDIT in text
    assert "ships_ended" in spec and "off on the live site" not in spec  # the #207 mismatch, fixed
