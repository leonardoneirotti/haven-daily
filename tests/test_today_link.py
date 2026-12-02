"""Links to today get past stale caches (#203, owner 2 Dec 2026).

After #202 deployed, an archive day's "Go to today" still showed the 09:29 version of the 2 Dec brief for a
few minutes, even after Ctrl+F5: GitHub Pages keeps each page in its CDN for up to 10 minutes, and a browser
reload doesn't refresh the CDN's copy. So every link to today (the logo, "Today" in the menu, "Archived. Go
to today") carries the latest brief's version: `index.html?v=<version>`, from its date, build time,
correction times and item links. A new or rebuilt brief gives every link a new address that no cache server
has stored. GitHub Pages ignores the query.
"""

import copy
import json
import re
from pathlib import Path

from bs4 import BeautifulSoup

from haven import render
from test_render_real import make_brief, news, render_days

ROOT = Path(__file__).resolve().parent.parent


def today_links(soup):
    # Relative on most pages; from the site root on the 404 page ("/index.html").
    return [a for a in soup.find_all("a", href=True) if re.match(r"(\.\./|/)?index\.html", a["href"])]


def test_every_link_to_today_carries_the_latest_briefs_version(tmp_path):
    older = make_brief("2026-12-01", items=[news("medium")])
    latest = make_brief("2026-12-02", items=[news("high")])
    render_days(tmp_path, older, latest)
    version = render.today_version(json.loads(json.dumps(latest)))
    assert re.fullmatch(r"[0-9a-f]{10}", version)
    site = tmp_path / "site"
    for page in ("index.html", "archive.html", "about.html", "days/2026-12-01.html", "days/2026-12-02.html", "404.html"):
        soup = BeautifulSoup((site / page).read_text(encoding="utf-8"), "html.parser")
        links = today_links(soup)
        assert links, page
        for link in links:
            assert link["href"].endswith(f"index.html?v={version}"), (page, link["href"])
    go_to_today = BeautifulSoup((site / "days" / "2026-12-01.html").read_text(encoding="utf-8"), "html.parser")
    assert any(a.get_text(strip=True) == "Archived. Go to today" for a in today_links(go_to_today))


def test_the_version_changes_when_the_latest_brief_is_rebuilt_or_corrected():
    brief = make_brief("2026-12-02", items=[news("high")])
    before = render.today_version(brief)
    rebuilt = copy.deepcopy(brief)
    rebuilt["items"].append(news("low", url="https://example.com/carried"))
    corrected = copy.deepcopy(brief)
    corrected["corrections"] = [{"at": "2026-12-02T11:01:07+01:00", "note": "Rebuilt."}]
    assert len({before, render.today_version(rebuilt), render.today_version(corrected)}) == 3
    assert render.today_version(copy.deepcopy(brief)) == before                      # stable otherwise
