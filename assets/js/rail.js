/* The Markets panel uses TradingView's official embed for exchange quotes.
   The funding rows are sourced from the site's Treasury and New York Fed snapshot. */
(function () {
  "use strict";

  const tabs = [
    { title: "Indices", symbols: [
      { s: "INDEX:KSIC", d: "KOSPI" },
      { s: "FOREXCOM:SPXUSD", d: "S&P 500 cash CFD" },
      { s: "FOREXCOM:NSXUSD", d: "Nasdaq 100 cash CFD" },
      { s: "INDEX:NKY", d: "Nikkei 225" },
      { s: "INDEX:HSI", d: "Hang Seng" },
      { s: "CAPITALCOM:VIX", d: "Volatility Index CFD" },
    ] },
    { title: "Korea", symbols: [
      { s: "INDEX:KSIC", d: "KOSPI" },
      { s: "FX_IDC:USDKRW", d: "USD/KRW" },
      { s: "AMEX:EWY", d: "South Korea ETF" },
    ] },
    { title: "FX", symbols: [
      { s: "CAPITALCOM:DXY", d: "US Dollar Index CFD" },
      { s: "FX:USDJPY", d: "USD/JPY" },
      { s: "FX:EURUSD", d: "EUR/USD" },
      { s: "FX_IDC:USDCNH", d: "USD/CNH" },
    ] },
    { title: "Assets", symbols: [
      { s: "TVC:GOLD", d: "Gold" },
      { s: "TVC:USOIL", d: "WTI crude" },
      { s: "TVC:SILVER", d: "Silver" },
      { s: "BITSTAMP:BTCUSD", d: "Bitcoin" },
      { s: "BITSTAMP:ETHUSD", d: "Ether" },
      { s: "NASDAQ:NVDA", d: "Nvidia" },
    ] },
  ];
  const rates = [
    ["US2Y", "US 2Y"], ["US10Y", "US 10Y"], ["SOFR", "SOFR"], ["ONRRP", "ON RRP"],
  ];

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text) node.textContent = text;
    return node;
  }

  async function showRates(target) {
    try {
      const response = await fetch("/data/snapshot.json");
      if (!response.ok) return;
      const { items } = await response.json();
      const list = el("dl", "mkr-rates");
      for (const [key, label] of rates) {
        const rate = items?.[key];
        if (!rate?.display || !rate.date) continue;
        const row = el("div", "mkr-rate");
        row.append(el("dt", "", label), el("dd", "", rate.display));
        const date = el("time", "", rate.date_label || rate.date);
        date.dateTime = rate.date;
        if (rate.source) date.title = rate.source;
        row.append(date);
        list.append(row);
      }
      if (!list.childElementCount) return;
      target.append(el("h3", "mkr-subtitle", "Rates & funding"), list);
      target.hidden = false;
    } catch {
      // The quotes embed remains available if the local snapshot fails.
    }
  }

  function showQuotes(target, status) {
    const container = el("div", "tradingview-widget-container mkr-widget");
    const widget = el("div", "tradingview-widget-container__widget");
    const embed = el("script");
    embed.src = "https://s3.tradingview.com/external-embedding/embed-widget-market-overview.js";
    embed.async = true;
    embed.textContent = JSON.stringify({
      colorTheme: "dark",
      dateRange: "1M",
      locale: "en",
      width: "100%",
      height: 550,
      showChart: true,
      showSymbolLogo: false,
      showFloatingTooltip: true,
      isTransparent: false,
      plotLineColorGrowing: "#70cc9d",
      plotLineColorFalling: "#ef907f",
      belowLineFillColorGrowing: "rgba(112,204,157,.12)",
      belowLineFillColorFalling: "rgba(239,144,127,.12)",
      symbolActiveColor: "rgba(214,179,106,.13)",
      tabs,
    });

    const failed = () => {
      observer.disconnect();
      clearTimeout(timeout);
      container.remove();
      status.textContent = "Quotes are temporarily unavailable here.";
    };
    const observer = new MutationObserver(() => {
      const frame = container.querySelector("iframe");
      if (!frame) return;
      frame.title = "TradingView quotes and charts for global markets";
      observer.disconnect();
      clearTimeout(timeout);
      status.hidden = true;
    });
    observer.observe(container, { childList: true, subtree: true });
    const timeout = setTimeout(failed, 10000);
    embed.addEventListener("error", failed, { once: true });
    container.append(widget, embed);
    target.prepend(container);
  }

  const homeHero = document.querySelector("body > .home-hero");
  const anchor = homeHero || document.querySelector("body > header");
  if (!anchor || document.querySelector(".mkt-rail")) return;

  const wide = matchMedia(homeHero || document.querySelector("section.ryzm-dash, .layout")
    ? "(min-width: 1680px)" : "(min-width: 1400px)");
  const rail = el("aside", "mkt-rail");
  rail.setAttribute("aria-label", "Markets");
  const head = el("div", "mkr-head");
  head.append(el("h2", "mkr-title", "Markets"));
  const dial = el("a", "mkr-dial", "Regime Dial");
  dial.href = "/regime-dial/";
  head.append(dial);

  const funding = el("section", "mkr-funding");
  funding.hidden = true;
  const quotes = el("details", "mkr-quotes");
  quotes.open = wide.matches || !!homeHero;
  const status = el("p", "mkr-status", "Loading quotes…");
  const pane = el("div", "mkr-pane");
  const credit = el("p", "tradingview-widget-copyright mkr-credit");
  const link = el("a", "", "Market data by TradingView");
  link.href = "https://www.tradingview.com/markets/";
  link.target = "_blank";
  link.rel = "noopener nofollow";
  credit.append(link, document.createTextNode(" · quotes may be delayed"));
  pane.append(status, credit);
  quotes.append(el("summary", "mkr-summary", "Indices, currencies & charts"), pane);
  rail.append(head, quotes, funding);
  anchor.after(rail);

  function setLayout() {
    document.documentElement.classList.toggle("has-market-rail", wide.matches);
    if (wide.matches) {
      quotes.open = true;
      rail.tabIndex = 0;
    } else {
      rail.removeAttribute("tabindex");
    }
  }
  setLayout();
  wide.addEventListener("change", setLayout);

  let nearViewport = false;
  let loaded = false;
  function loadQuotes() {
    if (loaded || !nearViewport || !quotes.open) return;
    loaded = true;
    showQuotes(pane, status);
  }
  quotes.addEventListener("toggle", loadQuotes);
  if ("IntersectionObserver" in window) {
    const viewport = new IntersectionObserver(([entry]) => {
      if (!entry.isIntersecting) return;
      nearViewport = true;
      viewport.disconnect();
      loadQuotes();
    }, { rootMargin: "250px" });
    viewport.observe(rail);
  } else {
    nearViewport = true;
    loadQuotes();
  }

  showRates(funding);
})();
