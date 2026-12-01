/* Haven Daily: shared by every page. Loaded in <head>.

   1. Marks the page as having JavaScript, so controls that need it (class "needs-js") are
      shown only when they will work.
   2. The header bar (#102): visible when the page loads; slides away while you scroll down, and
      comes back when you scroll up, move the cursor to the top of the screen (not over the chart,
      #111), or tab into it.
      The same on a phone (touch scrolling) and a laptop. Nothing is stored: no cookies, no
      browser storage. Without JavaScript the bar simply scrolls away with the page (style.css). */
document.documentElement.classList.add("js");

document.addEventListener("DOMContentLoaded", function () {
  var bar = document.querySelector(".topbar");
  if (!bar) return;

  var NEAR_TOP = 48;  // px from the top of the window: the cursor there brings the bar back
  var MIN_MOVE = 6;   // px of scrolling before the bar reacts, so a jittery scroll doesn't flicker
  var height = bar.offsetHeight;
  var last = window.scrollY;
  var hidden = false;

  function hide(yes) {
    if (yes === hidden) return;
    hidden = yes;
    bar.classList.toggle("is-hidden", yes);
  }

  window.addEventListener("scroll", function () {
    var y = window.scrollY;
    bar.classList.toggle("is-stuck", y > 0);
    if (y <= height) {
      hide(false);                                         // at the top of the page: always shown
    } else if (y > last + MIN_MOVE) {
      hide(!bar.contains(document.activeElement));         // going down, unless you are in the bar
    } else if (y < last - MIN_MOVE) {
      hide(false);                                         // going up
    } else {
      return;                                              // a small move: wait for more
    }
    last = y;
  }, { passive: true });

  // Not while the cursor is over the chart: there the top of the window is the chart's own top
  // edge, with the ship filter (owner, 21 Nov 2026, #111).
  document.addEventListener("mousemove", function (event) {
    if (hidden && event.clientY <= NEAR_TOP && !(event.target.closest && event.target.closest(".chart"))) hide(false);
  }, { passive: true });

  bar.addEventListener("focusin", function () { hide(false); });

  window.addEventListener("resize", function () { height = bar.offsetHeight; }, { passive: true });
});

/* 3. A phone's News | Map switch (#179, option A). On a phone (40 rem or narrower) the day page shows
   either the news or the chart. The view lives in the address only (#map), never in browser storage
   (hard rule 14); without JavaScript the two links just jump down the page. A news item asked for on
   the chart (its title, "Show on chart") switches to the Map view first; map.js then flies there. */
(function () {
  var phone = window.matchMedia && window.matchMedia("(max-width: 40rem)");
  var root = document.documentElement;
  var view = location.hash === "#map" ? "map" : "news";

  // In the Map view the map fills the screen down to the bottom (#180 review): CSS takes the header
  // bar and this measure (everything between the bar and the map: the date and the switch) off 100svh.
  function measureHead() {
    if (!root.classList.contains("view-map")) return;
    var map = document.querySelector(".stage .chart-map"), chart = document.querySelector(".stage .chart");
    if (!map || !chart) return;
    // --topbar-h in pixels, as CSS uses it: the chart's scroll-margin-top is set to it (style.css).
    var barHeight = parseFloat(getComputedStyle(chart).scrollMarginTop) || 0;
    var above = map.getBoundingClientRect().top + window.scrollY - barHeight;
    root.style.setProperty("--view-head-h", Math.max(0, Math.round(above)) + "px");
  }

  function show(next, remember) {
    view = next;
    var onPhone = !!(phone && phone.matches);
    root.classList.toggle("view-map", onPhone && view === "map");
    root.classList.toggle("view-news", onPhone && view !== "map");
    var tabs = document.querySelectorAll(".view-tab");
    for (var i = 0; i < tabs.length; i++) {
      if (tabs[i].getAttribute("data-view") === view) tabs[i].setAttribute("aria-current", "true");
      else tabs[i].removeAttribute("aria-current");
    }
    if (remember) {
      try {
        history.replaceState(null, "", view === "map" ? "#map" : location.pathname + location.search);
      } catch (e) {
        // Some embedded viewers don't allow it; the switch still works.
      }
    }
    measureHead();
    window.dispatchEvent(new Event("resize")); // Leaflet measures the chart again
  }

  show(view, false); // in <head>: the right view from the first paint
  // The Ships dial's list of places (#179 PR 2): folded on a phone, open everywhere else. Without
  // JavaScript it stays open and its button hidden (the template's default, style.css).
  function setPlaces(toggle, open) {
    var list = document.getElementById(toggle.getAttribute("aria-controls"));
    if (!list) return;
    list.classList.toggle("is-folded", !open);
    toggle.setAttribute("aria-expanded", open ? "true" : "false");
  }
  // Folded item cards (#179 PR 3): on a phone each card of the brief shows its top row and title, and a
  // tap opens it. A link to "#item-3" opens that card. Open everywhere else, and without JavaScript.
  function setCard(card, open) {
    card.classList.toggle("is-folded", !open);
    var toggle = card.querySelector(".item-toggle");
    if (toggle) toggle.setAttribute("aria-expanded", open ? "true" : "false");
  }
  function openFromHash() {
    if (!/^#item-\d+$/.test(location.hash)) return;
    var card = document.getElementById(location.hash.slice(1));
    if (card && card.classList.contains("is-folded")) setCard(card, true);
  }
  function foldCards() {
    var cards = document.querySelectorAll(".items > .item");
    for (var i = 0; i < cards.length; i++) setCard(cards[i], !(phone && phone.matches));
    openFromHash();
  }

  // How it works (#179 PR 5): on a phone each section folds to its heading ("What this is" starts open);
  // a tap opens it, and a link to a section (#thresholds, #flags) opens that one.
  function setSection(section, open) {
    section.classList.toggle("is-folded", !open);
    var toggle = section.querySelector(":scope > .section-toggle");
    if (toggle) toggle.setAttribute("aria-expanded", open ? "true" : "false");
  }
  function openSectionFromHash() {
    var target = location.hash.length > 1 && document.getElementById(location.hash.slice(1));
    var section = target && target.closest && target.closest(".prose > section");
    if (section && section.classList.contains("is-folded")) setSection(section, true);
  }
  function foldSections() {
    var sections = document.querySelectorAll(".prose > section");
    for (var i = 0; i < sections.length; i++) setSection(sections[i], i === 0 || !(phone && phone.matches));
    openSectionFromHash();
  }

  function foldPlaces() {
    var toggles = document.querySelectorAll(".dial-places-toggle");
    for (var i = 0; i < toggles.length; i++) setPlaces(toggles[i], !(phone && phone.matches));
  }

  document.addEventListener("DOMContentLoaded", function () {
    foldPlaces();
    foldCards();
    foldSections();
    if (!document.querySelector(".view-switch")) {
      root.classList.remove("view-map", "view-news"); // not a day page
      return;
    }
    show(view, false);
  });
  document.addEventListener("click", function (event) {
    if (!(phone && phone.matches) || !event.target.closest) return;
    // "Open item" on the chart's bottom card (#179 PR 4): back to the News view, with that card open.
    var sectionToggle = event.target.closest(".section-toggle");
    if (sectionToggle) {
      var section = sectionToggle.closest("section");
      setSection(section, section.classList.contains("is-folded"));
      return;
    }
    var foldedHeading = event.target.closest(".prose section.is-folded > h2");
    if (foldedHeading) {
      setSection(foldedHeading.parentNode, true);
      return;
    }
    var openItem = event.target.closest('[data-action="open-item"]');
    if (openItem) {
      event.preventDefault();
      show("news", true);
      location.hash = "item-" + openItem.getAttribute("data-rank");
      return;
    }
    var cardToggle = event.target.closest(".item-toggle");
    if (cardToggle) {
      var card = cardToggle.closest(".item");
      setCard(card, card.classList.contains("is-folded"));
      return;
    }
    var folded = event.target.closest(".item.is-folded");
    if (folded) {
      event.preventDefault(); // the title of a folded card opens the card, not the source
      setCard(folded, true);
      return;
    }
    var placesToggle = event.target.closest(".dial-places-toggle");
    if (placesToggle) {
      setPlaces(placesToggle, placesToggle.getAttribute("aria-expanded") !== "true");
      return;
    }
    var tab = event.target.closest(".view-tab");
    if (tab) {
      event.preventDefault();
      show(tab.getAttribute("data-view"), true);
      window.scrollTo(0, 0);
      return;
    }
    var item = event.target.closest('[data-action="show-item"]');
    if (item && view !== "map" && !item.closest("#port-map")) show("map", true);
  });
  if (phone && phone.addEventListener) phone.addEventListener("change", function () { show(view, false); foldPlaces(); foldCards(); foldSections(); });
  window.addEventListener("hashchange", openFromHash);
  window.addEventListener("hashchange", openSectionFromHash);
  // Added before map.js's own: the measure is fresh when Leaflet sizes the chart on a resize.
  window.addEventListener("resize", measureHead);
  if (document.fonts && document.fonts.ready) {
    document.fonts.ready.then(function () { // the date's own font can change its height
      if (root.classList.contains("view-map")) show(view, false);
    });
  }
})();
