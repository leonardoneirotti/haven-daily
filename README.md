# Haven Daily

**What is affecting the Port of Rotterdam today, and what it means for a logistics planner. A new page every morning.**

Live site: https://havendaily.nl/
Sample site (invented data): https://havendaily.nl/sample/

Haven Daily is a personal, unofficial portfolio project. It is not affiliated with the Port of Rotterdam Authority and uses none of its branding.

## What you see

Every morning at about 06:45 (Amsterdam time) the site publishes one page:

- **The news that matters:** up to five items from port, shipping and logistics sources, each with a short summary, an "impact for planners" line, a severity, and a link to the original.
- **A chart of the port:** each item pinned to its place (a terminal, lock, bridge or tunnel), plus a morning snapshot of the seagoing cargo ships and tankers in the area.
- **Port status:** weather warnings (KNMI via MeteoAlarm), the Rhine water level at Kaub, a strike flag, and the number of ships in the area.

Every past day stays in the archive. A published page is never changed silently: a fix afterwards adds a visible correction note.

## How it works

```mermaid
flowchart LR
  A["Collect<br/>RSS feeds and news pages"] --> B["Filter<br/>rules, then Claude Haiku 5.5"]
  B --> C["Summarise<br/>Claude Sonnet 5.5, batch"]
  C --> D["Status<br/>weather · Rhine · strikes · ships"]
  D --> E["Brief<br/>one JSON file per day"]
  E --> F["Render<br/>static HTML"]
  F --> G["GitHub Pages"]
```

One GitHub Actions job runs each morning. It collects, builds the day's brief, commits it to `main` and publishes the site. There is no server and no database: each day is a plain JSON file in `data/briefs/`, written once.

If one source or step fails, the rest of the page still builds and the page shows what failed. The page never skips a day.

## Key decisions

- **The AI never invents.**
  - It picks places and tags from fixed lists, and the code checks every answer: summaries are one or two sentences, and impacts are written as possible, never as certain.
  - A severity can be "unrated".
  - Strike dates appear only when the source states them.
- **Sources and permissions.**
  - Every item links to its original source.
  - Paywalled sources, and sources that block AI crawlers, are shown as headline and link only.
  - RTV Rijnmond gave written permission for AI summaries, on conditions.
  - MeteoAlarm agreed to the daily weather snapshot.
  - aisstream.io agreed to one short ship snapshot each morning.
  - What each one allowed, and how its conditions are met: [`docs/permissions/`](docs/permissions/).
- **Cost.** The budget for all AI calls is under €5 a month. A cheaper model filters first, and summaries go through the Batch API. Real costs are checked after the first week.
- **Speed.** On a phone, the news shows within 1.5 s and the chart within 2.5 s. These targets and a map-pin layout check run in GitHub Actions on every pull request.
- **Privacy.**
  - No cookies, no browser storage, no analytics or tracking.
  - Nothing is loaded from other sites: fonts, map data and scripts are all served by this site.
  - Enforced by a test (`tests/test_privacy.py`).
- **No article text is stored.** Text from other publishers is read in memory only. The repository holds headlines, links and our own summaries.

Every decision, with the reason for it: [`docs/SPEC.md`](docs/SPEC.md). Sources and their verdicts: [`SOURCES.md`](SOURCES.md). Vocabulary: [`GLOSSARY.md`](GLOSSARY.md). The roadmap is the [issue list](https://github.com/leonardoneirotti/haven-daily/issues).

## How it was built

I designed and directed Haven Daily, and built it with [Claude Code](https://claude.com/claude-code), Anthropic's AI coding tool. I set the goals and the rules, made the decisions recorded in the spec, and reviewed and approved every change. Claude Code wrote most of the code and the tests under that direction.

Every change went through a GitHub issue and a pull request, with the tests written first. About 2,500 automated tests run on every pull request.

## About me

Leonardo Neirotti · Second-year International Business student (Supply Chain Management) at Rotterdam University of Applied Sciences. Looking for a 20-week internship from February 2027. [LinkedIn](https://www.linkedin.com/in/leonardo-neirotti)

## Run it yourself

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --require-hashes -r requirements.txt
.\.venv\Scripts\python.exe -m haven.render
```

Then open `site/index.html` in a browser. Without `--briefs` the renderer uses the real briefs in `data/briefs/` once there is one, and the sample briefs until then.

Run all tests:

```powershell
.\.venv\Scripts\python.exe -m pip install --require-hashes -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest
```

The tests never need an API key and never use the internet (`tests/conftest.py` removes the keys and blocks outside connections). GitHub Actions runs them on every pull request and every push to `main` (`.github/workflows/tests.yml`).

For local runs that need API keys: copy `.env.example` to `.env` and fill in the values. `.env` is git-ignored; online, the keys are GitHub Actions secrets. The Claude API key is `ANTHROPIC_API_KEY`.

To see what the relevance filter keeps and drops today (reads the sources once, writes nothing; the AI check costs a fraction of a cent):

```powershell
.\.venv\Scripts\python.exe -m haven.filter               # rules + AI check (needs ANTHROPIC_API_KEY)
.\.venv\Scripts\python.exe -m haven.filter --rules-only  # rules only, no API calls
```

The morning pipeline (collect, filter, summarise, status, brief) writes today's `data/items/`, `data/status/` and `data/briefs/` files once. It calls the Claude API (Sonnet through the batch, up to 20 minutes), so it costs real money; to try it without touching the repo's `data/`, point it at another folder:

```powershell
.\.venv\Scripts\python.exe -m haven.run --data-dir $env:TEMP\haven-data   # exit 0 = written, 1 = AI unavailable, 2 = already written today
```

The basemap is already built. To rebuild it (for example after changing the map area or place names in `tools/build_basemap.py`):

```powershell
.\.venv\Scripts\python.exe -m pip install --require-hashes -r requirements-dev.txt
.\.venv\Scripts\python.exe tools\build_basemap.py
```

It downloads coastlines and water areas, and separately roads, railways, breakwaters and storage tanks, once from the Overpass API (cached in `data/basemap/osm-cache.json` and `osm-detail-cache.json`). It cuts the map rectangle along the coastline, keeps the land, and stores the detail compactly (about 650 KB for the whole `basemap.js`, roughly 200 KB as GitHub Pages sends it compressed).

The social preview card (`static/social-preview.png`, what LinkedIn shows for a link to the site) is drawn by a script from the site's own texts, colours and fonts. Remake it after changing any of them:

```powershell
.\.venv\Scripts\python.exe tools\make_social_preview.py
```

## If the morning deploy fails

The morning job ("Daily brief") commits the day's brief to `main` first and deploys the site after. So a failed deploy never loses the brief: the page is just late. GitHub sends a notification for the failed run.

1. Open the failed run in the **Actions** tab. If only the **deploy** job is red (the site was built), click **Re-run failed jobs**. It re-runs the deploy alone, with the same upload; nothing is built or committed again. The deploy already tries twice by itself (#146), so this is a third try.
2. Still red, or the **build** job failed: **Actions → Build and deploy site → Run workflow** (branch `main`). This builds the latest `main` (the brief included) and deploys it. It costs nothing, since no AI is used.
3. Check https://havendaily.nl/: the date at the top should be today's.
4. If it keeps failing, look at https://www.githubstatus.com/ (Pages or Actions): when GitHub reports a problem, wait and run step 2 later.

**Never re-run the whole "Daily brief" for a deploy problem.** Today's brief is already on `main`, so its guard stops the run; and if it didn't, it would be a second paid AI run.

## Reference

<details>
<summary><b>Code map</b>: what each file does</summary>

```
haven/render.py           builds the site from brief files
haven/config.py           reads and checks the config files; a mistake stops the run with a clear message
haven/clock.py            "today" and "now" in Amsterdam time (a brief belongs to an Amsterdam date)
haven/env.py              loads API keys from a local .env file (names only in .env.example; never printed)
haven/storage.py          daily files in data/ (items, status, briefs): written once, never rewritten; no article text
haven/fetch.py            polite HTTP for every collector: own user agent, robots.txt, AI opt-outs, delays, one retry (GET; POST with a JSON body for Rijkswaterstaat)
haven/feeds.py            reads the RSS sources into one item shape; headline-only feed text is never read; PIN gap check
haven/pages.py            reads the HTML news lists into the same item shape; K+N: only the Rotterdam paragraph of the weekly update
haven/collect.py          the collect step: every source, 14-day duplicate check, feed read time, article text in memory only
haven/filter.py           relevance filter: rules (older than 48 h, auto-keep, off-topic words), then Claude Haiku 5.5 for the rest; report
haven/places.py           checks the AI's place and tags against the fixed lists; adds coordinates; logs anything not listed
haven/summarise.py        summariser: Claude writes summary, impact, severity, place, tags, strike details; the code checks every answer (Sonnet 5.5 in one batch, 20-min limit, Haiku fallback)
haven/weather.py          weather status: KNMI warnings for Zuid-Holland via MeteoAlarm, highest level for the rest of today; No data on any doubt
haven/rhine.py            Rhine status: Kaub (PEGELONLINE) shown with Normal/Watch/Alert, Lobith (Rijkswaterstaat) stored only; No data on any doubt
haven/guard.py            first step of the daily job: build today's brief or stop (before 06:30 Amsterdam, or brief already there)
haven/publish.py          commits only today's new data/ files to main as github-actions[bot], rebase + one retry
.github/workflows/        daily.yml (the morning job), pages.yml (render + deploy), tests.yml (tests on every PR)
haven/compare.py          Haiku 5.5 vs Sonnet 5.5 on the same kept items, side by side; one model through the batch for the re-run (run by hand; docs/model-comparison.md)
config/sources.toml       every source from SOURCES.md: verdict, URLs, RSS/HTML, language, auto-keep, public `home` page and `why` (Method page)
config/filter.toml        off-topic word lists for the relevance filter (small starter lists, tuned after the first runs)
config/places.toml        the 43 places an item can be pinned to, coordinates taken once from OpenStreetMap (each with its OSM id)
config/tags.toml          the 16 "affects" tags, each with a one-line meaning sent to the AI (place labels count as tags too)
config/rhine.toml         the Kaub thresholds in cm (Alert ≤ 80 or > 640, Watch ≤ 150 or > 460), each with its public source
config/site.toml          the site's own addresses (base URL, LinkedIn, repository) and its social preview image (og:image)
tests/                    pytest tests; tests/test_repo_config.py keeps sources.toml and SOURCES.md in step
templates/                Jinja2 page templates (base, day, archive, method page, shared macros)
static/style.css          the whole design: colour and type tokens, light + dark mode
static/map.js             draws the chart with Leaflet: land, ships, numbered items
static/basemap.js         port land shapes + place names (generated, see below)
static/fonts/             IBM Plex font files + their licence (OFL.txt), self-hosted: no request to Google Fonts
static/vendor/leaflet/    Leaflet 1.9.4, self-hosted
tools/build_basemap.py    builds the basemap from OpenStreetMap (run once)
tools/make_social_preview.py  draws static/social-preview.png, the link preview card
data/basemap/             basemap output as GeoJSON
data/sample/briefs/       four SAMPLE briefs (fake content, clearly marked on every page)
site/                     output, not committed (GitHub Actions will build it)
```

</details>

<details>
<summary><b>Brief format</b>: one JSON file per day</summary>

| Field | Meaning |
|---|---|
| `date` | Day of the brief (Amsterdam date) |
| `built_at` | When the morning job wrote the brief (ISO timestamp with offset, Amsterdam time); shown as "Published HH:MM". The brief goes online straight away |
| `corrections[]` | `{at, note}` for every hand-made fix after publishing, `[]` if none. The page shows "Corrected HH:MM" (latest one) and lists every note under "How this brief was made" |
| `sample` | `true` shows the "Sample data" note |
| `status[]` | Status indicators: `key`, `label`, `icon`, `value` (number, text or `null` = no data), `unit`, `place`, `level` (`green`/`amber`/`red`/`null`), `observed_at`, `source_name`, `source_url`, optional `gauge_max`, `note` |
| `items[]` | `severity` (`high`/`medium`/`low`, or `null` = unrated: the AI failed, headline + link only), `headline`, `url`, `source`, `language`, `published`, `summary`, `impact` (`null` = "Not enough information"), `affects[]`, optional `access: "headline-only"` for paywalled sources, optional `map: {lat, lon, label, side}` to pin the item on the chart, `written_by: {model, api}` (`null` if unrated), `strike` details or `null` |
| `ships` | AIS snapshot, or `null` when it failed: `snapshot_start`, `snapshot_end`, `source_name`, `vessels[]` with `name`, `type` (`container`/`tanker`/`bulk`), `flag`, `lat`, `lon`, `heading`, `status` (`underway`/`moored`/`anchored`), `speed_kn`, `length_m`, `area`, `destination_raw` (as typed on board), `destination` (cleaned, `null` = unknown), optional `news_item` (item number) |
| `build` | `sources_checked`, `items_collected` (new items this morning), `duplicates` (links already seen in the last 14 days), `items_kept` (items in the brief), `summaries` (`batch`/`fallback`), `failures[]` (`source`, `error`), `feeds_read_at` (when the sources were read; the next run's PIN gap check uses it), `ai_usage` (calls and tokens per AI step, for the cost check), optional `ai_unavailable: true` on a reduced brief (shows "The AI step was unavailable this morning") |

The renderer sorts items by severity (unrated last), keeps at most 5, works out "change since yesterday" from the previous brief, builds the "Read in English" link for non-English items and prepares the chart data.

</details>

<details>
<summary><b>Design decisions</b> (short version)</summary>

- **Harbour Light: calm and maritime, like a pilot's chart in daylight** (#102). Fog-white page, deep navy type, white cards with soft corners, a pale-blue sea with fine lines that follow the coast, sand-coloured land drawn flat with roads, railways and storage tanks, deep teal ships, and one set of white buttons that turn harbour blue when pressed. All colours are tokens at the top of `style.css`; `map.js` reads the chart colours from the same tokens, so map and page can never drift apart.
- **The basemap is painted by the browser.** `map.js` draws water, coast lines, land and detail on one canvas each time the map stops moving. The lines in the water cost no data: the browser strokes the coastline very wide in the line colour, then slightly narrower in the water colour, leaving a thin line at exactly that distance from the shore, and repeats this outwards. They are spaced 25, 50, 100… metres apart, whichever stays at least 5 pixels apart at the current zoom. They are decoration, not depths (said on the Method page).
- **The chart is the first screen; the news floats over the sea.** On wide screens the chart fills the first screen and today's items sit in a panel over its western side, with the port status in brief at the bottom of the panel. The basemap reaches far into the North Sea so the panel only ever covers open water, and the chart opens on the whole port to the right of the panel. The full brief and detailed port status follow below. On phones the panel sits under the chart. Water names are in the serif italic, land names in small capitals.
- **News and chart are linked.** Selecting an item (in the panel, the card or "Show on chart") opens the item's summary in the panel and, if the item has a place, flies the chart to where it happens. For the terminal strike it zooms in on the terminal, rings the ships moored there and fades the rest. Clicking a number on the chart highlights the item in the panel. There are also ship-type filters, "at anchor" and "under way" buttons that fly to those ships, and ship names in the table that find the ship. Without JavaScript, everything is still listed as text and the panel entries are links to the full items.
- **Ships as hulls seen from above.** Each ship is a small top-down hull turned to its heading; the deck shows the type (container stacks, a tanker's pipeline, a bulk carrier's hatch covers). Zoomed in, ships are drawn at their real length; zoomed out, a minimum size keeps them visible. Ships under way trail a wake that grows with speed, ships at anchor are hollow, and ships at a terminal named in the news take that item's colour. The shapes live once in `haven/render.py` and are used by both the legend and the chart.
- **One numbering system.** The numbered squares on the chart are the same squares as in the list, so the chart works as the index of the brief.
- **Three typefaces, each with one job.** Manrope for text, headlines and labels; IBM Plex Mono for data only (times, readings, AIS text). Fact vs interpretation stays visible: the planner impact is the only text in IBM Plex Serif, labelled *interpretation*.
- **Fast on ordinary laptops.** The chart repaints only when it stops moving. The lines in the water (the slowest layer) are drawn at one pixel per screen point even on retina screens; the canvas covers the view plus a 10% margin; land gets a cheap offset shadow instead of a blurred one; detail coordinates are converted with a lookup table. No blur or shadow filters on anything that moves.
- **Colour only where it means something:** severity, status, ships and interpretation, plus one harbour blue for what is pressed or selected. Status also uses shapes (octagon, triangle, circle), so it still works for colour-blind readers.
- **Logo:** the letters H and D in maritime signal flags. It looks maritime without any Port of Rotterdam branding.
- **No map service at runtime.** The basemap is a file in the repo and Leaflet is self-hosted. The page never depends on a tile server and stays fast.
- **Fonts served from the site itself.** The font files (Manrope, IBM Plex Mono and Serif) are in `static/fonts/`, so no visitor's IP address goes to Google Fonts. Four small files (80 KB) for the whole site, so they don't hold up the chart on a slow phone.
- **Relative links** so the site works under GitHub Pages' `/<repo>/` address.

</details>

---

*AI-generated summaries: always check the original source.*

Credits: map data © OpenStreetMap contributors (ODbL). [Leaflet](https://leafletjs.com) (BSD-2). Icons: [Lucide](https://lucide.dev) (ISC). Fonts: Manrope, IBM Plex Mono and IBM Plex Serif (SIL Open Font License). Weather warnings by KNMI via MeteoAlarm. Ships: [aisstream.io](https://aisstream.io).
