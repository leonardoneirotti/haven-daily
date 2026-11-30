"""Every script and stylesheet a page loads is versioned by its content (owner, 30 Nov 2026, #178).

GitHub Pages serves every file with `Cache-Control: max-age=600`, and the files kept their names, so for
up to 10 minutes after a deploy a browser could combine a new page with an old map.js, pins.js or
style.css (or the reverse): the owner's preview showed no ships that way. Now each one carries
`?v=<the first 10 hex of its SHA-256>`, so a changed file is a new address. The files map-loader.js adds
later (basemap.js, map.js) and the worker map.js starts (water.js) get theirs from the loader's
`data-versions`; the preload of basemap.js asks for the same address the loader will.
"""

import hashlib
import json
import re
from pathlib import Path

import pytest
from bs4 import BeautifulSoup

from haven import render

ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "static"
MAP_JS = (STATIC / "map.js").read_text(encoding="utf-8")
LOADER = (STATIC / "map-loader.js").read_text(encoding="utf-8")


def version(name):
    return hashlib.sha256((STATIC / name).read_bytes()).hexdigest()[:10]


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    out = tmp_path_factory.mktemp("site")
    render.render_site(ROOT / "data" / "sample" / "briefs", out)
    return out


def static_refs(html):
    soup = BeautifulSoup(html, "html.parser")
    refs = [t["src"] for t in soup.find_all("script", src=True)]
    refs += [t["href"] for t in soup.find_all("link", href=True) if "static/" in t["href"]]
    return [r for r in refs if "static/" in r and not r.endswith((".png", ".svg", ".ico", ".webmanifest"))]


@pytest.mark.parametrize("page", ["index.html", "days/2026-10-29.html", "archive.html", "about.html"])
def test_every_static_script_and_stylesheet_carries_its_content_version(site, page):
    refs = static_refs((site / page).read_text(encoding="utf-8"))
    assert refs
    for ref in refs:
        name = ref.split("static/", 1)[1].split("?", 1)[0]
        assert ref.endswith(f"?v={version(name)}"), ref


def test_the_loader_passes_the_versions_of_what_it_adds(site):
    soup = BeautifulSoup((site / "index.html").read_text(encoding="utf-8"), "html.parser")
    loader = next(t for t in soup.find_all("script", src=True) if "map-loader.js" in t["src"])
    versions = json.loads(loader["data-versions"])
    assert versions == {"basemap.js": version("basemap.js"), "map.js": version("map.js"), "water.js": version("water.js")}


def test_the_basemap_preload_asks_for_the_address_the_loader_requests(site):
    soup = BeautifulSoup((site / "index.html").read_text(encoding="utf-8"), "html.parser")
    preload = soup.find("link", rel="preload")
    assert preload["href"].endswith(f"static/basemap.js?v={version('basemap.js')}")


def test_the_loader_and_map_js_add_the_version_to_what_they_load():
    assert "data-versions" in LOADER or "dataset.versions" in LOADER
    assert re.search(r'script\.src = folder \+ name \+ v\(name\);', LOADER)
    assert "window.HAVEN_VERSIONS" in LOADER
    assert re.search(r'new Worker\(folder \+ "water\.js" \+ ', MAP_JS)


def test_the_spec_records_the_versions():
    spec = (ROOT / "docs" / "SPEC.md").read_text(encoding="utf-8")
    assert "**Versioned static files** *(#178" in spec
