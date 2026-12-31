/* Runs before the page counter.
   ?count=off on any page: this browser is no longer counted. ?count=on counts it again.
   An email form that is sent is counted as a view of /go/email/<page>. The address is never read.
   Google Analytics loads from here too, so the same switch turns it off. The /privacy/ page says how it is used. */
(function () {
  "use strict";
  var KEY = "ryzm-count", off = false, google = null;
  window.va = window.va || function () { (window.vaq = window.vaq || []).push(arguments); };

  function say(text) {
    var note = document.createElement("p");
    note.className = "count-note";
    note.setAttribute("role", "status");
    note.textContent = text;
    document.body.appendChild(note);
  }

  function optedOut() {
    try { return off || localStorage.getItem(KEY) === "off"; } catch (e) { return off; }
  }

  var url = new URL(location.href), ask = url.searchParams.get("count");
  if (ask === "off" || ask === "on") {
    try {
      if (ask === "off") localStorage.setItem(KEY, "off"); else localStorage.removeItem(KEY);
      say(ask === "off" ? "Visits from this browser are not counted." : "Visits from this browser are counted.");
    } catch (e) {
      off = ask === "off";  // for this page only
      say("This browser blocks storage, so the setting cannot be saved.");
    }
    // a copied link must not change the next reader's setting
    url.searchParams.delete("count");
    history.replaceState(history.state, "", url);
  }

  // What a reader types in the search box stays out of the counts.
  function plain(event) {
    try {
      var sent = new URL(event.url);
      sent.searchParams.delete("q");
      sent.searchParams.delete("topic");
      ["fx", "us", "hedge"].forEach(function (k) { sent.searchParams.delete(k); });  // slider settings in a shared link
      event.url = sent.href;
    } catch (e) { /* not an address: send it as it is */ }
    return event;
  }

  window.va("beforeSend", function (event) { return optedOut() ? null : plain(event); });
  document.addEventListener("submit", function (e) {
    if (e.target && e.target.matches && e.target.matches("form.sub-form")) {
      window.va("pageview", { path: "/go/email" + location.pathname });
      if (google && !optedOut()) google("event", "email_form_sent");
    }
  });

  // Google Analytics: only on the live site, and never for a browser that opted out or sends Global Privacy Control.
  // No advertising use anywhere, and no cookies in the countries that ask for consent first (EEA, UK, Switzerland).
  if (location.hostname !== "ryzm.app" || optedOut() || navigator.globalPrivacyControl) return;
  var ID = "G-4ZZZXBXLS6", ASK_FIRST = ("AT BE BG HR CY CZ DK EE FI FR DE GR HU IE IT LV LT LU MT NL PL PT RO SK SI ES SE IS LI NO GB CH").split(" ");
  // Only campaign tags stay in an address: no search words, no email address.
  function bare(address) {
    try {
      var kept = new URL(address);
      Array.from(kept.searchParams.keys()).forEach(function (k) { if (!/^utm_[a-z]+$/.test(k)) kept.searchParams.delete(k); });
      return kept.origin + kept.pathname + kept.search;
    } catch (e) { return ""; }
  }

  window.dataLayer = window.dataLayer || [];
  window.gtag = google = function () { window.dataLayer.push(arguments); };
  google("consent", "default", { ad_storage: "denied", ad_user_data: "denied", ad_personalization: "denied", analytics_storage: "granted" });
  google("consent", "default", { analytics_storage: "denied", region: ASK_FIRST });
  google("js", new Date());
  google("config", ID, {
    page_location: bare(location.href), page_referrer: bare(document.referrer),
    allow_google_signals: false, allow_ad_personalization_signals: false
  });
  // Only these fixed event names are sent, never the field value, destination URL or entered text.
  var funnelEvents = ["book_preview_open", "book_preview_pdf_click", "book_buy_click",
    "book_to_newsletter_click", "newsletter_signup_click", "newsletter_to_book_click"];
  function funnelClick(e) {
    if (optedOut() || navigator.globalPrivacyControl || e.defaultPrevented) return;
    var link = e.target && e.target.closest && e.target.closest("a[data-ryzm-event]");
    var event = link && link.getAttribute("data-ryzm-event");
    if (funnelEvents.indexOf(event) !== -1) google("event", event);
  }
  document.addEventListener("click", funnelClick);
  document.addEventListener("auxclick", function (e) { if (e.button === 1) funnelClick(e); });
  var tag = document.createElement("script");
  tag.async = true;
  tag.src = "https://www.googletagmanager.com/gtag/js?id=" + ID;
  document.head.appendChild(tag);
  // Opting out in one tab stops the others too.
  window.addEventListener("storage", function (e) { if (e.key === KEY) window["ga-disable-" + ID] = e.newValue === "off"; });
})();
