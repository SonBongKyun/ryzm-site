/* Markets rail: a fixed right-hand column of key rates, indices, FX and commodities.
   Shown only on wide screens (the empty space right of the content). Data comes from
   /data/snapshot.json (rates, written by the dashboard refresh) and /data/markets.json
   (indices, FX, commodities, written by scripts/pipeline/markets.py). Every number keeps
   its own as-of date. If the data cannot be loaded, nothing is shown and the layout
   does not change. */
(function () {
  "use strict";
  // Text pages have room from 1400px; pages with the live dashboard widgets need 1680px.
  var WIDE = "(min-width: 1400px)", DASH = "(min-width: 1680px)";
  if (!window.matchMedia || !document.querySelector) return;
  var started = false;

  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }

  function getJSON(url) {
    return fetch(url, { credentials: "omit" }).then(function (r) {
      if (!r.ok) throw new Error(url + " " + r.status);
      return r.json();
    });
  }

  function mostCommon(list) {
    var n = {}, best = null;
    list.forEach(function (x) { n[x] = (n[x] || 0) + 1; if (best === null || n[x] > n[best]) best = x; });
    return best;
  }

  function group(name, items) {
    var sec = el("section", "mkr-group");
    var h = el("div", "mkr-gh");
    h.appendChild(el("span", "mkr-gname", name));
    var common = mostCommon(items.map(function (i) { return i.date_label; }));
    if (common) h.appendChild(el("span", "mkr-gdate", common));
    sec.appendChild(h);
    items.forEach(function (i) {
      var row = el("div", "mkr-row");
      row.title = i.label + ": " + i.display + " (" + i.date_label + "). " + (i.source || "");
      var l = el("span", "mkr-l", i.label);
      if (i.date_label && i.date_label !== common) l.appendChild(el("small", "mkr-d", i.date_label));
      row.appendChild(l);
      row.appendChild(el("span", "mkr-v", i.display));
      var c = i.change_pct;
      if (typeof c === "number") {
        var cls = c > 0.004 ? "up" : (c < -0.004 ? "dn" : "flat");
        row.appendChild(el("span", "mkr-c " + cls, (c > 0 ? "+" : "") + c.toFixed(2) + "%"));
      } else {
        row.appendChild(el("span", "mkr-c flat", ""));
      }
      sec.appendChild(row);
    });
    return sec;
  }

  function render(snap, mkts, state) {
    if (document.querySelector(".mkt-rail")) return;
    var rail = el("aside", "mkt-rail");
    rail.setAttribute("aria-label", "Markets");
    var head = el("div", "mkr-head");
    head.appendChild(el("span", "mkr-title", "Markets"));
    var stamp = (mkts && mkts.stamp) || (snap && snap.snapshot_stamp);
    if (stamp) head.appendChild(el("span", "mkr-stamp", "Updated " + stamp));
    rail.appendChild(head);

    if (state && state.regime && state.regime.label) {
      var a = el("a", "mkr-regime");
      a.href = "/regime-dial/";
      a.appendChild(el("span", "mkr-rk", "Regime"));
      a.appendChild(el("b", null, state.regime.label));
      rail.appendChild(a);
    }

    if (snap && snap.items) {
      var keys = ["US2Y", "US10Y", "SOFR", "ONRRP"], rates = [];
      keys.forEach(function (k) {
        var it = snap.items[k];
        if (it) rates.push({ label: it.label, display: it.display, date_label: it.date_label, source: it.source, change_pct: null });
      });
      if (rates.length) rail.appendChild(group("Rates and funding", rates));
    }
    (mkts && mkts.groups || []).forEach(function (g) {
      if (g.items && g.items.length) rail.appendChild(group(g.name, g.items));
    });

    var foot = el("p", "mkr-foot",
      "Delayed quotes. Change is against the previous close. Not investment advice. Sources: US Treasury, New York Fed, Yahoo Finance.");
    rail.appendChild(foot);
    var more = el("a", "mkr-more", "Open the Regime Dial");
    more.href = "/regime-dial/";
    rail.appendChild(more);

    document.body.appendChild(rail);
    toggle();
  }

  function toggle() {
    document.documentElement.classList.toggle("has-rail", !!document.querySelector(".mkt-rail") && mq.matches);
  }

  function start() {
    if (started) return;
    started = true;
    var snapP = getJSON("/data/snapshot.json").catch(function () { return null; });
    var mktP = getJSON("/data/markets.json").catch(function () { return null; });
    Promise.all([snapP, mktP]).then(function (r) {
      if (!r[0] && !r[1]) return;
      getJSON("/data/dashboard_state.json").catch(function () { return null; }).then(function (state) {
        render(r[0], r[1], state);
      });
    });
  }

  var mq = { matches: false };
  function init() {
    mq = window.matchMedia(document.querySelector("section.ryzm-dash, .layout") ? DASH : WIDE);
    if (mq.addEventListener) mq.addEventListener("change", check);
    else if (mq.addListener) mq.addListener(check);
    check();
  }
  function check() { if (mq.matches) start(); toggle(); }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
