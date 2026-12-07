// Info boxes and full screen, before and after (issue #220).
//
//   python -m haven.render --briefs data/sample/briefs --out <dir> --preview-ships     (once per version)
//   node tools/check_info_boxes.mjs <before dir> <after dir> [--json <file>]
//
// Opens Today of each built site in a headless browser (Edge here, Chrome on a GitHub runner:
// HAVEN_BROWSER, HAVEN_BROWSER_ARGS) at laptop 1440 x 900, laptop 1280 x 800 and phone 390 x 844, with
// the chart as it opens and in full screen, and with real mouse clicks (touch taps on the phone):
//   - clicks every ship it can see at the opening view and measures its popup;
//   - clicks every number and measures its card (the phone's bottom card);
//   - in full screen, counts the ships off the chart or not whole at the opening view, and the empty
//     bands past the sheet (chart with no basemap).
// A box is "cut" when part of it is outside the chart, "covered" when part of it is under the news
// panel, a bar, a button or the legend. Prints a Markdown table (for the speed run's summary). Changes
// nothing; the server listens on 127.0.0.1 and the pages load nothing from other sites (hard rule 14).

import http from "node:http";
import fs from "node:fs";
import path from "node:path";
import os from "node:os";
import { spawn } from "node:child_process";

const BROWSER = process.env.HAVEN_BROWSER ||
  (process.platform === "win32" ? "C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe" : "google-chrome");
const BROWSER_ARGS = (process.env.HAVEN_BROWSER_ARGS || "").split(" ").filter(Boolean);
const WebSocketImpl = globalThis.WebSocket ?? (await import("ws")).default;
const TYPES = { ".html": "text/html", ".css": "text/css", ".js": "text/javascript", ".svg": "image/svg+xml",
  ".json": "application/json", ".txt": "text/plain", ".woff2": "font/woff2", ".png": "image/png" };
const SHEET = [51.74, 3.40, 52.16, 4.62]; // south, west, north, east (spec §8.1)
const DEVICES = {
  "laptop 1440": { width: 1440, height: 900, dpr: 1, mobile: false },
  "laptop 1280": { width: 1280, height: 800, dpr: 1, mobile: false },
  "phone 390": { width: 390, height: 844, dpr: 2, mobile: true },
};
const sleep = (ms) => new Promise((ok) => setTimeout(ok, ms));

const args = process.argv.slice(2);
const jsonAt = args.indexOf("--json");
const jsonFile = jsonAt >= 0 ? args.splice(jsonAt, 2)[1] : null;
const sites = args.slice(0, 2).map((d) => path.resolve(d));
if (sites.length !== 2 || !sites.every((d) => fs.existsSync(path.join(d, "index.html")))) {
  console.error("usage: node tools/check_info_boxes.mjs <before dir> <after dir> [--json <file>]");
  process.exit(2);
}

// ---------- Both sites, side by side: /before/... and /after/... ----------
const server = http.createServer((req, res) => {
  const [, which, ...rest] = decodeURIComponent(new URL(req.url, "http://x").pathname).split("/");
  const root = { before: sites[0], after: sites[1] }[which];
  const file = root && path.join(root, ...rest);
  if (!file || !file.startsWith(root) || !fs.existsSync(file) || fs.statSync(file).isDirectory()) { res.writeHead(404).end(); return; }
  res.writeHead(200, { "Content-Type": TYPES[path.extname(file)] ?? "application/octet-stream" }).end(fs.readFileSync(file));
});
await new Promise((ok) => server.listen(0, "127.0.0.1", ok));
const base = `http://127.0.0.1:${server.address().port}/`;

// ---------- The browser and a tiny CDP client ----------
const profileDir = fs.mkdtempSync(path.join(os.tmpdir(), "boxes-browser-"));
const browser = spawn(BROWSER, ["--headless=new", "--remote-debugging-port=0", `--user-data-dir=${profileDir}`,
  "--no-first-run", "--no-default-browser-check", ...BROWSER_ARGS, "about:blank"], { stdio: ["ignore", "ignore", "pipe"] });
process.on("exit", () => browser.kill());
const wsUrl = await new Promise((ok, fail) => {
  let text = "";
  browser.stderr.on("data", (d) => { text += d; const m = text.match(/DevTools listening on (ws:\/\/\S+)/); if (m) ok(m[1]); });
  setTimeout(() => fail(new Error("the browser did not start")), 30000);
});
const ws = new WebSocketImpl(wsUrl);
await new Promise((ok) => ws.addEventListener("open", ok));
let nextId = 1;
const pending = new Map();
const pauses = new Map(); // sessionId -> waiting for Debugger.paused
const pageErrors = new Map(); // sessionId -> the page's uncaught script errors
ws.addEventListener("message", (event) => {
  const msg = JSON.parse(event.data);
  if (msg.method === "Runtime.exceptionThrown" && msg.sessionId) {
    const d = msg.params.exceptionDetails, where = d.url ? ` (${d.url.split("/").pop()}:${d.lineNumber + 1})` : "";
    if (!pageErrors.has(msg.sessionId)) pageErrors.set(msg.sessionId, []);
    pageErrors.get(msg.sessionId).push(((d.exception && d.exception.description) || d.text).split(/\r?\n/)[0] + where);
  }
  if (msg.method === "Debugger.paused" && pauses.has(msg.sessionId)) pauses.get(msg.sessionId)(msg.params.callFrames);
  if (msg.id && pending.has(msg.id)) {
    const { ok, fail } = pending.get(msg.id);
    pending.delete(msg.id);
    msg.error ? fail(new Error(JSON.stringify(msg.error))) : ok(msg.result);
  }
});
// A call the page doesn't answer within CALL_LIMIT_MS stops the check and says where the page's script
// was (#220): the page is paused and its stack printed. No stack means no script was running: the
// browser itself was stuck (on the owner's 8 GB laptop: short of memory), not the page's code.
const CALL_LIMIT_MS = 15000;
async function whereHung(sessionId) {
  if (!sessionId) return "the browser (no page)";
  const frames = await new Promise((ok) => {
    pauses.set(sessionId, ok);
    setTimeout(() => ok(null), 5000);
    ws.send(JSON.stringify({ id: nextId++, method: "Debugger.pause", sessionId }));
  });
  pauses.delete(sessionId);
  if (!frames || !frames.length) return "no script running (the page did not pause: the browser itself was stuck)";
  return frames.slice(0, 12).map((f) => `${f.functionName || "(anonymous)"} (${(f.url || "").split("/").pop()}:${f.location.lineNumber + 1})`).join(" < ");
}
function send(method, params = {}, sessionId) {
  const id = nextId++;
  ws.send(JSON.stringify({ id, method, params, ...(sessionId ? { sessionId } : {}) }));
  return new Promise((ok, fail) => {
    const timer = setTimeout(async () => {
      pending.delete(id);
      const what = method + (params.expression ? ` (${params.expression.replace(/\s+/g, " ").slice(0, 80)}…)` : "");
      fail(new Error(`${what}: no answer in ${CALL_LIMIT_MS / 1000} s. The page was at: ${await whereHung(sessionId)}`));
    }, CALL_LIMIT_MS);
    pending.set(id, { ok: (r) => { clearTimeout(timer); ok(r); }, fail: (e) => { clearTimeout(timer); fail(e); } });
  });
}

// The page's Leaflet map as window.__map, to find the ships on the chart. Reads only.
const MAP_HOOK = `Object.defineProperty(window, "L", { configurable: true, get() { return this.__L; }, set(v) { this.__L = v;
  const init = v.Map.prototype.initialize;
  v.Map.prototype.initialize = function () { window.__map = this; return init.apply(this, arguments); }; } });`;

// What is drawn over the chart (the panel when it floats over it), and the chart's visible box.
const GEOMETRY = `(() => {
  const c = document.getElementById("port-map").getBoundingClientRect();
  const vis = { l: Math.max(c.left, 0), t: Math.max(c.top, 0), r: Math.min(c.right, innerWidth), b: Math.min(c.bottom, innerHeight) };
  const box = (e) => { const r = e.getBoundingClientRect(); return { l: r.left, t: r.top, r: r.right, b: r.bottom }; };
  const shown = (e) => e && e.offsetParent !== null && !e.hidden && getComputedStyle(e).visibility !== "hidden" && e.getBoundingClientRect().width > 0;
  const frame = document.querySelector(".chart-frame"), over = [];
  const full = !!document.fullscreenElement || frame.classList.contains("is-expanded");
  const panel = document.querySelector(".panel");
  if (!full && panel && getComputedStyle(panel).position === "absolute" && shown(panel)) over.push(["panel", box(panel)]);
  for (const sel of [".chart-filter", ".chart-focus", ".chart-close", ".chart-legend", ".leaflet-control"]) {
    frame.querySelectorAll(sel).forEach((e) => {
      if (!shown(e)) return;
      const b = box(e); // only what is over the chart
      // A Leaflet control by its own name (zoom buttons, attribution, scale bar, "whole port", full screen).
      const name = sel === ".leaflet-control" ? "." + ([...e.classList].find((k) => k !== "leaflet-control" && k !== "leaflet-bar") || "leaflet-control") : sel;
      if (b.r > c.left && b.l < c.right && b.b > c.top && b.t < c.bottom) over.push([name, b]);
    });
  }
  return { vis, over };
})()`;
function measure(b, geo) {
  const cut = Math.max(0, geo.vis.l - b.l) + Math.max(0, geo.vis.t - b.t) + Math.max(0, b.r - geo.vis.r) + Math.max(0, b.b - geo.vis.b);
  const covered = geo.over.filter(([, o]) => Math.min(b.r, o.r) - Math.max(b.l, o.l) > 1 && Math.min(b.b, o.b) - Math.max(b.t, o.t) > 1)
    .map(([name]) => name);
  return { cut: cut > 1, covered: covered.length > 0, cutPx: Math.round(cut), under: covered };
}

async function open(which, device, mode) {
  const d = DEVICES[device];
  const { targetId } = await send("Target.createTarget", { url: "about:blank" });
  const { sessionId } = await send("Target.attachToTarget", { targetId, flatten: true });
  const s = (m, a) => send(m, a, sessionId);
  const ev = async (expression) => {
    const r = await s("Runtime.evaluate", { expression, returnByValue: true, awaitPromise: true });
    if (r.exceptionDetails) throw new Error(JSON.stringify(r.exceptionDetails).slice(0, 300));
    return r.result.value;
  };
  await s("Page.enable");
  await s("Runtime.enable");
  await s("Debugger.enable"); // to say where the page is if it stops answering (whereHung)
  await s("Emulation.setFocusEmulationEnabled", { enabled: true });
  await s("Emulation.setDeviceMetricsOverride", { width: d.width, height: d.height, deviceScaleFactor: d.dpr, mobile: d.mobile,
    screenWidth: d.width, screenHeight: d.height });
  if (d.mobile) await s("Emulation.setTouchEmulationEnabled", { enabled: true, maxTouchPoints: 5 });
  await s("Page.addScriptToEvaluateOnNewDocument", { source: MAP_HOOK });
  await s("Page.navigate", { url: `${base}${which}/index.html` });
  for (let i = 0; i < 200; i++) {
    if (await ev(`!!window.__map && !!document.getElementById("port-map") && !!document.getElementById("port-map").style.getPropertyValue("--px-per-m")`)) break;
    await sleep(100);
  }
  await sleep(1500);
  const click = async (x, y) => {
    if (d.mobile) {
      await s("Input.dispatchTouchEvent", { type: "touchStart", touchPoints: [{ x, y }] });
      await sleep(40);
      await s("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] });
    } else {
      await s("Input.dispatchMouseEvent", { type: "mouseMoved", x, y });
      await s("Input.dispatchMouseEvent", { type: "mousePressed", x, y, button: "left", clickCount: 1 });
      await s("Input.dispatchMouseEvent", { type: "mouseReleased", x, y, button: "left", clickCount: 1 });
    }
  };
  // A phone shows the chart in its Map view (#179); a visitor scrolls the chart into view.
  if (d.mobile) await ev(`(() => { const t = document.querySelector('.view-tab[data-view="map"]'); if (t && t.offsetParent) t.click(); return 1; })()`);
  await ev(`(() => { document.getElementById("chart").scrollIntoView({ block: "start" }); return 1; })()`);
  await sleep(500);
  if (mode === "full screen") {
    const b = await ev(`(() => { const r = document.querySelector(".chart-fullscreen").getBoundingClientRect(); return { x: r.left + r.width / 2, y: r.top + r.height / 2 }; })()`);
    await click(Math.round(b.x), Math.round(b.y));
    await sleep(1500);
  }
  // Where the page is: in full screen or not, the chart's size, the zoom and the smallest zoom.
  const state = await ev(`(() => { const f = document.querySelector(".chart-frame"), m = document.getElementById("port-map");
    return { full: !!document.fullscreenElement, expanded: f.classList.contains("is-expanded"), w: m.clientWidth, h: m.clientHeight,
      zoom: +__map.getZoom().toFixed(2), min: +__map.getMinZoom().toFixed(2) }; })()`);
  return { s, ev, click, state, errors: () => pageErrors.get(sessionId) || [], close: () => send("Target.closeTarget", { targetId }) };
}

// The ships at the opening view: where they are, whether a click reaches them, how close to the edge.
const SHIPS = `(() => {
  const c = document.getElementById("port-map").getBoundingClientRect(), out = [];
  __map.eachLayer((l) => {
    if (!(l instanceof L.CircleMarker) || !l.getPopup || !l.getPopup()) return;
    const p = __map.latLngToContainerPoint(l.getLatLng()), x = c.left + p.x, y = c.top + p.y;
    const top = x >= 0 && y >= 0 && x < innerWidth && y < innerHeight ? document.elementFromPoint(x, y) : null;
    out.push({ x: Math.round(x), y: Math.round(y), half: l.getRadius(), edge: Math.min(p.x, p.y, c.width - p.x, c.height - p.y),
      clickable: !!top && top.tagName === "CANVAS" && !!top.closest(".leaflet-ships-pane") });
  });
  return out; })()`;
const SHEET_ON_SCREEN = `(() => { const a = __map.latLngToContainerPoint([${SHEET[2]}, ${SHEET[1]}]), b = __map.latLngToContainerPoint([${SHEET[0]}, ${SHEET[3]}]);
  const size = __map.getSize(); return Math.round(Math.max(0, a.y) + Math.max(0, size.y - b.y)); })()`;

async function check(which, device, mode) {
  console.error(`${which}, ${device}, ${mode}: opening`); // progress, to the log only
  const tab = await open(which, device, mode);
  console.error(`  page: ${JSON.stringify(tab.state)}`); // in full screen or not, size, zoom, smallest zoom
  const fullNow = tab.state.full || tab.state.expanded;
  const home = await tab.ev(`({ c: __map.getCenter(), z: __map.getZoom() })`);
  const reset = `(() => { __map.closePopup(); __map.setView([${home.c.lat}, ${home.c.lng}], ${home.z}, { animate: false }); return 1; })()`;
  const result = { which, device, mode, zoom: +home.z.toFixed(2), tapped: 0, noBox: 0, ships: 0, shipsCut: 0, shipsCovered: 0, numbers: 0, cardsCut: 0,
    cardsCovered: 0, cardsNotOpened: 0, shipsNotWhole: 0, shipsOff: 0, emptyBandsPx: 0, problems: [],
    minZoom: tab.state.min, full: fullNow, errors: [] };
  const ships = await tab.ev(SHIPS);
  result.shipsNotWhole = ships.filter((x) => x.edge >= 0 && x.edge < x.half).length;
  result.shipsOff = ships.filter((x) => x.edge < 0).length;
  result.emptyBandsPx = await tab.ev(SHEET_ON_SCREEN);
  const panelRight = (await tab.ev(GEOMETRY)).over.filter(([n]) => n === "panel").map(([, b]) => b.r)[0] ?? -1;
  for (const ship of ships) {
    if (!ship.clickable || ship.edge < 0 || ship.x <= panelRight) continue;
    await tab.ev(reset);
    await sleep(200);
    await tab.click(ship.x, ship.y);
    await sleep(700);
    const pop = await tab.ev(`(() => { const p = document.querySelector(".leaflet-popup:not(.chart-card)"); if (!p) return null;
      const w = p.querySelector(".leaflet-popup-content-wrapper").getBoundingClientRect();
      return { l: w.left, t: w.top, r: w.right, b: w.bottom }; })()`);
    result.tapped++;
    if (!pop) { result.noBox++; continue; }
    result.ships++;
    const m = measure(pop, await tab.ev(GEOMETRY));
    if (m.cut) result.shipsCut++;
    if (m.covered) result.shipsCovered++;
    if (m.cut || m.covered) result.problems.push(`ship at ${ship.x},${ship.y}: ${m.cut ? `cut ${m.cutPx} px` : ""} ${m.under.join(", ")}`.trim());
  }
  console.error(`  ${result.ships} ship popups measured; now the numbers`);
  const ranks = await tab.ev(`[...document.querySelectorAll('.leaflet-marker-pane [data-action="show-item"]')].map((b) => b.dataset.rank)`);
  for (const rank of ranks) {
    await tab.ev(reset);
    await sleep(400);
    const at = await tab.ev(`(() => { const b = document.querySelector('.leaflet-marker-pane [data-action="show-item"][data-rank="${rank}"]');
      if (!b) return null; const r = b.getBoundingClientRect(), x = r.left + r.width / 2, y = r.top + r.height / 2;
      const top = document.elementFromPoint(x, y); return { x: Math.round(x), y: Math.round(y), reachable: !!top && !!top.closest('[data-rank="${rank}"]') }; })()`);
    if (!at || !at.reachable) { result.cardsNotOpened++; result.problems.push(`number ${rank}: can't be clicked`); continue; }
    await tab.click(at.x, at.y);
    await sleep(2500);
    const card = await tab.ev(`(() => { const p = document.querySelector(".leaflet-popup.chart-card .leaflet-popup-content-wrapper") || document.querySelector(".chart-sheet:not([hidden])");
      if (!p) return null; const r = p.getBoundingClientRect(); return { l: r.left, t: r.top, r: r.right, b: r.bottom }; })()`);
    result.numbers++;
    if (!card) { result.cardsNotOpened++; result.problems.push(`number ${rank}: no card`); continue; }
    const m = measure(card, await tab.ev(GEOMETRY));
    if (m.cut) result.cardsCut++;
    if (m.covered) result.cardsCovered++;
    if (m.cut || m.covered) result.problems.push(`card ${rank}: ${m.cut ? `cut ${m.cutPx} px` : ""} ${m.under.join(", ")}`.trim());
  }
  result.errors = tab.errors(); // a script error on the page is a problem whatever the counts say
  for (const error of result.errors) result.problems.push(`page error: ${error}`);
  if (result.errors.length) console.error(`  page errors: ${result.errors.join(" | ")}`);
  await tab.close();
  return result;
}

// HAVEN_BOXES_ONLY="phone 390/full screen" (device/mode): one case, when looking into one.
const only = (process.env.HAVEN_BOXES_ONLY || "").split("/");
process.on("unhandledRejection", (error) => { console.error(String(error && error.message || error)); process.exit(1); });
const results = [];
for (const device of Object.keys(DEVICES).filter((x) => !only[0] || x === only[0])) {
  for (const mode of ["as it opens", "full screen"].filter((x) => !only[1] || x === only[1])) {
    for (const which of ["before", "after"]) results.push(await check(which, device, mode));
  }
}

const rows = [
  ["Ships clicked", (r) => r.tapped],
  ["… no box opened", (r) => r.noBox],
  ["Ship popups measured", (r) => r.ships],
  ["… cut by the chart's edge", (r) => r.shipsCut],
  ["… under the panel, a bar or a button", (r) => r.shipsCovered],
  ["Numbers clicked", (r) => r.numbers],
  ["… card cut", (r) => r.cardsCut],
  ["… card under the panel, a bar or a button", (r) => r.cardsCovered],
  ["… no card (number can't be clicked)", (r) => r.cardsNotOpened],
  ["Ships not whole at the opening view", (r) => r.shipsNotWhole],
  ["Ships off the chart at the opening view", (r) => r.shipsOff],
  ["Empty bands past the sheet (px)", (r) => r.emptyBandsPx],
  ["Opening zoom", (r) => r.zoom],
  ["Smallest zoom", (r) => r.minZoom],
  ["In full screen (or expanded)", (r) => (r.full ? "yes" : "no")],
  ["Script errors on the page", (r) => r.errors.length],
];
const lines = ["### Info boxes and full screen (#220): main → this branch", ""];
for (const device of Object.keys(DEVICES).filter((x) => !only[0] || x === only[0])) {
  for (const mode of ["as it opens", "full screen"].filter((x) => !only[1] || x === only[1])) {
    const [before, after] = ["before", "after"].map((w) => results.find((r) => r.which === w && r.device === device && r.mode === mode));
    lines.push(`**${device}, ${mode}**`, "", "| | main | branch |", "|---|---|---|");
    for (const [label, get] of rows) lines.push(`| ${label} | ${get(before)} | ${get(after)} |`);
    if (after.problems.length) lines.push("", "Branch: " + after.problems.join("; "));
    if (before.errors.length) lines.push("", "Main: " + before.errors.map((e) => `page error: ${e}`).join("; "));
    lines.push("");
  }
}
console.log(lines.join("\n"));
if (jsonFile) fs.writeFileSync(jsonFile, JSON.stringify(results, null, 1));
ws.close();
browser.kill();
server.close();
process.exit(0);
