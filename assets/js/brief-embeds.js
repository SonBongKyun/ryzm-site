/* The "Live now" line under the dial and the map inside /briefs/.
   The picture itself is the reading the brief was written from and never changes. Only this line follows
   /data/dashboard_state.json. scripts/build_briefs.py (_live_now) writes the same words into the page. */
(function () {
  'use strict';
  var embeds = document.querySelectorAll('.brief-embed[data-embed]');
  if (!embeds.length || !window.fetch) return;

  function sgn(v) {
    var r = +Number(v || 0).toFixed(1);
    return (r > 0 ? '+' : r < 0 ? '-' : '') + Math.abs(r).toFixed(1);
  }
  function day(b) {
    var m = /^(\d{4})-(\d\d)-(\d\d)/.exec(b.published_at || '');
    if (!m) return '';
    var closed = /%3DX/.test(b.source_url || '') && [0, 6].indexOf(new Date(Date.UTC(+m[1], m[2] - 1, +m[3])).getUTCDay()) !== -1;
    return 'Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split(' ')[m[2] - 1] + ' ' + (+m[3]) + (closed ? ', weekend quote' : '');
  }

  fetch('/data/dashboard_state.json', { cache: 'no-cache' })
    .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
    .then(function (st) {
      var cp = st.compass || {}, rg = st.regime || {};
      var stamp = cp.snapshot_stamp || st.as_of || '';
      if (typeof stamp !== 'string' || !stamp.trim()) return;
      var now = {};
      if (Number.isFinite(cp.x) && Number.isFinite(cp.y) && typeof rg.label === 'string' && rg.label.trim()) {
        now['regime-dial'] = (cp.stale ? 'waiting for new data. Last complete reading: ' : '') + rg.label + ', rate pressure ' + sgn(cp.y) + ', liquidity flow ' + sgn(cp.x) + '.';
      }
      var rows = st.bubble_map && st.bubble_map.bubbles;
      if (Array.isArray(rows)) rows = rows.filter(function (b) { return !b || !b.stale; });
      if (Array.isArray(rows) && !rows.length) now['priced-in-map'] = 'waiting for new data.';
      else if (Array.isArray(rows) && rows.every(function (b) {
        return b && Number.isFinite(b.tension) && typeof (b.short || b.label) === 'string' && (b.short || b.label).trim();
      })) {
        var won = rows.filter(function (b) { return b.id === 'krw' && b.metric_value; })[0];
        now['priced-in-map'] = (won ? 'USD/KRW ' + won.metric_value + ' (' + day(won) + '). ' : '') + 'Highest tension: ' +
          rows.slice().sort(function (a, b) { return b.tension - a.tension; }).slice(0, 3).map(function (b) {
            return (b.short || b.label) + ' (' + Math.round(b.tension) + ')';
          }).join(', ') + '.';
      }
      [].forEach.call(embeds, function (box) {
        var kind = box.getAttribute('data-embed'), line = box.querySelector('[data-be-now="' + kind + '"]'), at = box.querySelector('[data-be-now="stamp"]');
        if (!now[kind] || !line || !at) return;
        line.textContent = now[kind];
        at.textContent = stamp;
      });
    })
    .catch(function () { /* Keep the line already in the page. */ });
})();
