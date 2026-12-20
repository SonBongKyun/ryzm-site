/* Runs before the page counter.
   ?count=off on any page: this browser is no longer counted. ?count=on counts it again.
   An email form that is sent is counted as a view of /go/email/<page>. The address is never read. */
(function () {
  "use strict";
  var KEY = "ryzm-count", off = false;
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
      event.url = sent.href;
    } catch (e) { /* not an address: send it as it is */ }
    return event;
  }

  window.va("beforeSend", function (event) { return optedOut() ? null : plain(event); });
  document.addEventListener("submit", function (e) {
    if (e.target && e.target.matches && e.target.matches("form.sub-form")) window.va("pageview", { path: "/go/email" + location.pathname });
  });
})();
