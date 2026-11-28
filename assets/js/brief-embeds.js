/* Progressive live refresh for {{regime-dial}} and {{priced-in-map}} embeds inside /briefs/.
   Initial HTML already contains the pre-rendered SVG and snapshot text; this script refreshes
   the readout numbers and timestamp from /data/dashboard_state.json so embeds stay current. */
(function () {
  'use strict';
  var embeds = document.querySelectorAll('.brief-embed[data-embed]');
  if (!embeds.length || !window.fetch) return;

  function sgn(v) {
    var r = +Number(v || 0).toFixed(1);
    return (r > 0 ? '+' : r < 0 ? '-' : '') + Math.abs(r).toFixed(1);
  }

  fetch('/data/dashboard_state.json', { cache: 'no-cache' })
    .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
    .then(function (st) {
      var cp = st.compass || {}, rg = st.regime || {};
      var stamp = cp.snapshot_stamp || st.as_of || '';
      var bubbles = ((st.bubble_map && st.bubble_map.bubbles) || []).slice()
        .sort(function (a, b) { return (b.tension || 0) - (a.tension || 0); });
      var top = bubbles.slice(0, 3).map(function (b) {
        return (b.short || b.label) + ' (' + Math.round(b.tension || 0) + ')';
      }).join(', ');

      [].forEach.call(embeds, function (box) {
        var kind = box.getAttribute('data-embed');
        var stEl = box.querySelector('[data-be-field="stamp"]');
        if (stEl && stamp) stEl.textContent = 'Live snapshot: ' + stamp;
        if (kind === 'regime-dial') {
          var regEl = box.querySelector('[data-be-field="regime"]');
          var numEl = box.querySelector('[data-be-field="nums"]');
          var drvEl = box.querySelector('[data-be-field="drivers"]');
          if (regEl && rg.label) regEl.textContent = rg.label;
          if (numEl && cp.x != null && cp.y != null) {
            numEl.textContent = 'Rate pressure ' + sgn(cp.y) + ' \u00b7 Liquidity flow ' + sgn(cp.x);
          }
          if (drvEl && rg.drivers && rg.drivers.length) {
            drvEl.textContent = '';
            rg.drivers.slice(0, 3).forEach(function (d) {
              var li = document.createElement('li');
              li.textContent = d.text || '';
              drvEl.appendChild(li);
            });
          }
        } else if (kind === 'priced-in-map') {
          var topEl = box.querySelector('[data-be-field="top-tension"]');
          if (topEl && top) topEl.textContent = 'Highest tension: ' + top;
        }
      });
    })
    .catch(function () { /* Keep the build-time snapshot already rendered in HTML. */ });
})();
