# aisstream.io: a short daily connection for the Rotterdam area is allowed (29 Nov 2026)

**Status: allowed, on the owner's conditions below (#156).** This answers the owner's question to aisstream.io: may Haven Daily, a non-commercial portfolio project, open one short connection each morning for the Rotterdam area and show the result as a morning ship snapshot on its public pages, with credit and a link back?

- **From:** The AISstream Team (no individual name given)
- **Date:** 29 November 2026
- **How:** a message through the contact form on the aisstream.io website, answered the same day (not a GitHub issue)
- **In reply to:** the owner's message about Haven Daily
- Email address left out on purpose: this repo is public.

## Their reply

> Hi Leonardo,
>
> Thank you so much for reaching out and for taking the time to explain your project! It's wonderful to hear about Haven Daily, and congratulations on the launch!
>
> We're always happy to see our AIS data being used in interesting projects, especially independent student initiatives like yours. Your proposed use sounds perfectly reasonable. A short daily connection focused on the Rotterdam area for a non-commercial project is absolutely in the spirit of what we hope people will use AISstream for.
>
> We also really appreciate your thoughtfulness in asking us beforehand, as well as your intention to credit AISstream.io and link back to our service.
>
> Thank you for making good use of our free API, and best of luck with Haven Daily! We hope the launch goes wonderfully.
>
> Kind regards,
> The AISstream Team

## Our conditions (owner, 29 Nov 2026)

| Condition | How Haven Daily keeps it |
|---|---|
| **One connection of about 10 minutes each morning** | `haven/ais.py` listens `LISTEN_SECONDS = 600` once per morning run, in the summary batch's wait; the connection check (`ais-check.yml`) is run by hand only |
| **The Rotterdam area only** | the subscription's one bounding box is the chart sheet (`SHEET_BBOX`, 51.74–52.16 N, 3.40–4.62 E) |
| **Non-commercial** | a personal portfolio project: no ads, no payments, no data sold or passed on |
| **Credit and a link** | the Ships dial credits "aisstream.io" and links to https://aisstream.io |
| **No ship ids shown or stored** | the MMSI is used only in memory, to join a ship's position and its static data; no MMSI, IMO number or call sign is in the brief, the data files, the page or the run log (tested) |
| **Stop if they object** | if aisstream.io objects, the `ships` switch goes off and the adapter is no longer called; past briefs keep their snapshot only if aisstream agrees |

Only seagoing cargo ships and tankers are kept (AIS types 70–89, at least 12 m wide or 140 m long, which leaves out inland tankers and barges; with no width sent, 140 m long or 5 m deep), so no small private craft. Tests: `tests/test_ais.py`.

## Follow-up

*(none)*
