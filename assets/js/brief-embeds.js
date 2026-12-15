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
      if (typeof stamp !== 'string' || !stamp.trim()) return;
      // Validate each readout as a unit before touching its build-time fields.
      var dialReady = Number.isFinite(cp.x) && Number.isFinite(cp.y) &&
        typeof rg.label === 'string' && rg.label.trim() && Array.isArray(rg.drivers) &&
        rg.drivers.every(function (d) { return d && typeof d.text === 'string' && d.text.trim(); });
      var rows = st.bubble_map && st.bubble_map.bubbles;
      var bubbles = Array.isArray(rows) && rows.every(function (b) {
        return b && Number.isFinite(b.tension) && typeof (b.short || b.label) === 'string' &&
          (b.short || b.label).trim();
      }) ? rows.slice().sort(function (a, b) { return b.tension - a.tension; }) : [];
      var top = bubbles.slice(0, 3).map(function (b) {
        return (b.short || b.label) + ' (' + Math.round(b.tension || 0) + ')';
      }).join(', ');

      [].forEach.call(embeds, function (box) {
        var kind = box.getAttribute('data-embed');
        var stEl = box.querySelector('[data-be-field="stamp"]');
        if (kind === 'regime-dial' && dialReady) {
          var regEl = box.querySelector('[data-be-field="regime"]');
          var numEl = box.querySelector('[data-be-field="nums"]');
          var drvEl = box.querySelector('[data-be-field="drivers"]');
          if (regEl && rg.label) regEl.textContent = rg.label;
          if (numEl && cp.x != null && cp.y != null) {
            numEl.textContent = 'Rate pressure ' + sgn(cp.y) + ' \u00b7 Liquidity flow ' + sgn(cp.x);
          }
          if (drvEl) {
            drvEl.textContent = '';
            rg.drivers.slice(0, 3).forEach(function (d) {
              var li = document.createElement('li');
              li.textContent = d.text || '';
              drvEl.appendChild(li);
            });
          }
        } else if (kind === 'priced-in-map' && top) {
          var topEl = box.querySelector('[data-be-field="top-tension"]');
          if (topEl && top) topEl.textContent = 'Highest tension: ' + top;
        } else return;
        if (stEl) stEl.textContent = 'Live snapshot: ' + stamp;
      });
    })
    .catch(function () { /* Keep the build-time snapshot already rendered in HTML. */ });
})();
