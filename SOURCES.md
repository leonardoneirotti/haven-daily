# Sources: final v1 list

Tested 31 Oct 2026. Verdicts and reasons: `docs/SPEC.md` §4. Full test evidence (quoted robots.txt and terms lines): `docs/source-tests-2026-10-31.md`.

The code reads the news sources from `config/sources.toml`. Change both files together: the tests fail if names, verdicts or URLs differ.

- **use**: headline + link + own-words AI summary.
- **headline-only**: headline + link, shown like a paywalled item. The article text never goes to an AI (hard rule 12); the headline may go through the AI relevance filter.
- **by written permission**: a headline-only source whose publisher gave written permission for AI summaries is listed under Use, with its conditions (spec §3 rule 12, §11).
- **auto-keep**: skips the AI relevance check (§5.4).

Tested from a desktop, not from GitHub Actions IPs. Some sites may still block the job.

## Use

| Source | URL | Notes |
|---|---|---|
| Port of Rotterdam Authority news & press releases | https://www.portofrotterdam.com/en/news-and-press-releases | HTML list. Auto-keep. `/en/rss.xml` is stale, don't use it. |
| PIN notices to shipping | https://pin.portofrotterdam.com/rss.xml | RSS, full notice text. 40–60/week, noisy: AI check. Feed keeps only ~10 items. |
| Contargo business news | https://www.contargo.net/en/business/business-news | HTML. AI check. |
| ECT news | https://www.ect.nl/en/news-feed | HTML. Auto-keep. `/en/rss.xml` is stale. |
| RTV Rijnmond | https://www.rijnmond.nl/rss/nieuws | **By written permission** (19 Nov 2026, `docs/permissions/2026-11-19-rtv-rijnmond.md`, #107). Its robots.txt blocks ClaudeBot and ~130 other bots and its terms (https://www.rijnmond.nl/aansprakelijkheid) reserve all rights, so without the permission it is headline-only. Summary from the feed's lead paragraph only (no article page opened), at most two sentences (checked in code). **Impact line allowed since 23 Nov 2026** (`docs/permissions/2026-11-23-rtv-rijnmond.md`, #115): labelled as Haven Daily's interpretation, not RTV Rijnmond's, consequences written as possible (checked in code). Withdrawn: delete the `permission` line in `config/sources.toml` and move this row back to Headline-only. AI check. |

## Headline-only

| Source | URL | Notes |
|---|---|---|
| NL Times | https://nltimes.nl/tags/port-rotterdam | Blocks AI crawlers. Use the port tag page (HTML), not the site-wide feed `rssfeed2`, which keeps only ~10 items. **Paused for launch** (#138): HTTP 403 from GitHub Actions every morning; `enabled = false` in `config/sources.toml`. |
| Nieuwsblad Transport | https://www.nt.nl/havens/feed/ · https://www.nt.nl/tag/rotterdam/feed/ | Paywalled, blocks AI crawlers, `ai-train=no`. Ignore the body text in the feed. **Not read or shown while it is Dutch without summary permission (#153).** **Paused for launch** (#138): HTTP 403 from GitHub Actions every morning; `enabled = false` in `config/sources.toml`. |
| PortsEurope | https://www.portseurope.com/category/rotterdam/feed/ | Subscription site, blocks AI crawlers. |
| The Loadstar | https://theloadstar.com/feed/ | Main feed only (robots disallows tag/category pages). Terms allow RSS for links back. |
| Kuehne+Nagel SeaNews | https://mykn.kuehne-nagel.com/news | HTML. The weekly port update only. Terms (https://www.seaexplorer.com/legal-notice, read by the owner 15 Nov 2026): a limited, non-transferable right to use the content as-is only. Headline-only until written permission (#98). |

## Status line

| Source | URL | Notes |
|---|---|---|
| Weather warnings: MeteoAlarm (KNMI's warnings) | https://feeds.meteoalarm.org/api/v1/warnings/feeds-netherlands | No key. Use the Zuid-Holland warning. Terms §5 (read 31 Oct 2026): show "KNMI", time of issue, link to www.meteoalarm.org, their exact disclaimer, original level + hazard. Real-time (≤ 10 min) required for operational use: label "Warnings at 06:45 · not live" until MeteoAlarm answers. https://meteoalarm.org/en/live/page/terms-and-conditions |
| Weather warnings: KNMI (later) | https://developer.dataplatform.knmi.nl/open-data-api | Switch when `KNMI-public-weather-warnings` leaves TEST. Free registered key (`KNMI_API_KEY`). |
| Rhine, Kaub (PEGELONLINE): shown | https://www.pegelonline.wsv.de/webservices/rest-api/v2/stations/KAUB/W/currentmeasurement.json | No key, no robots.txt (404). Latest value + time only. Thresholds are in `config/rhine.toml`, not read from the API: high water from its official values (Marke I/II, read 31 Oct 2026 via `…/KAUB/W.json?includeCharacteristicValues=true`), low water from barge operators' surcharge tables (spec §2.2). Gauge page linked from the status line: https://pegelonline.wsv.de/gast/stammdaten?pegelnr=25700100 |
| Rhine, Lobith (Rijkswaterstaat): stored only | https://ddapi20-waterwebservices.rijkswaterstaat.nl/ONLINEWAARNEMINGENSERVICES/OphalenWaarnemingen | No key, no robots.txt (404). POST, location `lobith.bovenrijn.tolkamer`, measurements (`meting`) of the last 24 h; the newest is stored. Measurements arrive ~3 h late; an empty window answers HTTP 204. |
| Port calls, Rotterdam (IMF PortWatch): shown from the 31 Dec 2026 brief (#207) | https://services9.arcgis.com/weJ1QsnbMYJlCHdG/arcgis/rest/services/Daily_Ports_Data/FeatureServer/0/query | No key, no login. One GET per run: `Daily_Ports_Data` (not `Daily_Trade_Data`, which no longer exists although PortWatch's FAQ still names it), port `port1114`, the last 35 days, four fields (date, port calls, cargo, tankers). robots.txt answers HTTP 403 = no rules (RFC 9309). Updated once a week, Tuesdays 9 AM ET, so the week shown is 5–11 days old: its dates are always shown. Terms (read 11 Dec 2026): IMF copyright and usage, the dataset's licence: statistical data may be published with attribution and unaltered; commercial redistribution needs the IMF's permission (copyright@imf.org); no IMF logo, no suggested endorsement. Credit, PortWatch's recommended wording: "Sources: Kpler; UN Global Platform; IMF PortWatch (portwatch.imf.org)." Adapter: `haven/portwatch.py`. |

## Dropped

| Source | Reason |
|---|---|
| Google News RSS | robots.txt disallows `/rss/`; feed terms: personal feed reader, non-commercial use only. |
| NOS | Terms art. 6.1 forbid automated access by bots without permission; art. 7 limits RSS to private personal use. |
| DutchNews.nl | robots.txt disallows `/feed/`. |
| Lloyd's List | robots.txt disallows `/rss/`. |
| RWG | Terms: no use without prior written permission. |
| JOC | No Rotterdam items. |
| APM Terminals Maasvlakte II | Private API only. |
| TradeWinds | No official feed; blocks AI crawlers. |
| Tradlinx | Korean only. |
| Port Performance | No public API or licence. |

## Version 2 (ship map)

| Source | Notes |
|---|---|
| aisstream.io | Free AIS WebSocket, bounding box, API key via GitHub sign-in. Beta, 1–3 min lag. **Allowed 29 Nov 2026** (written reply, `docs/permissions/2026-11-29-aisstream.md`): one ~10-minute connection each morning, Rotterdam area, non-commercial, credit + link, no ship ids. Adapter: `haven/ais.py` (#156). **Shuts down 31 Dec 2026** (#207): read for briefs up to 30 Dec (`ships_ended = 2026-12-31` in `config/site.toml`); from the 31 Dec brief on, IMF PortWatch's weekly port calls take the Ships slots (status line above). |
| searoute (Python package) | Estimated sea routes for visualisation, not navigation. |
