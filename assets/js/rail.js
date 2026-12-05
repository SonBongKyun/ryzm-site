/* Markets rail: a fixed right-hand column of key rates, indices, FX and commodities,
   with a one-month sparkline per line. Shown only on wide screens (the empty space right
   of the content). Quotes come from /api/markets (Yahoo Finance, delayed, about 5-minute
   CDN cache) and fall back to /data/markets.json (refreshed three times a day). Rates come
   from /data/snapshot.json and /data/snapshot_history.json (US Treasury, New York Fed).
   Every number keeps its own as-of date. If no data loads, nothing is shown and the
   layout does not change. While the tab is visible the quotes refresh every 5 minutes. */
(function () {
  "use strict";
  if (!window.matchMedia || !document.querySelector || !window.fetch) return;
  // Text pages have room from 1400px; pages with the live dashboard widgets need 1680px.
  var WIDE = "(min-width: 1400px)", DASH = "(min-width: 1680px)";
  var FEATURED = ["KOSPI", "S&P 500", "USD/KRW", "US10Y"];
  var REFRESH_MS = 5 * 60 * 1000;
  var mq = { matches: false }, started = false, rates = null, state = null;

  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }

  function getJSON(url, ms) {
    var ctl = window.AbortController ? new AbortController() : null;
    var t = ctl ? setTimeout(function () { ctl.abort(); }, ms || 8000) : null;
    return fetch(url, { credentials: "omit", signal: ctl ? ctl.signal : undefined }).then(function (r) {
      if (t) clearTimeout(t);
      if (!r.ok) throw new Error(url + " " + r.status);
      return r.json();
    }, function (e) { if (t) clearTimeout(t); throw e; });
  }

  function quotes() {
    return getJSON("/api/markets", 7000).catch(function () { return getJSON("/data/markets.json"); });
  }

  function dir(c) { return typeof c !== "number" ? "flat" : (c > 0.004 ? "up" : (c < -0.004 ? "dn" : "flat")); }

  var SVG = "http://www.w3.org/2000/svg";
  function spark(values, cls, w, h) {
    var vals = (values || []).filter(function (v) { return typeof v === "number" && isFinite(v); });
    if (vals.length < 2) return el("span", "mkr-sp is-empty");
    var lo = Math.min.apply(null, vals), hi = Math.max.apply(null, vals), span = hi - lo || 1, pad = 2;
    var pts = vals.map(function (v, i) {
      var x = pad + (i * (w - 2 * pad)) / (vals.length - 1);
      var y = pad + (h - 2 * pad) * (1 - (v - lo) / span);
      return x.toFixed(1) + "," + y.toFixed(1);
    });
    var svg = document.createElementNS(SVG, "svg");
    svg.setAttribute("viewBox", "0 0 " + w + " " + h);
    svg.setAttribute("preserveAspectRatio", "none");
    svg.setAttribute("class", "mkr-sp " + cls);
    svg.setAttribute("aria-hidden", "true");
    var area = document.createElementNS(SVG, "polygon");
    area.setAttribute("points", pad + "," + h + " " + pts.join(" ") + " " + (w - pad) + "," + h);
    area.setAttribute("class", "mkr-area");
    var line = document.createElementNS(SVG, "polyline");
    line.setAttribute("points", pts.join(" "));
    line.setAttribute("class", "mkr-line");
    var last = pts[pts.length - 1].split(",");
    var dot = document.createElementNS(SVG, "circle");
    dot.setAttribute("cx", last[0]); dot.setAttribute("cy", last[1]); dot.setAttribute("r", "1.8");
    dot.setAttribute("class", "mkr-dot");
    svg.appendChild(area); svg.appendChild(line); svg.appendChild(dot);
    return svg;
  }

  function changeText(i) {
    if (typeof i.change_bp === "number") return (i.change_bp > 0 ? "+" : "") + i.change_bp + "bp";
    if (typeof i.change_abs === "string") return i.change_abs;
    if (typeof i.change_pct === "number") return (i.change_pct > 0 ? "+" : "") + i.change_pct.toFixed(2) + "%";
    return "";
  }
  function changeDir(i) {
    if (typeof i.change_bp === "number") return dir(i.change_bp);
    if (typeof i.change_num === "number") return dir(i.change_num);
    return dir(i.change_pct);
  }

  // Rates from the dashboard snapshot and its history: value, change since the previous
  // observation (bp for yields, $bn for ON RRP), and a one-month sparkline.
  function rateItems(snap, hist) {
    if (!snap || !snap.items) return [];
    var byKey = {};
    ((hist && hist.series) || []).forEach(function (s) { byKey[s.key] = s; });
    return ["US2Y", "US10Y", "SOFR", "ONRRP"].map(function (k) {
      var it = snap.items[k];
      if (!it) return null;
      var out = { label: it.label, display: it.display, date_label: it.date_label, source: it.source };
      var h = byKey[k] && byKey[k].history;
      if (h && h.length) {
        var pts = h.filter(function (p) { return p.date <= it.date; });
        var last = pts[pts.length - 1], prev = pts[pts.length - 2];
        out.spark = pts.slice(-23).map(function (p) { return p.value; });
        if (last && prev && last.date === it.date) {
          if (k === "ONRRP") {
            var d = Math.round((last.value - prev.value) * 100) / 100;
            out.change_num = d;
            out.change_abs = (d > 0 ? "+" : d < 0 ? "-" : "") + "$" + Math.abs(d).toFixed(2) + "bn";
          } else {
            out.change_bp = Math.round((last.value - prev.value) * 100);
          }
        }
      }
      return out;
    }).filter(Boolean);
  }

  function mostCommon(list) {
    var n = {}, best = null;
    list.forEach(function (x) { if (!x) return; n[x] = (n[x] || 0) + 1; if (best === null || n[x] > n[best]) best = x; });
    return best;
  }

  function tile(i) {
    var a = el("div", "mkr-tile " + changeDir(i));
    a.title = i.label + ": " + i.display + " (" + i.date_label + "). " + (i.source || "");
    var top = el("div", "mkr-tt");
    top.appendChild(el("span", "mkr-tl", i.label));
    top.appendChild(el("span", "mkr-td", i.date_label || ""));
    a.appendChild(top);
    a.appendChild(el("div", "mkr-tv", i.display));
    a.appendChild(el("div", "mkr-c " + changeDir(i), changeText(i)));
    a.appendChild(spark(i.spark, changeDir(i), 120, 30));
    return a;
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
      row.appendChild(spark(i.spark, changeDir(i), 44, 18));
      row.appendChild(el("span", "mkr-v", i.display));
      row.appendChild(el("span", "mkr-c " + changeDir(i), changeText(i)));
      sec.appendChild(row);
    });
    return sec;
  }

  function build(mkts) {
    var all = {}, groups = [];
    if (rates && rates.length) {
      rates.forEach(function (i) { all[i.label] = i; });
      groups.push({ name: "Rates and funding", items: rates });
    }
    ((mkts && mkts.groups) || []).forEach(function (g) {
      if (!g.items || !g.items.length) return;
      g.items.forEach(function (i) { all[i.label] = i; });
      groups.push(g);
    });
    if (!groups.length) return null;

    var rail = el("aside", "mkt-rail");
    rail.setAttribute("aria-label", "Markets");
    var head = el("div", "mkr-head");
    head.appendChild(el("span", "mkr-title", "Markets"));
    var stamp = el("span", "mkr-stamp");
    if (mkts && mkts.live) stamp.appendChild(el("i", "mkr-live"));
    stamp.appendChild(document.createTextNode(mkts && mkts.stamp ? "Updated " + mkts.stamp : ""));
    head.appendChild(stamp);
    rail.appendChild(head);

    if (state && state.regime && state.regime.label) {
      var a = el("a", "mkr-regime");
      a.href = "/regime-dial/";
      a.appendChild(el("span", "mkr-rk", "Regime"));
      a.appendChild(el("b", null, state.regime.label));
      rail.appendChild(a);
    }

    var tiles = el("div", "mkr-tiles");
    FEATURED.forEach(function (k) { if (all[k]) tiles.appendChild(tile(all[k])); });
    if (tiles.children.length) rail.appendChild(tiles);

    groups.forEach(function (g) {
      var rest = g.items.filter(function (i) { return FEATURED.indexOf(i.label) < 0; });
      if (rest.length) rail.appendChild(group(g.name, rest));
    });

    rail.appendChild(el("p", "mkr-foot",
      "Delayed quotes, refreshed about every 5 minutes. Change is against the previous close; lines show about one month. Not investment advice. Sources: US Treasury, New York Fed, Yahoo Finance."));
    var more = el("a", "mkr-more", "Open the Regime Dial");
    more.href = "/regime-dial/";
    rail.appendChild(more);
    return rail;
  }

  function paint(mkts) {
    var rail = build(mkts);
    if (!rail) return;
    var old = document.querySelector(".mkt-rail");
    if (old) { old.parentNode.replaceChild(rail, old); rail.scrollTop = old.scrollTop; }
    else document.body.appendChild(rail);
    toggle();
  }

  function toggle() {
    document.documentElement.classList.toggle("has-rail", !!document.querySelector(".mkt-rail") && mq.matches);
  }

  function refresh() {
    if (document.visibilityState && document.visibilityState !== "visible") return;
    if (!mq.matches) return;
    quotes().then(paint, function () {});
  }

  function start() {
    if (started) return;
    started = true;
    var snapP = getJSON("/data/snapshot.json").catch(function () { return null; });
    var histP = getJSON("/data/snapshot_history.json").catch(function () { return null; });
    var stateP = getJSON("/data/dashboard_state.json").catch(function () { return null; });
    var qP = quotes().catch(function () { return null; });
    Promise.all([snapP, histP, stateP, qP]).then(function (r) {
      rates = rateItems(r[0], r[1]);
      state = r[2];
      paint(r[3]);
      setInterval(refresh, REFRESH_MS);
      document.addEventListener("visibilitychange", function () { if (document.visibilityState === "visible") refresh(); });
    });
  }

  function check() { if (mq.matches) start(); toggle(); }
  function init() {
    mq = window.matchMedia(document.querySelector("section.ryzm-dash, .layout") ? DASH : WIDE);
    if (mq.addEventListener) mq.addEventListener("change", check);
    else if (mq.addListener) mq.addListener(check);
    check();
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
