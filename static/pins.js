/* Haven Daily: where a numbered marker sits on the chart (#85), who takes a swipe (#111), and the
   card a clicked number opens (#134). Pure: no Leaflet and no page access, so tests/test_pins_geometry.py
   and tests/test_map_upgrades.py can run it in Node. map.js measures the markers and uses these to
   place, merge and nudge them, and to fill the pin card. */
(function (root) {
  "use strict";

  // A marker's box. The first item's number is centred on its place; the rest of the marker runs
  // to the right of it, or (side "left") its labels run to the left of the numbers; rows run down.
  // size: w, h = the whole marker; half = half a number square; lead = width of the numbers in front.
  function boxAt(point, size, side, rows) {
    var left = side === "left" ? point.x - size.half - (size.w - size.lead) : point.x - size.half;
    var top = rows ? point.y - size.half : point.y - size.h / 2;
    return { left: left, right: left + size.w, top: top, bottom: top + size.h };
  }

  // Two boxes closer than `gap` pixels count as overlapping.
  function overlaps(a, b, gap) {
    return a.left < b.right + gap && b.left < a.right + gap && a.top < b.bottom + gap && b.top < a.bottom + gap;
  }

  // Two single markers that would overlap (#148): sides that keep them apart, or null, and then
  // map.js merges them. First the sides they prefer (the ones they had: a number keeps its side),
  // then the outer sides (the western pin's label to the left, the eastern pin's to the right),
  // then the rest. A choice must leave `gap` px between the two, keep both inside the chart's free
  // area (`margin` px from its left and right edges, as map.js places markers) and clear every box
  // in `others`. a, b: the two places on screen; sizeA, sizeB: their marker sizes (see boxAt);
  // preferred: [side of a, side of b]. Returns [side of a, side of b].
  function separateSides(a, b, sizeA, sizeB, preferred, chart, gap, margin, others) {
    var outer = a.x <= b.x ? ["left", "right"] : ["right", "left"];
    var tries = [preferred, outer, ["right", "right"], ["left", "left"], ["left", "right"], ["right", "left"]];
    var left = chart.left + margin, right = chart.right - margin, seen = {};
    for (var i = 0; i < tries.length; i++) {
      var sides = tries[i], key = sides.join(",");
      if (seen[key]) continue;
      seen[key] = true;
      var boxA = boxAt(a, sizeA, sides[0], false), boxB = boxAt(b, sizeB, sides[1], false);
      var fits = [boxA, boxB].every(function (box) { return box.left >= left && box.right <= right; });
      var clear = (others || []).every(function (box) {
        return !overlaps(boxA, box, margin) && !overlaps(boxB, box, margin);
      });
      if (fits && clear && !overlaps(boxA, boxB, gap)) return [sides[0], sides[1]];
    }
    return null;
  }

  // The chart's movement to a selected item (#150): one ease-in-out curve over the whole movement
  // (zoom and position together), gentle at both ends. t and the result run from 0 to 1.
  function glideEase(t) {
    t = Math.max(0, Math.min(1, t));
    return t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
  }

  // How long that movement takes, in ms: longer for a longer way (`pixels` on screen at the start
  // zoom) or more zoom levels, between 450 ms and 900 ms (Leaflet's flyTo took 900 ms for any way).
  function glideDuration(pixels, zoomLevels) {
    return Math.round(Math.max(450, Math.min(900, 450 + 0.25 * pixels + 120 * Math.abs(zoomLevels))));
  }

  // How big a ship is drawn, against its full size (owner, review of PR #176): 0.75 at the opening view
  // (and if zoomed out past it), growing in a straight line to 1 two zoom levels in, then 1. The
  // numbers stay clearly the most visible thing on the opening view, on a laptop and on a phone.
  function shipScale(zoom, openingZoom) {
    return Math.min(1, 0.75 + 0.125 * Math.max(0, zoom - openingZoom));
  }

  // A place on the chart's free area (edges included; left = right edge of the panel). Its marker
  // is shown with its whole number: nudgeInside moves it inward when it sticks out. The home view
  // uses this to decide which of the day's pins are on screen (owner, PR #91).
  function onChart(point, chart) {
    return point.x >= chart.left && point.x <= chart.right && point.y >= chart.top && point.y <= chart.bottom;
  }

  // A marker whose place is on the chart but whose box sticks out of it (a place at the chart's
  // edge, such as 5 East Anchorage on a phone) moves inward just enough to keep `margin` pixels
  // from the edge, so no number is cut. A place off the chart, or under the panel, is left alone:
  // its marker is not pulled into view. chart = the free area (left = right edge of the panel).
  function nudgeInside(box, point, chart, margin) {
    if (!onChart(point, chart)) return { x: 0, y: 0 };
    var left = chart.left + margin, right = chart.right - margin, top = chart.top + margin, bottom = chart.bottom - margin;
    return {
      x: box.left < left ? left - box.left : box.right > right ? right - box.right : 0,
      y: box.top < top ? top - box.top : box.bottom > bottom ? bottom - box.bottom : 0,
    };
  }

  // Who takes a one-finger swipe that starts on the chart (#111): "map", "page", or null while it
  // is too short to tell (under `threshold` pixels both ways). A mostly vertical swipe goes to the
  // page whenever the chart can't move that way, so the page never gets stuck on the chart; any
  // other swipe moves the chart (one-finger drag, P1). room: how many pixels the chart can still
  // move to show more of the north and of the south. A finger moving down shows more of the north.
  function swipeTaker(dx, dy, room, threshold) {
    if (Math.abs(dx) < threshold && Math.abs(dy) < threshold) return null;
    if (Math.abs(dy) <= Math.abs(dx)) return "map";
    return (dy > 0 ? room.north : room.south) > 1 ? "map" : "page";
  }

  // The pin card (#134): what opens next to a number clicked on the chart. `item` is one of the
  // page's map callouts (haven/render.py map_payload): title (always English, #153), credit (a
  // Dutch item's source), severity, summary or note, url, translate_url. Everything is escaped;
  // a link that isn't there (no url) is left out. Pure text in, HTML out, so it runs in Node too.
  function escapeText(text) {
    return String(text).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  // `nav` (a phone's bottom card, #179 PR 4): { prev, next } ranks, or null at either end. With it the
  // card ends with "‹ Prev", "Open item" and "Next ›" instead of the "Full item" link.
  function cardHtml(item, rank, nav) {
    var sev = escapeText(item.severity), links = [];
    if (item.url) links.push('<a class="btn" href="' + escapeText(item.url) + '">Read original ↗</a>');
    if (item.translate_url) links.push('<a class="btn" href="' + escapeText(item.translate_url) + '">Read in English ↗</a>');
    if (!nav) links.push('<a class="btn" href="#item-' + rank + '">Full item ↓</a>');
    var steps = "";
    if (nav) {
      var step = function (to, words) {
        return '<button type="button" class="btn" data-action="card-step"' + (to ? ' data-rank="' + escapeText(to) + '"' : " disabled") +
          ">" + words + "</button>";
      };
      steps = '<p class="chart-card-nav">' + step(nav.prev, "‹ Prev") +
        '<a class="btn" href="#item-' + rank + '" data-action="open-item" data-rank="' + rank + '">Open item</a>' +
        step(nav.next, "Next ›") + "</p>";
    }
    var text = item.summary
      ? '<p class="chart-card-summary">' + escapeText(item.summary) + "</p>"
      : item.note ? '<p class="chart-card-summary is-empty">' + escapeText(item.note) + "</p>" : "";
    var credit = item.credit ? '<p class="chart-card-credit">' + escapeText(item.credit) + "</p>" : "";
    return '<div class="chart-card-body" role="dialog" aria-labelledby="chart-card-title" tabindex="-1">' +
      '<p class="chart-card-top"><span class="num num-' + sev + '">' + rank + '</span><span class="sev sev-' + sev + '">' +
      sev + '</span><button type="button" class="btn chart-card-close" data-action="close-card" aria-label="Close" title="Close">' +
      '<svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" ' +
      'aria-hidden="true"><path d="M18 6 6 18"/><path d="m6 6 12 12"/></svg></button></p>' +
      '<h3 class="chart-card-title" id="chart-card-title">' + escapeText(item.title) + "</h3>" +
      credit + text + '<p class="chart-card-links">' + links.join("") + "</p>" + steps + "</div>";
  }

  // Ships (their boxes) that would sit under a news number, or come closer to one than `gap` px
  // (#156): the indices of `boxes` to fade. A number never moves for a ship.
  function coveredBoxes(boxes, numbers, gap) {
    var hidden = [];
    boxes.forEach(function (b, i) {
      for (var n = 0; n < numbers.length; n++) {
        var a = numbers[n];
        if (b.left < a.right + gap && a.left < b.right + gap && b.top < a.bottom + gap && a.top < b.bottom + gap) {
          hidden.push(i);
          return;
        }
      }
    });
    return hidden;
  }

  // A number under a bar over the chart (#220: Anchorage 5 East's number sat under the ship filter
  // bar, so it couldn't be clicked) moves down just below it, `margin` pixels clear. Like nudgeInside,
  // only for a place on the chart. box: the marker's box after nudgeInside; bars: their boxes on the
  // chart. Returns how far down to move it (0 when it is clear).
  function clearOfBars(box, point, chart, bars, margin) {
    if (!onChart(point, chart)) return 0;
    var dy = 0;
    (bars || []).slice().sort(function (a, b) { return a.top - b.top; }).forEach(function (bar) {
      var moved = { left: box.left, right: box.right, top: box.top + dy, bottom: box.bottom + dy };
      if (overlaps(moved, bar, margin)) dy = bar.bottom + margin - box.top;
    });
    return dy;
  }

  // Where an info box (a ship's popup or an item's card) opens next to the ship or number it is about
  // (#220, owner 6 Dec 2026). Above, centred, stays the default whenever it fits; else below, right of
  // it, left of it: the first that fits. Along its side the box slides to stay inside the room and clear
  // of the obstacles, but its tip always points at the anchor, TIP_INSET px or more from its corners.
  // The chart never moves for it (before, Leaflet moved the chart, which can't move past the sheet's edge).
  //   anchor: {x, y} on the chart; size: {w, h} of the box; gap: px from the anchor to the box (tip
  //   included); room: the free area {left, top, right, bottom} (right of the panel); obstacles: boxes
  //   drawn over the chart (bars, buttons, legend); margin: px kept from the room's edges and obstacles.
  //   minor (optional): what a box may cover when nothing else has room (the attribution, the scale bar):
  //   first every side clear of obstacles and minor alike, then every side clear of the obstacles only.
  // Returns {side, left, top, tip, fits, overMinor}: the box's top-left corner and the tip's place along
  // its edge (x for above and below, y for right and left); overMinor when it covers a minor one. If no
  // side fits, the side with the most room, kept inside the room as far as it goes, and fits: false (an
  // item's card then scrolls inside itself).
  var TIP_INSET = 16;
  var BOX_SIDES = ["above", "below", "right", "left"];
  function placeBox(anchor, size, gap, room, obstacles, margin, minor) {
    obstacles = obstacles || [];
    minor = minor || [];
    var found = firstSideThatFits(anchor, size, gap, room, obstacles.concat(minor), margin);
    if (found) return found;
    found = minor.length ? firstSideThatFits(anchor, size, gap, room, obstacles, margin) : null;
    if (found) {
      found.overMinor = true;
      return found;
    }
    return mostRoom(anchor, size, gap, room, margin);
  }
  // The first side, in BOX_SIDES' order, where the box fits inside the room and clear of the obstacles.
  function firstSideThatFits(anchor, size, gap, room, obstacles, margin) {
    var minX = room.left + margin, maxX = room.right - margin - size.w;
    var minY = room.top + margin, maxY = room.bottom - margin - size.h;
    var clearOf = function (box) {
      return (obstacles || []).every(function (o) {
        return box.right + margin <= o.left || o.right + margin <= box.left ||
          box.bottom + margin <= o.top || o.bottom + margin <= box.top;
      });
    };
    for (var i = 0; i < BOX_SIDES.length; i++) {
      var side = BOX_SIDES[i], across = side === "above" || side === "below";
      var fixed = Math.round(side === "above" ? anchor.y - gap - size.h : side === "below" ? anchor.y + gap :
        side === "right" ? anchor.x + gap : anchor.x - gap - size.w);
      if (across ? fixed < minY || fixed > maxY : fixed < minX || fixed > maxX) continue;
      var at = across ? anchor.x : anchor.y, length = across ? size.w : size.h;
      var lo = Math.max(across ? minX : minY, at - length + TIP_INSET);
      var hi = Math.min(across ? maxX : maxY, at - TIP_INSET);
      if (lo > hi) continue;
      var centred = at - length / 2, tries = [centred];
      (obstacles || []).forEach(function (o) {
        if (across) tries.push(o.left - margin - size.w, o.right + margin);
        else tries.push(o.top - margin - size.h, o.bottom + margin);
      });
      tries = tries.map(function (v) { return Math.round(Math.min(Math.max(v, lo), hi)); })
        .sort(function (a, b) { return Math.abs(a - centred) - Math.abs(b - centred); });
      for (var j = 0; j < tries.length; j++) {
        var v = tries[j];
        var box = across ? { left: v, top: fixed, right: v + size.w, bottom: fixed + size.h } :
          { left: fixed, top: v, right: fixed + size.w, bottom: v + size.h };
        if (clearOf(box)) return { side: side, left: box.left, top: box.top, tip: at - v, fits: true, overMinor: false };
      }
    }
    return null;
  }
  // Nothing fits: the side with the most room for the box, inside the room as far as it goes.
  function mostRoom(anchor, size, gap, room, margin) {
    var minX = room.left + margin, maxX = room.right - margin - size.w;
    var minY = room.top + margin, maxY = room.bottom - margin - size.h;
    var space = {
      above: (anchor.y - gap - room.top) / size.h, below: (room.bottom - anchor.y - gap) / size.h,
      right: (room.right - anchor.x - gap) / size.w, left: (anchor.x - gap - room.left) / size.w,
    };
    var most = BOX_SIDES.reduce(function (a, b) { return space[b] > space[a] ? b : a; });
    var wide = most === "above" || most === "below";
    var left = wide ? anchor.x - size.w / 2 : most === "right" ? anchor.x + gap : anchor.x - gap - size.w;
    var top = !wide ? anchor.y - size.h / 2 : most === "below" ? anchor.y + gap : anchor.y - gap - size.h;
    left = Math.round(Math.max(minX, Math.min(left, maxX)));
    top = Math.round(Math.max(minY, Math.min(top, maxY)));
    var along = wide ? anchor.x - left : anchor.y - top, edge = wide ? size.w : size.h;
    return { side: most, left: left, top: top, tip: Math.max(TIP_INSET, Math.min(along, edge - TIP_INSET)), fits: false,
      overMinor: false };
  }

  // A ship's popup on the chart (#185): only what the snapshot knows. An empty field is left out (no
  // "null", no "Unknown"); with no readable destination there is no destination line.
  function shipPopupHtml(ship) {
    var known = function (value) { return value !== null && value !== undefined && value !== ""; };
    var status = (ship.status_label || "") +
      (ship.status === "underway" && typeof ship.speed_kn === "number" ? ", " + ship.speed_kn + " kn" : "");
    var facts = [ship.type_label, typeof ship.length_m === "number" && ship.length_m > 0 ? ship.length_m + " m" : null,
      ship.flag_name].filter(known);
    var place = ship.place_label || ship.area;
    var html = '<p class="pop-name">' + escapeText(ship.name || "Unnamed ship") + "</p>" +
      (facts.length ? '<p class="pop-type">' + facts.map(escapeText).join(" · ") + "</p>" : "") +
      '<dl class="pop-facts">' +
      (status ? "<div><dt>Status</dt><dd>" + escapeText(status) + "</dd></div>" : "") +
      (known(place) ? "<div><dt>Area</dt><dd>" + escapeText(place) + "</dd></div>" : "") +
      (known(ship.destination) ? "<div><dt>Destination</dt><dd>" + escapeText(ship.destination) +
        (known(ship.destination_raw) ? ' <span class="ais-text">AIS: ' + escapeText(ship.destination_raw) + "</span>" : "") +
        "</dd></div>" : "") +
      "</dl>";
    if (ship.news_item) {
      html += '<button type="button" class="btn pop-news sev-' + escapeText(ship.news_severity) + '" data-action="show-item" data-rank="' +
        escapeText(ship.news_item) + '">At the terminal in item ' + escapeText(ship.news_item) + "</button>";
    }
    return html;
  }

  root.HavenPins = { boxAt: boxAt, shipPopupHtml: shipPopupHtml, overlaps: overlaps, separateSides: separateSides, glideEase: glideEase,
    coveredBoxes: coveredBoxes,
    glideDuration: glideDuration, onChart: onChart, shipScale: shipScale,
    nudgeInside: nudgeInside, swipeTaker: swipeTaker, clearOfBars: clearOfBars, placeBox: placeBox,
    cardHtml: cardHtml };
})(typeof window !== "undefined" ? window : globalThis);
