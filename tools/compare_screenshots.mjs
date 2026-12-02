// Laptop screenshots of main ("before") and this branch ("after"), with main shot twice
// ("before-again": the rendering noise, so a stray anti-aliased pixel is not read as a layout change),
// plus phone pictures of the branch for the pull request (#179, owner 1 Dec 2026: in GitHub Actions,
// not on the 8 GB laptop). tools/compare_screenshots.py compares the pictures.
//
//   node tools/compare_screenshots.mjs <sites dir> <out dir>
//
// <sites dir> holds before/, after/, before-ships/, after-ships/ (python -m haven.render output; the
// -ships ones with --preview-ships). The pages are served from 127.0.0.1 by this script; the browser
// is HAVEN_BROWSER (google-chrome in Actions), with HAVEN_BROWSER_ARGS such as --no-sandbox.
import fs from "node:fs";
import http from "node:http";
import os from "node:os";
import path from "node:path";
import { spawn } from "node:child_process";

const [sitesArg, outArg] = process.argv.slice(2);
if (!sitesArg || !outArg) {
  console.error("usage: node tools/compare_screenshots.mjs <sites dir> <out dir>");
  process.exit(2);
}
const SITES = path.resolve(sitesArg);
const OUT = path.resolve(outArg);
const BROWSER = process.env.HAVEN_BROWSER || "C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe";
const BROWSER_ARGS = (process.env.HAVEN_BROWSER_ARGS || "").split(" ").filter(Boolean);
const WebSocketImpl = globalThis.WebSocket ?? (await import("ws")).default;
const LAPTOP_SIZES = [[1440, 900], [1280, 800], [1024, 768]];
const SETTLE_MS = 5000; // the chart, the water worker and the ships have drawn by then
const sleep = (ms) => new Promise((ok) => setTimeout(ok, ms));

// --- a static server for the four sites ------------------------------------------------------------
const TYPES = {
  ".html": "text/html; charset=utf-8", ".js": "text/javascript", ".css": "text/css", ".json": "application/json",
  ".png": "image/png", ".svg": "image/svg+xml", ".woff2": "font/woff2", ".xml": "application/xml",
  ".txt": "text/plain", ".ico": "image/x-icon", ".webmanifest": "application/manifest+json",
};
const server = http.createServer((req, res) => {
  let file = path.join(SITES, decodeURIComponent(new URL(req.url, "http://localhost").pathname));
  if (!file.startsWith(SITES)) {
    res.writeHead(403).end();
    return;
  }
  if (fs.existsSync(file) && fs.statSync(file).isDirectory()) file = path.join(file, "index.html");
  fs.readFile(file, (err, data) => {
    if (err) {
      res.writeHead(404).end();
      return;
    }
    res.writeHead(200, { "Content-Type": TYPES[path.extname(file)] || "application/octet-stream" }).end(data);
  });
});
await new Promise((ok) => server.listen(0, "127.0.0.1", ok));
const BASE = `http://127.0.0.1:${server.address().port}`;

// --- the browser, over the DevTools protocol ---------------------------------------------------------
const profile = fs.mkdtempSync(path.join(os.tmpdir(), "shots-"));
const browser = spawn(BROWSER, ["--headless=new", "--remote-debugging-port=0", `--user-data-dir=${profile}`,
  "--no-first-run", "--hide-scrollbars", ...BROWSER_ARGS, "about:blank"], { stdio: ["ignore", "ignore", "pipe"] });
const wsUrl = await new Promise((ok, fail) => {
  let text = "";
  browser.stderr.on("data", (d) => {
    text += d;
    const m = text.match(/DevTools listening on (ws:\/\/\S+)/);
    if (m) ok(m[1]);
  });
  setTimeout(() => fail(new Error("the browser did not start")), 30000);
});
const ws = new WebSocketImpl(wsUrl);
await new Promise((ok) => ws.addEventListener("open", ok));
let nextId = 1;
const pending = new Map();
const listeners = new Set();
ws.addEventListener("message", (event) => {
  const m = JSON.parse(event.data);
  if (m.id && pending.has(m.id)) {
    pending.get(m.id)(m.result || m.error);
    pending.delete(m.id);
  } else {
    for (const listen of listeners) listen(m);
  }
});
const send = (method, params = {}, sessionId) => new Promise((ok) => {
  const id = nextId++;
  pending.set(id, ok);
  ws.send(JSON.stringify({ id, method, params, ...(sessionId ? { sessionId } : {}) }));
});

async function openTab(width, height, mobile) {
  const { targetId } = await send("Target.createTarget", { url: "about:blank" });
  const { sessionId } = await send("Target.attachToTarget", { targetId, flatten: true });
  const s = (method, params) => send(method, params, sessionId);
  const errors = [];
  const listen = (m) => {
    if (m.sessionId === sessionId && m.method === "Runtime.exceptionThrown") {
      errors.push((m.params.exceptionDetails.exception?.description || m.params.exceptionDetails.text || "").slice(0, 160));
    }
  };
  listeners.add(listen);
  await s("Page.enable");
  await s("Runtime.enable");
  await s("Emulation.setDeviceMetricsOverride", { width, height, deviceScaleFactor: mobile ? 2 : 1, mobile });
  if (mobile) await s("Emulation.setTouchEmulationEnabled", { enabled: true, maxTouchPoints: 5 });
  const ev = async (expression) =>
    (await s("Runtime.evaluate", { expression, returnByValue: true, awaitPromise: true })).result?.value;
  const go = async (url, wait = SETTLE_MS) => {
    await s("Page.navigate", { url });
    await sleep(wait);
  };
  const shot = async (file, full) => {
    let clip;
    if (full) {
      const size = await ev("({ w: document.documentElement.clientWidth, h: document.documentElement.scrollHeight })");
      clip = { x: 0, y: 0, width: size.w, height: size.h, scale: 1 };
    }
    const r = await s("Page.captureScreenshot", { format: "png", captureBeyondViewport: !!full, ...(clip ? { clip } : {}) });
    fs.mkdirSync(path.dirname(file), { recursive: true });
    fs.writeFileSync(file, Buffer.from(r.data, "base64"));
  };
  const close = async () => {
    listeners.delete(listen);
    await send("Target.closeTarget", { targetId });
  };
  return { s, ev, go, shot, close, errors };
}

const report = [];
const slug = (page) => page.replace(/\.html$/, "").replace(/\W+/g, "-");

// --- 1. laptop: before, before-again, after; every page at every width -------------------------------
const days = fs.readdirSync(path.join(SITES, "before", "days")).filter((f) => f.endsWith(".html")).sort();
const SETS = [
  { name: "sample", suffix: "", pages: ["index.html", `days/${days[0]}`, "archive.html", "about.html"] },
  { name: "ships", suffix: "-ships", pages: ["index.html"] },
];
for (const set of SETS) {
  for (const [width, height] of LAPTOP_SIZES) {
    for (const page of set.pages) {
      for (const run of ["before", "before-again", "after"]) {
        const site = (run === "after" ? "after" : "before") + set.suffix;
        const tab = await openTab(width, height, false);
        await tab.go(`${BASE}/${site}/${page}`);
        await tab.shot(path.join(OUT, "laptop", set.name, String(width), slug(page), `${run}.png`), true);
        if (tab.errors.length) report.push(`- ${run} ${set.name} ${width} ${page}: script error: ${tab.errors.join(" | ")}`);
        await tab.close();
      }
    }
  }
}
console.log(`Laptop: ${SETS.reduce((n, s) => n + s.pages.length, 0) * LAPTOP_SIZES.length} pages, each shot three times ` +
  "(main, main again, this branch).\n");

// --- 2. phone pictures of the branch, 390 × 844 -------------------------------------------------------
const phone = await openTab(390, 844, true);
const P = (name) => path.join(OUT, "phone", name + ".png");
await phone.go(`${BASE}/after-ships/index.html`);
await phone.shot(P("1-news-first-screen"));
report.push("- chips: " + await phone.ev(`(() => { const u = document.querySelector(".status-chips");
  if (!u || !u.offsetParent) return "not shown";
  return [...u.querySelectorAll(".status-chip")].map((a) => { const b = a.getBoundingClientRect();
    return a.textContent.replace(/\\s+/g, " ").trim() + " (" + Math.round(b.width) + "×" + Math.round(b.height) + ")"; }).join(" · ") +
    "; the panel's status list shown: " + !!document.querySelector(".panel-status").offsetParent; })()`));
await phone.ev(`document.querySelector('.status-chip[href="#dial-weather"]').click(), 1`);
await sleep(1200);
await phone.shot(P("2-weather-dial"));
report.push("- weather chip: " + await phone.ev(`(() => { const d = document.getElementById("dial-weather").getBoundingClientRect();
  const link = [...document.querySelectorAll("#dial-weather a")].find((a) => /meteoalarm/i.test(a.href));
  return "address " + location.hash + ", dial " + Math.round(d.width) + " px wide at " + Math.round(d.top) + " px, MeteoAlarm link visible " + !!(link && link.offsetParent); })()`));
await phone.ev(`document.querySelector('.status-chip[href="#dial-ships"]').click(), 1`);
await sleep(1200);
await phone.shot(P("3-ships-dial-folded"));
const folded = await phone.ev(`(() => { const t = document.querySelector(".dial-places-toggle"); if (!t) return null;
  return { expanded: t.getAttribute("aria-expanded"), text: t.textContent.trim(), height: Math.round(document.getElementById("dial-ships").getBoundingClientRect().height) }; })()`);
await phone.ev(`(() => { const t = document.querySelector(".dial-places-toggle"); t && t.click(); return 1; })()`);
await sleep(600);
await phone.shot(P("4-ships-dial-open"));
const opened = await phone.ev(`(() => { const t = document.querySelector(".dial-places-toggle"); if (!t) return null;
  return { expanded: t.getAttribute("aria-expanded"), height: Math.round(document.getElementById("dial-ships").getBoundingClientRect().height) }; })()`);
report.push(folded ? `- ships dial: "${folded.text}", folded ${folded.expanded === "false"} (${folded.height} px), after a tap open ${opened.expanded === "true"} (${opened.height} px)` : "- ships dial: no place list");
// Folded cards (#179 PR 3): the one item list, a tap opens one, "Show on chart" goes to the Map view.
await phone.go(`${BASE}/after-ships/index.html`);
report.push("- cards: " + await phone.ev(`(() => { const cards = [...document.querySelectorAll(".items > .item")];
  const list = document.querySelector(".panel-items");
  return cards.length + " cards, " + cards.filter((c) => c.classList.contains("is-folded")).length + " folded, heights " +
    cards.map((c) => Math.round(c.getBoundingClientRect().height)).join("/") + " px; toggles " +
    [...document.querySelectorAll(".item-toggle")].map((t) => t.getAttribute("aria-expanded")).join("/") +
    "; the panel's list shown " + !!(list && list.offsetParent) + "; toggle on the number's row " +
    cards.every((c) => { const n = c.querySelector(".item-top .num"), t = c.querySelector(".item-toggle");
      return !t || !n || Math.abs(t.getBoundingClientRect().top + t.offsetHeight / 2 - (n.getBoundingClientRect().top + n.offsetHeight / 2)) < 24; }); })()`));
report.push("- still-in-effect: " + await phone.ev(`(() => { const s = document.querySelector("section.still");
  if (!s) return "no section"; const items = document.querySelector("ol.items");
  return s.querySelectorAll("li").length + " entry/entries, below the cards " + (!items || items.getBoundingClientRect().bottom <= s.getBoundingClientRect().top) +
    ", shown " + !!s.offsetParent + ", numbered " + !!s.querySelector(".num"); })()`));
await phone.ev(`(() => { const top = document.querySelector(".status-chips").getBoundingClientRect().top + scrollY - 70; scrollTo(0, top); return 1; })()`);
await sleep(500);
await phone.shot(P("6-cards-folded"));
await phone.ev(`(() => { const t = document.querySelector(".items > .item .item-title"); (t.querySelector("a") || t).click(); return 1; })()`);
await sleep(600);
report.push("- tap on the first title: " + await phone.ev(`(() => { const c = document.querySelector(".items > .item");
  return "card open " + !c.classList.contains("is-folded") + ", height " + Math.round(c.getBoundingClientRect().height) + " px, still on the page " + (location.pathname.endsWith("index.html") || location.pathname.endsWith("/")); })()`));
await phone.ev(`document.querySelector(".items > .item").scrollIntoView(), 1`);
await sleep(400);
await phone.shot(P("7-card-open"));
const chartButton = await phone.ev(`(() => { const b = document.querySelector('.items > .item:not(.is-folded) [data-action="show-item"]'); if (!b) return false; b.click(); return true; })()`);
await sleep(3000);
report.push("- Show on chart: " + (chartButton ? await phone.ev(`"Map view " + document.documentElement.classList.contains("view-map") + ", address " + location.hash`) : "no chart button on the first card"));
await phone.shot(P("8-show-on-chart"));
await phone.go(`${BASE}/after-ships/index.html#item-3`);
report.push("- link to #item-3: " + await phone.ev(`(() => { const c = document.getElementById("item-3"); return c ? "card 3 open " + !c.classList.contains("is-folded") + ", card 1 folded " + document.getElementById("item-1").classList.contains("is-folded") : "no item 3"; })()`));
// A tap on the top row of a folded card (#179 PR 4): the card opens and the page stays where it is.
await phone.go(`${BASE}/after-ships/index.html`);
await phone.ev(`(() => { document.querySelector(".items").scrollIntoView(); scrollBy(0, -80); return 1; })()`);
await sleep(500);
const before = await phone.ev("Math.round(scrollY)");
await phone.ev(`document.querySelector(".items > .item.is-folded .item-meta").click(), 1`);
await sleep(1500);
report.push("- tap on the top row of a folded card: card open " + await phone.ev(`!document.querySelector(".items > .item").classList.contains("is-folded")`) +
  ", the page moved " + Math.abs((await phone.ev("Math.round(scrollY)")) - before) + " px");
await phone.go(`${BASE}/after-ships/index.html#map`);
await phone.shot(P("5-map-view"));
// The bottom item card (#179 PR 4): number 1 tapped on the chart, then Next ›, then Open item.
const sheetFacts = `(() => { const s = document.querySelector(".chart-sheet"); if (!s || s.hidden) return "not shown";
  const m = document.getElementById("port-map").getBoundingClientRect(), r = s.getBoundingClientRect();
  const rank = s.querySelector(".num").textContent, num = document.querySelector('#port-map .callout-item[data-rank="' + rank + '"]');
  const n = num && num.getBoundingClientRect(), z = document.querySelector(".leaflet-control-zoom").getBoundingClientRect();
  return "item " + rank + ", " + Math.round(r.height) + " px tall, inside the chart " + (r.top >= m.top - 1 && r.bottom <= m.bottom + 1) +
    ", its number above it " + (n ? Math.round(n.bottom) <= Math.round(r.top) : "not drawn") + ", zoom buttons above it " + (z.bottom <= r.top + 1) +
    ", a popup too " + !!document.querySelector(".leaflet-popup"); })()`;
await phone.ev(`(() => { const b = document.querySelector('#port-map .callout-item[data-rank="1"]'); if (b) b.click(); return !!b; })()`);
await sleep(3500);
report.push("- bottom-card, number 1 tapped: " + await phone.ev(sheetFacts));
await phone.shot(P("6-bottom-card"));
await phone.ev(`(() => { const b = [...document.querySelectorAll('.chart-sheet [data-action="card-step"]')].find((x) => x.textContent.includes("Next")); if (b) b.click(); return !!b; })()`);
await sleep(3500);
report.push("- bottom-card after Next (card-step): " + await phone.ev(sheetFacts));
await phone.shot(P("7-bottom-card-next"));
await phone.ev(`(() => { const a = document.querySelector('.chart-sheet [data-action="open-item"]'); if (a) a.click(); return !!a; })()`);
await sleep(1500);
report.push("- Open item (open-item): " + await phone.ev(`(() => { const id = location.hash.slice(1), c = id && document.getElementById(id);
  return "News view " + document.documentElement.classList.contains("view-news") + ", address " + location.hash + ", that card open " + !!(c && !c.classList.contains("is-folded")); })()`));
await phone.shot(P("8-open-item"));
report.push("- page height on a phone: " + await phone.go(`${BASE}/after-ships/index.html`).then(() => phone.ev("document.documentElement.scrollHeight")) + " px");
// How it works and the archive (#179 PR 5).
await phone.go(`${BASE}/after/about.html`, 2500);
await phone.shot(P("9-how-it-works-folded"));
const howFacts = `(() => { const s = [...document.querySelectorAll(".prose > section")];
  return s.length + " sections, " + s.filter((x) => x.classList.contains("is-folded")).length + " folded, the first open " + !s[0].classList.contains("is-folded") +
    ", contents shown " + !!document.querySelector(".contents").offsetParent + ", page " + document.documentElement.scrollHeight + " px"; })()`;
report.push("- how-it-works-folded: " + await phone.ev(howFacts));
await phone.ev(`document.querySelectorAll(".prose > section")[2].querySelector("h2").click(), 1`);
await sleep(400);
report.push("- a tap on the third heading: open " + await phone.ev(`!document.querySelectorAll(".prose > section")[2].classList.contains("is-folded")`));
await phone.go(`${BASE}/after/about.html#thresholds`, 2500);
report.push("- a link to #thresholds: that section open " + await phone.ev(`!document.getElementById("thresholds").closest("section").classList.contains("is-folded")`) +
  ", its heading at " + await phone.ev(`Math.round(document.getElementById("thresholds").getBoundingClientRect().top)`) + " px");
await phone.go(`${BASE}/after/archive.html`, 2500);
await phone.shot(P("10-archive-phone"));
report.push("- archive-phone: first row " + await phone.ev(`Math.round(document.querySelector(".day-row").getBoundingClientRect().height)`) +
  " px, page " + await phone.ev("document.documentElement.scrollHeight") + " px");
if (phone.errors.length) report.push(`- phone: script errors: ${phone.errors.join(" | ")}`);
await phone.close();

// A phone without JavaScript: no chips, the place list open (the template's defaults).
const plain = await openTab(390, 844, true);
await plain.s("Emulation.setScriptExecutionDisabled", { value: true });
await plain.go(`${BASE}/after-ships/index.html`, 2500);
await plain.s("Emulation.setScriptExecutionDisabled", { value: false });
report.push("- phone without JavaScript: chips shown " + await plain.ev(`!!document.querySelector(".status-chips").offsetParent`) +
  ", the panel's status list shown " + await plain.ev(`!!document.querySelector(".panel-status").offsetParent`) +
  ", place list shown " + await plain.ev(`(() => { const l = document.querySelector(".dial-places"); return !!l && !!l.offsetParent; })()`));
await plain.close();

console.log("Phone, 390 × 844 (this branch, the sample day with the ship layer):\n");
console.log(report.join("\n"));
ws.close();
browser.kill();
server.close();
process.exit(0);
