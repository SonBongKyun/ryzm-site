// GET /api/markets: index levels, FX and commodities for the Markets rail, refreshed about
// every 5 minutes through the Vercel CDN cache. Same shape as /data/markets.json (written
// three times a day by scripts/pipeline/markets.py), which the rail uses if this fails.
// Source: Yahoo Finance chart API (delayed quotes). Each item keeps its own as-of date; the
// change is the latest price against the last daily close before the quote's session date.
"use strict";

const SYMBOLS = [
  ["Korea", "KOSPI", "^KS11", 2, ""],
  ["Korea", "KOSDAQ", "^KQ11", 2, ""],
  ["Korea", "USD/KRW", "KRW=X", 1, ""],
  ["US", "S&P 500", "^GSPC", 2, ""],
  ["US", "Nasdaq", "^IXIC", 2, ""],
  ["US", "Dow", "^DJI", 2, ""],
  ["US", "VIX", "^VIX", 2, ""],
  ["Asia", "Nikkei 225", "^N225", 2, ""],
  ["Asia", "Hang Seng", "^HSI", 2, ""],
  ["FX and commodities", "DXY", "DX-Y.NYB", 2, ""],
  ["FX and commodities", "USD/JPY", "JPY=X", 2, ""],
  ["FX and commodities", "Gold", "GC=F", 1, "$"],
  ["FX and commodities", "WTI crude", "CL=F", 2, "$"],
  ["FX and commodities", "Bitcoin", "BTC-USD", 0, "$"],
];
const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

function local(ts, off) {
  return new Date((ts + off) * 1000); // read with getUTC* to get exchange-local fields
}
function ymd(d) {
  return d.getUTCFullYear() + "-" + String(d.getUTCMonth() + 1).padStart(2, "0") + "-" + String(d.getUTCDate()).padStart(2, "0");
}
function fmt(v, dec, pre) {
  return pre + v.toLocaleString("en-US", { minimumFractionDigits: dec, maximumFractionDigits: dec });
}

async function one(sym) {
  const url = "https://query1.finance.yahoo.com/v8/finance/chart/" + encodeURIComponent(sym) + "?range=1mo&interval=1d";
  const ctl = new AbortController();
  const t = setTimeout(() => ctl.abort(), 6000);
  try {
    const r = await fetch(url, { headers: { "User-Agent": "Mozilla/5.0 (compatible; ryzm-markets/1.0)" }, signal: ctl.signal });
    if (!r.ok) throw new Error(sym + " " + r.status);
    const res = (await r.json()).chart.result[0];
    const m = res.meta, off = Number(m.gmtoffset || 0);
    const price = Number(m.regularMarketPrice);
    if (!isFinite(price)) throw new Error(sym + " no price");
    const when = local(Number(m.regularMarketTime), off), day = ymd(when);
    const ts = res.timestamp || [], cl = ((res.indicators || {}).quote || [{}])[0].close || [];
    let prev = null;
    const spark = [];
    for (let i = 0; i < ts.length; i++) {
      if (cl[i] == null) continue;
      const d = ymd(local(ts[i], off));
      if (d < day) { prev = cl[i]; spark.push(cl[i]); }
    }
    spark.push(price);
    return { price, prev, when, day, spark: spark.slice(-23) };
  } finally {
    clearTimeout(t);
  }
}

module.exports = async (req, res) => {
  const got = await Promise.allSettled(SYMBOLS.map((s) => one(s[2])));
  const groups = [];
  let ok = 0;
  SYMBOLS.forEach(([group, label, sym, dec, pre], i) => {
    const g = got[i];
    if (g.status !== "fulfilled") return;
    ok++;
    const q = g.value;
    const change = q.prev ? (q.price / q.prev - 1) * 100 : null;
    let grp = groups.find((x) => x.name === group);
    if (!grp) groups.push((grp = { name: group, items: [] }));
    grp.items.push({
      label, symbol: sym, value: q.price, display: fmt(q.price, dec, pre),
      change_pct: change == null ? null : Math.round(change * 100) / 100,
      date: q.day, date_label: MON[q.when.getUTCMonth()] + " " + q.when.getUTCDate(),
      source: "Yahoo Finance (" + sym + "), delayed",
      spark: q.spark.map((v) => Math.round(v * 10000) / 10000),
    });
  });
  if (ok < SYMBOLS.length / 2) {
    res.setHeader("Cache-Control", "no-store");
    res.status(502).json({ error: "too few quotes", fetched: ok });
    return;
  }
  const kst = new Date(Date.now() + 9 * 3600 * 1000);
  const hh = String(kst.getUTCHours()).padStart(2, "0"), mm = String(kst.getUTCMinutes()).padStart(2, "0");
  res.setHeader("Cache-Control", "public, max-age=60, s-maxage=300, stale-while-revalidate=600");
  res.status(200).json({
    version: 1,
    live: true,
    generated_at: kst.toISOString().slice(0, 16) + "+09:00",
    stamp: MON[kst.getUTCMonth()] + " " + kst.getUTCDate() + " " + hh + ":" + mm + " KST",
    note: "Delayed quotes. Change is against the previous session close. Not investment advice.",
    groups,
  });
};
