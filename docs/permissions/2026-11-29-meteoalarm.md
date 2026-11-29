# MeteoAlarm: the disclaimer may sit under a "Details" toggle (29 Nov 2026)

**Status: allowed.** This answers the owner's question about a more compact weather dial (#173, #174): may MeteoAlarm's disclaimer sit under a clearly labelled "Details" toggle, while the credit, the time of issue and the link to meteoalarm.org stay visible? It adds to the permission of 23 November 2026 (`docs/permissions/2026-11-23-meteoalarm.md`); every condition there still holds.

- **From:** the MeteoAlarm Team (no individual name given)
- **Date:** 29 November 2026
- **In reply to:** the owner's email about the dial's layout
- Email address left out on purpose: this repo is public.

## Their reply

> Your proposed layout sounds perfectly fine. Having the disclaimer accessible through a clearly labelled "Details" toggle, while keeping the credit, issue time and link to Meteoalarm.org permanently visible, is a reasonable approach.

## How the layout meets it

| What the reply says | On the weather dial (every day page) |
|---|---|
| The credit, permanently visible | "KNMI via MeteoAlarm" (linked to www.meteoalarm.org), and KNMI's own level, e.g. "KNMI: Code yellow · Wind → Watch" |
| The issue time, permanently visible | "Issued 05:12" (Amsterdam time), whenever KNMI gives one (a day with no warnings has no issue time) |
| The link to meteoalarm.org, permanently visible | "Latest warnings on meteoalarm.org" in the short line "Morning snapshot, not live · Not a MeteoAlarm or KNMI service · Latest warnings on meteoalarm.org ↗" |
| The disclaimer through a clearly labelled "Details" toggle | MeteoAlarm's disclaimer, verbatim, inside `<details>` with the label "Details" (a native toggle: works without JavaScript) |

How it works keeps the full text, the disclaimer included. Tests: `tests/test_compact_weather_and_corrections.py`, `tests/test_meteoalarm_permission.py`.

## Follow-up

*(none)*
