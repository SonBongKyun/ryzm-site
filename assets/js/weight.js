/* The Korean stock weight example (scripts/weight_page.py writes the page). The page is complete without this file. */
(function () {
  "use strict";
  var KOREA = 20, OTHER = 30, US = 50, box = document.getElementById("wx");
  if (!box) return;
  var names = ["fx", "us", "hedge"], field = {}, counted = false, wait = 0;
  function $(id) { return document.getElementById(id); }
  names.forEach(function (n) { field[n] = $("wx-" + n); });

  // Two decimals, halves up, like cents() in weight_page.py: the sum on screen adds up to the result on screen.
  function cents(v) { return Math.floor(v * 100 + 0.5 + 1e-7) / 100; }
  function usValue(c) { return cents(US * (1 + c.us / 100) * (c.hedge / 100 + (1 - c.hedge / 100) * (1 + c.fx / 100))); }
  function sign(v, digits) { return (v > 0 ? "+" : v < 0 ? "−" : "") + Math.abs(v).toFixed(digits); }
  function percent(v) { return sign(v, v % 1 ? 1 : 0) + "%"; }
  function read() { var c = {}; names.forEach(function (n) { c[n] = Number(field[n].value); }); return c; }
  var SCALE = KOREA + OTHER + usValue({ fx: 15, us: 10, hedge: 0 });

  function draw() {
    var c = read(), us = usValue(c), total = KOREA + OTHER + us, weight = cents(KOREA / total * 100);
    var change = Number((weight - KOREA).toFixed(2));
    $("wx-fx-out").textContent = percent(c.fx);
    $("wx-us-out").textContent = percent(c.us);
    $("wx-hedge-out").textContent = c.hedge + "%";
    names.forEach(function (n) { field[n].setAttribute("aria-valuetext", String(c[n]).replace("-", "minus ") + " percent"); });
    $("wx-weight").textContent = weight.toFixed(2) + "%";
    $("wx-change").textContent = change === 0 ? "no change" : sign(change, 2) + " percentage points";
    $("wx-total").textContent = total.toFixed(2);
    $("wx-sum").textContent = "20 ÷ (20 + 30 + " + us.toFixed(2) + ") = " + weight.toFixed(2) + "%";
    var parts = $("wx-now").children;
    [KOREA, OTHER, us].forEach(function (v, i) { parts[i].style.width = (v / SCALE * 100).toFixed(3) + "%"; });
    return "Korean stock weight " + weight.toFixed(2) + " percent, fund value " + total.toFixed(2) + " won.";
  }

  function link() {
    var url = new URL(location.origin + location.pathname), c = read();
    names.forEach(function (n) { url.searchParams.set(n, c[n]); });
    return url.href;
  }

  function changed() {
    var text = draw();
    clearTimeout(wait);
    wait = setTimeout(function () { $("wx-live").textContent = text; }, 500);  // read out once the slider rests
    if (counted) return;
    counted = true;  // one count for each visit to the page: somebody moved a slider. The values are not sent.
    if (window.va) window.va("pageview", { path: "/go/weight-example" });
    if (window.gtag && localOn()) window.gtag("event", "weight_example_used");
  }
  function localOn() { try { return localStorage.getItem("ryzm-count") !== "off"; } catch (e) { return true; } }

  // A shared case: ?fx=-5&us=0&hedge=0. Anything that is not a number inside the slider's range is ignored,
  // and a value between two steps goes to the nearest one.
  var asked = new URLSearchParams(location.search);
  names.forEach(function (n) {
    var raw = asked.get(n), v = Number(raw), f = field[n];
    if (raw !== null && raw.trim() !== "" && isFinite(v) && v >= Number(f.min) && v <= Number(f.max)) f.value = Math.round(v / f.step) * f.step;
    f.addEventListener("input", changed);
  });
  Array.prototype.forEach.call(box.querySelectorAll("[data-fx]"), function (b) {
    b.addEventListener("click", function () {
      names.forEach(function (n) { field[n].value = b.getAttribute("data-" + n); });
      changed();
    });
  });
  if (navigator.clipboard && navigator.clipboard.writeText) {
    var copy = $("wx-copy"), words = copy.textContent;
    copy.hidden = false;
    copy.addEventListener("click", function () {
      navigator.clipboard.writeText(link()).then(function () { copy.textContent = "Link copied"; },
                                                 function () { copy.textContent = "Copying is blocked here"; });
      setTimeout(function () { copy.textContent = words; }, 2000);
    });
  }
  draw();
})();
