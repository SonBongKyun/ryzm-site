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
        const asOf = el("dd");
        asOf.append(date);
        row.append(asOf);
        list.append(row);
      }
      if (!list.childElementCount) return;
      target.append(el("h3", "mkr-subtitle", "Rates & funding"), list);
      target.hidden = false;
    } catch {
      // The quotes embed remains available if the local snapshot fails.
    }
  }

  const chart = {
    name: "symbol-overview",
    title: "TradingView candlestick chart",
    options: {
      symbols: [
        ["KOSPI", "INDEX:KSIC|1M"],
        ["S&P CFD", "FOREXCOM:SPXUSD|1M"],
        ["USD/KRW", "FX_IDC:USDKRW|1M"],
        ["Gold", "TVC:GOLD|1M"],
      ],
      dateRanges: ["1d|5", "1m|1D", "3m|1D", "12m|1D", "60m|1W", "all|1M"],
      chartType: "candlesticks",
      chartOnly: false,
      showVolume: false,
      hideSymbolLogo: true,
      scalePosition: "right",
      scaleMode: "Normal",
      valuesTracking: "3",
      changeMode: "price-and-percent",
      backgroundColor: "#fffcf5",
      gridLineColor: "#ece3d3",
      fontColor: "#5f5545",
      widgetFontColor: "#221c14",
      upColor: "#1c7049",
      downColor: "#b02a17",
      borderUpColor: "#1c7049",
      borderDownColor: "#b02a17",
      wickUpColor: "#1c7049",
      wickDownColor: "#b02a17",
      fontSize: "11",
      headerFontSize: "small",
      autosize: true,
      height: "100%",
    },
  };
  const quotesList = {
    name: "market-overview",
    title: "TradingView market quotes",
    options: {
      height: 426,
      showChart: false,
      showSymbolLogo: false,
      symbolActiveColor: "rgba(185,138,46,.16)",
      tabs,
    },
  };

  function mountWidget(section, widget) {
    const status = section.querySelector(".mkr-status");
    const container = el("div", "tradingview-widget-container mkr-widget");
    const host = el("div", "tradingview-widget-container__widget");
    const embed = el("script");
    embed.src = "https://s3.tradingview.com/external-embedding/embed-widget-" + widget.name + ".js";
    embed.async = true;
    embed.textContent = JSON.stringify({
      colorTheme: "light",
      locale: "en",
      width: "100%",
      isTransparent: false,
      ...widget.options,
    });

    let settled = false;
    const failed = () => {
      if (settled) return;
      settled = true;
      observer.disconnect();
      clearTimeout(timeout);
      container.remove();
      section.classList.add("mkr-unavailable");
      status.textContent = "TradingView is temporarily unavailable here.";
    };
    const observer = new MutationObserver(() => {
      const frame = container.querySelector("iframe");
      if (!frame || settled) return;
      settled = true;
      embed.removeEventListener("error", failed);
      frame.title = widget.title;
      observer.disconnect();
      clearTimeout(timeout);
      status.hidden = true;
    });
    observer.observe(container, { childList: true, subtree: true });
    const timeout = setTimeout(failed, 10000);
    embed.addEventListener("error", failed, { once: true });
    container.append(host, embed);
    section.append(container);
  }

  function widgetSection(className, heading, loading) {
    const section = el("section", className);
    const status = el("p", "mkr-status", loading);
    status.setAttribute("role", "status");
    section.append(el("h3", "mkr-subtitle", heading), status);
    return section;
  }

  // Reading pages start without the panel. It is built, and TradingView is
  // loaded, only after the reader opens it with the Markets button.
  const reading = /^\/(articles|briefs|notes)\/[^/]+\//.test(location.pathname) &&
    document.querySelector("main > :is(.article-wrap, .briefs-wrap):has(> article)");
  // The Tools page shows the same panel as a section. Lists and the home page have none.
  const section = document.getElementById("markets");
  if (document.querySelector(".mkt-rail, .mkt-toggle")) return;

  if (reading) addToggle(reading);
  else if (section) mount(section);

  function addToggle(column) {
    const bar = el("div", "read-bar");
    const button = el("button", "mkt-toggle");
    button.type = "button";
    button.innerHTML = '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" aria-hidden="true"><path d="M1.5 12.5 5.5 8l3 2.5 6-7"/></svg>';
    const label = el("span");
    button.append(label);
    let panel = null;
    function show(open) {
      if (open && !panel) panel = mount(bar, () => { show(false); button.focus(); });
      if (panel) panel.set(open);
      button.setAttribute("aria-expanded", String(open));
      label.textContent = open ? "Close Markets" : "Open Markets";
    }
    show(false);
    button.addEventListener("click", () => show(button.getAttribute("aria-expanded") !== "true"));
    const back = column.querySelector(":scope > .back, .brief-crumb");
    column.prepend(bar);
    if (back) bar.append(back);
    bar.append(button);
  }

  function mount(anchor, onClose) {
    const wide = matchMedia("(min-width: 1400px)");
    const rail = el("aside", "mkt-rail");
    rail.setAttribute("aria-label", "Markets");
    const head = el("div", "mkr-head");
    head.append(el("h2", "mkr-title", "Markets"));
    if (onClose) {
      const close = el("button", "mkr-close", "Close");
      close.type = "button";
      close.setAttribute("aria-label", "Close Markets");
      close.addEventListener("click", onClose);
      head.append(close);
      rail.addEventListener("keydown", event => { if (event.key === "Escape") onClose(); });
    } else {
      const dial = el("a", "mkr-dial", "Regime Dial");
      dial.href = "/regime-dial/";
      head.append(dial);
    }

    const funding = el("section", "mkr-funding");
    funding.hidden = true;
    const quotes = el("details", "mkr-quotes");
    quotes.open = true;
    const chartSection = widgetSection("mkr-chart", "Price chart", "Loading chart…");
    const listSection = widgetSection("mkr-list", "Market quotes", "Loading quotes…");
    const credit = el("p", "tradingview-widget-copyright mkr-credit");
    const link = el("a", "", "Market data by TradingView");
    link.href = "https://www.tradingview.com/markets/";
    link.target = "_blank";
    link.rel = "noopener nofollow";
    credit.append(link, document.createTextNode(" · quotes may be delayed. This feed is separate from the RYZM ticker, so its prices and times can differ."));
    quotes.append(el("summary", "mkr-summary", "Market charts & quotes"), chartSection, credit, funding, listSection);
    rail.append(head, quotes);
    if (onClose) anchor.after(rail);
    else anchor.append(rail);

    function setLayout() {
      const pinned = !!onClose && wide.matches && !rail.hidden;
      document.documentElement.classList.toggle("has-market-rail", pinned);
      if (pinned) {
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
      if (loaded || rail.hidden || !nearViewport || !quotes.open) return;
      loaded = true;
      mountWidget(chartSection, chart);
      mountWidget(listSection, quotesList);
    }
    function placeFunding() {
      (quotes.open ? credit : quotes).after(funding);
    }
    placeFunding();
    quotes.addEventListener("toggle", () => {
      placeFunding();
      loadQuotes();
    });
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
    return {
      set(open) {
        rail.hidden = !open;
        setLayout();
        loadQuotes();
      },
    };
  }
})();
