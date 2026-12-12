// Use the published snapshot. Scenario controls only change the cockpit.
(function () {
  var proof = document.querySelector('.live-proof');
  if (!proof) return;
  var name = document.getElementById('regime-name');
  if (name) proof.querySelector('.proof-snapshot strong').textContent = name.textContent;
  var latest = document.querySelector('#latest-brief-title + .panel-feature');
  if (latest && latest.querySelector('h2')) {
    var link = document.createElement('a');
    link.className = 'proof-latest';
    link.href = latest.href;
    link.textContent = latest.querySelector('h2').textContent;
    proof.querySelector('details').appendChild(link);
  }
  var panels = document.querySelectorAll('.live-proof details, .hh-schedule');
  var wide = matchMedia('(min-width: 861px)');
  function setPanels() {
    panels.forEach(function (panel) { panel.open = wide.matches; });
  }
  setPanels();
  if (wide.addEventListener) wide.addEventListener('change', setPanels);
})();

/* RYZM home refresh: on narrow screens the dashboard opens as a summary
   (compass + current reading) so Breaking stays near the top; one button expands the full board. */
(function () {
  var dash = document.getElementById('cockpit');
  if (!dash) return;
  var mq = window.matchMedia('(max-width: 900px)');
  var btn = document.createElement('button');
  btn.type = 'button';
  btn.className = 'ck-toggle';
  btn.setAttribute('aria-controls', 'cockpit');
  dash.appendChild(btn);
  function set(summary) {
    dash.classList.toggle('is-summary', summary);
    btn.textContent = summary ? 'Open the full dashboard' : 'Show less';
    btn.setAttribute('aria-expanded', summary ? 'false' : 'true');
  }
  set(mq.matches);
  btn.addEventListener('click', function () {
    var open = dash.classList.contains('is-summary');
    set(!open);
    if (open) window.dispatchEvent(new Event('resize'));
  });
  if (mq.addEventListener) mq.addEventListener('change', function (e) { set(e.matches); });
})();
