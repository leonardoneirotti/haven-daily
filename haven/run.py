"""Pipeline runner: collect → filter → summarise → status → brief, written once (spec §5.1, §5.6; issue #22).

`python -m haven.run [--last-trigger] [--data-dir DIR]` is what the morning job (#26) runs. It
writes today's three files **once** (`haven.storage.write_day`, all or nothing, the brief last):

- `data/items/<today>.jsonl`: every item collected this morning, kept and dropped, with its filter
  decision and (kept items) the summariser's output (§6.1);
- `data/status/<today>.json`: every status reading (weather, Kaub, Lobith, strike flag), No data
  as `null` (§6.1);
- `data/briefs/<today>.json`: the brief (§6): `sample: false`, `built_at` (Amsterdam time),
  `corrections: []`, the shown readings, every kept item, and the `build` block.

The order, and why:

1. **Collect** (`haven.collect.run_collect`): every source, duplicates of the last 14 days dropped.
   Its `feeds_read_at` is "the run" for the filter's 48 h and 12 h rules and for the summariser.
2. **Filter** (`haven.filter.run_filter`): rules, then Haiku for what the rules can't decide.
3. **Article text** (`haven.collect.add_article_text`) for **kept items only**, in memory.
4. **Summariser, sent** (`haven.summarise.start_batch`): one batch, returns at once.
5. **Weather and Rhine** (`haven.weather`, `haven.rhine`) while the batch runs, so they cost no
   time (the 20 minutes count from when the batch was sent, §5.5). Each is read at its own time.
6. **Summariser, collected** (`haven.summarise.finish_batch`): waits at most 20 minutes, Haiku
   fallback for what the batch didn't answer.
7. **Strike flag** (`haven.strike.read_strike_flag`) from today's items and the stored days.
8. **The brief's items**: today's with the last 24 hours, one item per story (`haven.carry`), then
   same news on one card (`haven.grouping`, one Haiku call, #230).
9. **Write** the three files.

**Each step catches its own errors** (hard rule 9): the steps already turn a source or API problem
into failure lines; a crash inside a step (a bug of ours) becomes one more line, `unexpected error
(<type>)`, naming the kind of error only (the traceback goes to the job log), and the run goes on
with what that step would give on a bad day: no items, No data, items unrated.

**The AI fully unavailable** (§5.6): the relevance check or the summariser reports the AI as
unavailable (no key, key rejected, the first 3 calls failing). Then **nothing is written** and the
run exits 1, so GitHub notifies the owner and the next trigger retries. An unavailable relevance
check stops the run at once: no article pages, no batch, no status requests. **With
`--last-trigger`** (the 06:45 UTC run, #26) a **reduced brief** is written instead: status as
normal, strike flag No data, only the items auto-kept by the rules, all unrated,
`build.ai_unavailable: true` (#6).

**Write once:** if any of today's three files already exists, the run stops before any request
or AI call and exits 2, changing nothing.

**Ships, then port calls** (#207): the ships switch and its end date (`config/site.toml`,
`ships_ended`) decide per brief date: before it, about 10 minutes of aisstream.io in the batch's wait;
from it on, no ship source, and one PortWatch request for the week's port calls (`haven.portwatch`).

**`--ships-only`** (#207): the last trigger's retry when today's brief has no ships because the
morning ship read failed (the guard decides): only `haven.ships_now.add_ships`, no collect, no AI.
"""

from __future__ import annotations

import argparse
import os
import sys
import traceback
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Callable

from haven import ais, carry, clock, grouping, ongoing, portwatch, ships_now, storage
from haven.collect import ArticleResult, CollectResult, add_article_text, run_collect
from haven.config import load_filter, load_sources
from haven.env import load_env
from haven.fetch import Fetcher
from haven.filter import AI_CHECK, FilterResult, ai_client, drop_injected, run_filter
from haven.rhine import RhineResult, kaub_no_data, lobith_no_data, read_rhine
from haven.strike import FAILURE_SOURCE as STRIKE_STEP
from haven.strike import StrikeFlag, StrikeResult, read_strike_flag, reading
from haven.summarise import SUMMARISER, SummaryResult, brief_item, finish_batch, known_strikes, start_batch, unrated
from haven.weather import FAILURE_SOURCE as WEATHER_STEP
from haven.weather import WeatherResult, no_data_reading, read_weather

__all__ = ["AI_UNAVAILABLE", "ALREADY_WRITTEN", "REDUCED", "WRITTEN", "Outcome", "Steps", "main", "run"]

WRITTEN = "written"  # a normal brief
REDUCED = "reduced"  # the AI was unavailable on the last trigger: a reduced brief (§5.6)
AI_UNAVAILABLE = "ai-unavailable"  # nothing written; the next trigger retries
ALREADY_WRITTEN = "already-written"  # today's files exist; nothing done
EXIT_CODES = {WRITTEN: 0, REDUCED: 0, AI_UNAVAILABLE: 1, ALREADY_WRITTEN: 2}

# The `source` of a failure line when a step itself crashes (the steps name their own otherwise).
COLLECT_STEP = "Collect step"
FILTER_STEP = "Relevance filter"
ARTICLE_STEP = "Article text"
RHINE_STEP = "Rhine level"
SHIPS_STEP = ais.FAILURE_SOURCE  # "Ship positions (aisstream.io)" (#156)
KNOWN_STRIKE_DAYS = 14  # the summariser's known-strike list (§5.5, §5.7)
_AI_DOWN = "AI unavailable: "  # how the filter and summariser start their outage line

FROM_ENV = object()  # `client` default: make one from ANTHROPIC_API_KEY (None = no key = AI unavailable)


def _read_ships(read_at):
    """About 10 minutes of aisstream.io (#156, permission of 29 Nov 2026), in the summary batch's wait."""
    return ais.read_ais(os.environ.get("AISSTREAM_API_KEY"), read_at)


@dataclass(frozen=True)
class Steps:
    """The pipeline's steps, replaceable in tests (each with the real function's signature)."""
    collect: Callable = run_collect  # (sources, fetcher, today, data_dir=, now=) -> CollectResult
    filter: Callable = run_filter  # (items, sources, config, now, client) -> FilterResult
    article_text: Callable = add_article_text  # (items, sources, fetcher) -> ArticleResult
    start_summary: Callable = start_batch  # (items, client, known, today, read_at=) -> pending batch
    finish_summary: Callable = finish_batch  # (pending) -> SummaryResult
    weather: Callable = read_weather  # (fetcher, read_at) -> WeatherResult
    rhine: Callable = read_rhine  # (fetcher, read_at) -> RhineResult
    ships: Callable = _read_ships  # (read_at) -> ais.AisResult, only when ships are asked for (#156)
    port_calls: Callable = portwatch.read_port_calls  # (fetcher, read_at) -> PortCallsResult, from ships_ended (#207)
    group: Callable = grouping.group  # (items, client) -> grouping.GroupResult (#230)


@dataclass(frozen=True)
class Outcome:
    result: str  # WRITTEN / REDUCED / AI_UNAVAILABLE / ALREADY_WRITTEN
    exit_code: int
    message: str
    brief: dict | None = None
    paths: tuple[Path, ...] = field(default=())


# The run log's line for an item the page won't show (#155): every title on the site is English
# (#153), and an item in Dutch without an English summary has nothing to write one from.
HIDDEN = "English titles"


def hidden_items(items: list[dict]) -> list[dict]:
    """A failure line for every brief item not in English with no English title, which happens only
    when it has no English summary (headline-only, article not read, unrated): render.has_english_title
    leaves it off the page. An item with a summary always has a title (summarise.title_from_summary)."""
    lines = []
    for item in items:
        language = item.get("language") or "en"
        if language != "en" and not item.get("headline_en"):
            where = "in Dutch" if language == "nl" else "not in English"
            lines.append({"source": HIDDEN, "error": f"{item.get('url')}: an item {where} has no English summary, "
                                                     f"so it is not shown"})
    return lines


def log_lines(brief: dict) -> list[str]:
    """The run log's lines about the brief's items, then its failures: why an item was written outside
    the batch (#143), and a pin taken from the item's own text because the AI picked no listed place
    (#164)."""
    lines = []
    for item in brief["items"]:
        written = item.get("written_by") or {}
        if written.get("why"):
            lines.append(f"Outside the batch: {item['url']}: {written['why']}")
        if item.get("place_named"):
            lines.append(f"Place from the item's text: {item['url']}: {item['place_named']} "
                         f"(the AI picked no listed place)")
    lines += [f"FAILURE  {failure['source']}: {failure['error']}" for failure in brief["build"]["failures"]]
    return lines


def _outcome(result: str, message: str, brief: dict | None = None, paths=()) -> Outcome:
    return Outcome(result=result, exit_code=EXIT_CODES[result], message=message, brief=brief, paths=tuple(paths))


def _guarded(source: str, failures: list[dict], call: Callable):
    """`call()`, or None after a crash, which becomes one failure line (kind of error only)."""
    try:
        return call()
    except Exception as error:  # a bug of ours must not stop the morning run (hard rule 9)
        traceback.print_exc(file=sys.stderr)  # the details go to the job log, not the public page
        failures.append({"source": source, "error": f"unexpected error ({type(error).__name__})"})
        return None


def run(*, last_trigger: bool = False, data_dir: Path = storage.DATA_DIR, utc_now=clock.system_clock,
        client=FROM_ENV, fetcher=None, sources=None, filter_config=None, steps: Steps | None = None,
        ships: bool = False, port_calls: bool = False) -> Outcome:
    """The morning pipeline, once. Writes today's three files or nothing; never half of them.
    `ships`: read the morning ship snapshot too (the `ships` switch, or a dry run's preview, #156);
    otherwise no ship source is contacted. `port_calls`: one PortWatch request for the week's port
    calls (from `ships_ended`, #207); the brief then has `port_calls`, else no such key."""
    steps = steps or Steps()
    data_dir = Path(data_dir)
    today = clock.today(utc_now)

    def now() -> datetime:
        return clock.now(utc_now).replace(microsecond=0)

    existing = [f"{p.parent.name}/{p.name}" for p in (storage.path(k, today, data_dir) for k in storage.WRITE_ORDER)
                if p.exists()]
    if existing:
        return _outcome(ALREADY_WRITTEN, f"{', '.join(existing)} already exists: a day's files are written once. "
                                         "Nothing was done.")

    sources = load_sources() if sources is None else sources
    filter_config = load_filter() if filter_config is None else filter_config
    fetcher = Fetcher() if fetcher is None else fetcher
    client = ai_client() if client is FROM_ENV else client
    failures: list[dict] = []  # in pipeline order, for build.failures
    started = now()

    # 1. Collect.
    collected = _guarded(COLLECT_STEP, failures,
                         lambda: steps.collect(sources, fetcher, today, data_dir=data_dir, now=now))
    if collected is None:  # no items, and no feed read time the next PIN gap check could trust
        collected = CollectResult(items=[], failures=[], feeds_read_at=None, sources_checked=0,
                                  items_collected=0, duplicates=0)
    failures.extend(collected.failures)
    read_at = datetime.fromisoformat(collected.feeds_read_at) if collected.feeds_read_at else started

    # 2. Filter.
    filtered = _guarded(FILTER_STEP, failures,
                        lambda: steps.filter(collected.items, sources, filter_config, read_at, client))
    if filtered is None:  # nothing decided, so nothing kept
        filtered = FilterResult(items=list(collected.items), failures=[], ai_unavailable=False)
    failures.extend(filtered.failures)
    items = list(filtered.items)  # every collected item, in collection order
    kept_at = [n for n, item in enumerate(items) if item.filter and item.filter.get("kept")]
    ai_down = filtered.ai_unavailable
    if ai_down and not last_trigger:
        return _ai_unavailable(failures)

    # 3-4. Article text for the kept items, then send the batch.
    pending = texts = None
    if not ai_down:
        texts = _guarded(ARTICLE_STEP, failures, lambda: steps.article_text([items[n] for n in kept_at], sources, fetcher))
        if texts is None:
            texts = ArticleResult(items=[items[n] for n in kept_at], failures=[])
        failures.extend(texts.failures)
        # Fix 6 (#125): the article text is in memory now, so the rules' check for text addressed to
        # an AI runs again; such an item is dropped (with a failure line) and never reaches the AI.
        checked, injected = drop_injected(texts.items)
        failures.extend(injected)
        for n, item in zip(kept_at, checked):
            items[n] = item
        kept_at = [n for n, item in zip(kept_at, checked) if item.filter.get("kept")]
        texts = ArticleResult(items=[item for item in checked if item.filter.get("kept")], failures=texts.failures)
        known = _guarded(SUMMARISER, failures, lambda: _known_strikes(today, data_dir)) or []
        pending = _guarded(SUMMARISER, failures,
                           lambda: steps.start_summary(texts.items, client, known, today, read_at=read_at))

    # 5. Weather and Rhine while the batch runs; their failure lines go after the summariser's.
    status_failures: list[dict] = []
    weather = _guarded(WEATHER_STEP, status_failures, lambda: steps.weather(fetcher, now()))
    weather = weather or WeatherResult(no_data_reading(now()))
    rhine = _guarded(RHINE_STEP, status_failures, lambda: steps.rhine(fetcher, now()))
    rhine = rhine or RhineResult(kaub=kaub_no_data(), lobith=lobith_no_data())
    # The ship snapshot (#156), also in the batch's wait; never without `ships`.
    ship_snapshot = None
    if ships:
        found = _guarded(SHIPS_STEP, status_failures, lambda: steps.ships(now()))
        if found is not None:
            ship_snapshot = found.snapshot
            status_failures.extend(found.failures)
    # The week's port calls (#207), one request, also in the batch's wait; never without `port_calls`.
    port_week = None
    if port_calls:
        read = _guarded(portwatch.FAILURE_SOURCE, status_failures, lambda: steps.port_calls(fetcher, now()))
        if read is not None:
            port_week = read.snapshot
            status_failures.extend(read.failures)

    # 6. Collect the summaries.
    summary = None
    if not ai_down:
        if pending is not None:
            summary = _guarded(SUMMARISER, failures, lambda: steps.finish_summary(pending))
        if summary is None:  # the summariser crashed: the kept items stay, unrated
            summary = SummaryResult(items=[replace(item, ai=unrated()) for item in texts.items], failures=[],
                                    unavailable=None)
        failures.extend(summary.failures)
        ai_down = summary.unavailable is not None
        if ai_down and not last_trigger:
            return _ai_unavailable(failures)
        if not ai_down:
            for n, done in zip(kept_at, summary.items):
                items[n] = done

    # The reduced brief (§5.6): only the items the rules auto-kept, all unrated.
    if ai_down:
        shown_at = [n for n in kept_at if items[n].filter.get("stage") == "rules"]
        for n in shown_at:
            items[n] = replace(items[n], ai=unrated())
        summaries = {"batch": 0, "fallback": 0}
    else:
        shown_at = kept_at
        summaries = summary.summaries

    # 7. Strike flag, from today's items and the stored days.
    records = [item.record() for item in items]
    strike = _guarded(STRIKE_STEP, status_failures, lambda: read_strike_flag(
        records, today, read_at, sources, ai_unavailable=ai_down, data_dir=data_dir))
    strike = strike or StrikeResult(reading(StrikeFlag(None, None), read_at))
    status_failures.extend(weather.failures + rhine.failures + strike.failures)

    # 8. The brief, and the three files.
    shown = [brief_item(items[n], sources) for n in shown_at]
    # The last 24 hours (#201): today's items with every item an earlier brief showed from the 24 hours
    # before the read time (stored summaries and ratings, no new AI); one item per story (#193, #199);
    # before the window, repeats are not new and lasting events are Still in effect (#199).
    # No part of this stops the brief (#229, hard rule 9): a crash is a failure line, that part left out.
    previous = carry.guarded(carry.EARLIER_BRIEFS, failures,
                             lambda: ongoing.previous_items(today, data_dir / "briefs", failures), [])
    shown, still, counts = carry.combine(today, read_at, shown, previous, failures)
    # Same news, one card (#230): one Haiku call labels the items; one card per event and effect, the
    # newest report leads. No answer, or a crash: the items as they are, with a failure line (#229).
    grouped = None
    if not ai_down:  # the reduced brief (§5.6) has no AI at all
        grouped = carry.guarded(grouping.SOURCE, failures, lambda: steps.group(shown, client), None)
    if grouped is not None:
        failures.extend(grouped.failures)
        shown = grouped.items
    brief = {
        "date": today.isoformat(),
        "sample": False,
        "built_at": now().isoformat(),
        "corrections": [],
        "status": [weather.reading, *rhine.shown, strike.reading],
        "items": shown,
        "still_in_effect": still,
        "build": {
            "sources_checked": collected.sources_checked,
            "items_collected": len(collected.items),
            "duplicates": collected.duplicates,
            "items_kept": len(shown_at),
            "same_story_merged": counts["same_story_merged"] + (grouped.merged if grouped else 0),
            "carried_over": counts["carried_over"],
            "repeats_dropped": counts["repeats"],
            "still_in_effect_updates": counts["updates"],
            "summaries": summaries,
            "ai_unavailable": ai_down,
            "feeds_read_at": collected.feeds_read_at,
            "failures": failures + status_failures + hidden_items(shown),  # printed in the run log too
            "ai_usage": _usage(filtered, summary, grouped),
        },
        "ships": ship_snapshot,  # None unless asked for (#156)
    }
    if port_calls:
        brief["port_calls"] = port_week  # None: the read failed (a failure line says so, hard rule 9)
    stored_status = [weather.reading, *rhine.stored, strike.reading]
    try:
        paths = storage.write_day(today, {"items": records, "status": stored_status, "briefs": brief}, data_dir)
    except storage.AlreadyWrittenError as error:  # another run wrote today's files in the meantime
        return _outcome(ALREADY_WRITTEN, f"{error}. Nothing was written.")
    kind = "Reduced brief (AI unavailable)" if ai_down else "Brief"
    return _outcome(REDUCED if ai_down else WRITTEN,
                    f"{kind} for {today.isoformat()} written: {len(collected.items)} new items, "
                    f"{len(shown_at)} in the brief, {len(brief['build']['failures'])} failure lines.",
                    brief, paths)


def _ai_unavailable(failures: list[dict]) -> Outcome:
    why = [f["error"][len(_AI_DOWN):] for f in failures if f["error"].startswith(_AI_DOWN)]
    return _outcome(AI_UNAVAILABLE, f"AI unavailable ({'; '.join(why) or 'no reason given'}): nothing was written. "
                                    "The next trigger retries; the last one (--last-trigger) writes a reduced brief.")


def _known_strikes(today: date, data_dir: Path) -> list[dict]:
    """The summariser's known strikes from the 14 stored days before today; a broken day is skipped
    (the duplicate check has already reported it)."""
    days = []
    for back in range(1, KNOWN_STRIKE_DAYS + 1):
        day = today - timedelta(days=back)
        try:
            records = storage.read("items", day, data_dir)
        except storage.StorageError:
            continue
        if records is not None:
            days.append((day, records))
    return known_strikes(days)


def _usage(filtered: FilterResult, summary: SummaryResult | None, grouped=None) -> dict:
    """Calls and tokens per AI step, for the week-one cost check (§2 AI budget)."""
    summary = summary or SummaryResult(items=[], failures=[], unavailable=None)
    return {
        "relevance_check": {"calls": filtered.ai_calls, "input_tokens": filtered.input_tokens,
                            "output_tokens": filtered.output_tokens},
        # input/output_tokens are all the summariser's tokens; batch_* the half-price part and
        # standard_* the full-price part (#143), so the cost is read per route.
        "summariser": {"calls": summary.calls, "input_tokens": summary.input_tokens,
                       "output_tokens": summary.output_tokens, "batch_input_tokens": summary.batch_input_tokens,
                       "batch_output_tokens": summary.batch_output_tokens,
                       "standard_input_tokens": summary.standard_input_tokens,
                       "standard_output_tokens": summary.standard_output_tokens},
        "grouping": {"calls": grouped.calls if grouped else 0,  # #230, Haiku 5.5 standard
                     "input_tokens": grouped.input_tokens if grouped else 0,
                     "output_tokens": grouped.output_tokens if grouped else 0},
    }


def main(argv=None) -> int:
    """`python -m haven.run [--last-trigger] [--data-dir DIR]`. Exit 0 = brief written, 1 = AI
    unavailable (nothing written), 2 = today's files already exist (nothing done)."""
    parser = argparse.ArgumentParser(prog="python -m haven.run", description=__doc__.splitlines()[0])
    parser.add_argument("--last-trigger", action="store_true",
                        help="the day's last scheduled run: if the AI is unavailable, write a reduced brief")
    parser.add_argument("--data-dir", type=Path, default=storage.DATA_DIR,
                        help="where data/items, data/status and data/briefs live (default: the repo's data/)")
    parser.add_argument("--ships-preview", action="store_true",
                        help="dry runs only (#156): read the morning ship snapshot although the ships switch is off")
    parser.add_argument("--ships-only", action="store_true",
                        help="the last trigger's retry (#207): add ships to today's brief, no AI, no new brief")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # headlines and "·" on a Windows console
    load_env()
    if args.ships_only:
        added = ships_now.add_ships(data_dir=args.data_dir)
        print(added.message)  # counts only: names and positions stay in the brief (#156)
        return added.exit_code
    from haven.config import load_site

    site, today = load_site(), clock.today(clock.system_clock)
    # The switch and its end date (config/site.toml, #207), or a dry run's preview; then port calls.
    ships = site.reads_ships(today) or args.ships_preview
    outcome = run(last_trigger=args.last_trigger, data_dir=args.data_dir, ships=ships,
                  port_calls=site.port_calls_on(today))
    print(outcome.message)
    if outcome.brief is not None:
        build = outcome.brief["build"]
        usage = build["ai_usage"]
        print(f"Summaries: {build['summaries']['batch']} batch, {build['summaries']['fallback']} fallback. "
              f"AI tokens: relevance check {usage['relevance_check']['input_tokens']:,} in / "
              f"{usage['relevance_check']['output_tokens']:,} out; summariser batch "
              f"{usage['summariser']['batch_input_tokens']:,} in / {usage['summariser']['batch_output_tokens']:,} out, "
              f"standard {usage['summariser']['standard_input_tokens']:,} in / "
              f"{usage['summariser']['standard_output_tokens']:,} out.")
        snap = outcome.brief.get("ships")
        if snap:  # counts only: names and positions stay in the brief (#156)
            vessels = snap["vessels"]
            print(f"Ships: {len(vessels)} kept, {sum(1 for v in vessels if v['place'])} matched to places.")
        for line in log_lines(outcome.brief):
            print(line)
        for path in outcome.paths:
            print(f"Wrote {path}")
    return outcome.exit_code


if __name__ == "__main__":
    sys.exit(main())
