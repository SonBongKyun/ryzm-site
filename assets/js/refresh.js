// Show the latest published brief and adapt the disclosures to the viewport.
(function () {
  var proof = document.querySelector('.live-proof');
  if (!proof) return;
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
    if (open) dash.dispatchEvent(new Event('dashboard-open'));
  });
  if (mq.addEventListener) mq.addEventListener('change', function (e) { set(e.matches); });
})();

(function () {
  var breaking = document.getElementById('breaking');
  var more = document.getElementById('breaking-more');
  if (!breaking || !more) return;
  var total = breaking.querySelectorAll('.breaking-list > li').length;
  var narrow = window.matchMedia('(max-width: 900px)');
  function updateLimit() { more.hidden = total <= (narrow.matches ? 4 : 6); }
  updateLimit();
  if (narrow.addEventListener) narrow.addEventListener('change', updateLimit);
  more.textContent = 'Show all ' + total + ' headlines';
  more.addEventListener('click', function () { breaking.classList.add('expanded'); });
})();

// Both the standalone HTML and the home tab use the publisher's original cards.
(function () {
  var feed = document.querySelector('#feed .feed');
  if (!feed) return;
  var filters = document.querySelectorAll('#feed .filter-btn');
  var category = 'All';
  var box = document.getElementById('feed-q');     // only on /updates/
  var count = document.getElementById('feed-count');
  var root = document.getElementById('feed');
  var month = (root && root.dataset.month) || '';   // set on /updates/2026-12/, empty on /updates/
  var others = document.querySelectorAll('.sec-tabs a[href="/"], .feed-months a:not([aria-current]), .feed-onward a');
  others.forEach(function (a) { a.home = a.getAttribute('href').split('#'); });
  var waiting = month ? [] : Array.prototype.slice.call(document.querySelectorAll('.feed-months a[data-month]:not([data-here])'));
  var state = '';                                   // of the older months: '', 'loading' or 'failed'
  // The same address as the news home: ?topic=Korea&q=won
  if (box) {
    ask();
    box.addEventListener('input', filter);
    window.addEventListener('popstate', function () { ask(); filter(); });
  }
  function ask() {
    var asked = new URLSearchParams(location.search);
    category = 'All';
    filters.forEach(function (button) { if (button.dataset.cat === asked.get('topic')) category = asked.get('topic'); });
    box.value = asked.get('q') || '';
  }
  function text(card) {
    if (card.searchText === undefined) {
      card.searchText = Array.prototype.map.call(card.querySelectorAll('h3, .tag, .source, .summary'), function (n) { return n.textContent; }).join(' ').toLowerCase();
    }
    return card.searchText;
  }
  function filter() {
    var words = box ? box.value.trim() : '';
    var query = words.toLowerCase();
    var shown = 0;
    filters.forEach(function (button) {
      var active = button.dataset.cat === category;
      button.classList.toggle('active', active);
      button.setAttribute('aria-pressed', String(active));
    });
    feed.querySelectorAll('.card').forEach(function (card) {
      var hide = (category !== 'All' && card.dataset.cat !== category) || (query !== '' && text(card).indexOf(query) === -1);
      card.classList.toggle('is-hidden', hide);
      if (!hide) shown++;
    });
    feed.querySelectorAll('.feed-day').forEach(function (day) {  // a day without a match keeps no heading
      var next = day.nextElementSibling;
      while (next && next.classList.contains('card') && next.classList.contains('is-hidden')) next = next.nextElementSibling;
      day.hidden = !next || !next.classList.contains('card');
    });
    if (!box) return;
    var params = new URLSearchParams(location.search);
    if (category === 'All') params.delete('topic'); else params.set('topic', category);
    if (words) params.set('q', words); else params.delete('q');
    var search = params.toString() ? '?' + params : '';
    try {  // some browsers limit how often an address may change
      if (search !== location.search) history.replaceState(history.state, '', location.pathname + search + location.hash);
    } catch (e) { /* the links below still carry the search */ }
    others.forEach(function (a) { a.href = a.home[0] + search + (search || !a.home[1] ? '' : '#' + a.home[1]); });
    var narrowed = category !== 'All' || words !== '';
    root.classList.toggle('is-narrowed', narrowed);
    count.hidden = !narrowed;
    count.textContent = (shown ? shown + (shown === 1 ? ' update' : ' updates') : 'No update') +
      (words ? ' for "' + words + '"' : '') + (category === 'All' ? '' : ' on ' + category) + (month ? ' in ' + label(document.querySelector('.feed-months [aria-current]')) + '.'
        : !waiting.length ? (loaded ? '. Every month searched.' : '.') : loaded ? '. Searched back to ' + label(done) + '.' : '. Latest days only.');
    if (!narrowed) return;
    if (month) { if (words) count.append(' ', linkTo('/updates/' + search, 'Search the other months')); }
    else if (state === 'loading') count.append(' Reading older months...');
    else if (state === 'failed') count.append(' Older months did not load. ', button('Try again', older));
    else if (waiting.length && words && (loaded < 3 || !shown)) older();  // further back only when nothing was found
    else if (waiting.length) count.append(' ', button('Show ' + label(waiting[0]) + ' too', older));
  }

  function label(a) { return a.firstChild.textContent.trim(); }
  function linkTo(href, text) {
    var a = document.createElement('a');
    a.href = href; a.textContent = text;
    return a;
  }
  function button(text, act) {
    var b = document.createElement('button');
    b.type = 'button'; b.textContent = text;
    b.addEventListener('click', act);
    return b;
  }

  // A search on /updates/ reads the month pages too, newest first. Their days go below the ones already here.
  var loaded = 0, done, held = false;
  function older() {
    if (state === 'loading' || !waiting.length) return;
    if (!window.fetch) { state = 'failed'; return; }
    var next = waiting[0];
    held = held || count.contains(document.activeElement);
    state = 'loading';
    var stop = window.AbortController ? new AbortController() : null;
    var timer = setTimeout(function () { if (stop) stop.abort(); }, 15000);
    fetch(next.home[0], stop ? { signal: stop.signal } : {}).then(function (response) {
      if (!response.ok) throw new Error('Month unavailable');
      return response.text();
    }).then(function (html) {
      var doc = new DOMParser().parseFromString(html, 'text/html');
      var nodes = doc.querySelectorAll('#feed .feed > [id]');
      var cards = doc.querySelectorAll('#feed[data-month="' + next.dataset.month + '"] .feed > .card[id]').length;
      var size = doc.querySelector('.feed-months [aria-current] span');  // the page says how many updates it holds
      if (!cards || !size || cards !== +size.textContent) throw new Error('Missing updates');
      var more = document.createDocumentFragment();
      nodes.forEach(function (node) { if (!document.getElementById(node.id)) { node.classList.add('is-older'); more.appendChild(node); } });
      feed.appendChild(more);
      waiting.shift(); loaded++; done = next; state = '';
    }).catch(function () { state = 'failed'; }).then(function () {
      clearTimeout(timer);
      filter();
      if (!held || state === 'loading') return;
      held = false;
      if (document.activeElement && document.activeElement !== document.body) return;  // the reader went on, to the search box for example
      count.tabIndex = -1;  // the button that was pressed is gone, so the keyboard stays at the new text
      (count.querySelector('button') || count).focus();
    });
    filter();
  }

  filters.forEach(function (button) {
    button.addEventListener('click', function () {
      category = button.dataset.cat;
      filter();
    });
  });
  filter();
  document.querySelectorAll('.feed-months .active, #feed .filter-btn.active').forEach(function (on) {  // on a phone these rows scroll sideways
    var row = on.parentNode;
    if (row.scrollWidth > row.clientWidth) row.scrollLeft = on.offsetLeft - row.offsetLeft - 16;
  });

  var link = document.querySelector('[data-feed-link]');
  if (!link || !window.fetch) return;
  var url = link.href;
  document.querySelectorAll('[data-feed-link]').forEach(function (a) { a.href = '#feed'; });
  var status = document.getElementById('feed-status');
  var pending = false;
  async function loadFeed() {
    if (location.hash !== '#feed' || pending || feed.childElementCount) return;
    pending = true;
    status.hidden = false;
    status.textContent = 'Loading updates...';
    var timer;
    try {
      var controller = new AbortController();
      var deadline = new Promise(function (_, reject) {
        timer = setTimeout(function () { reject(new Error('Feed timeout')); controller.abort(); }, 10000);
      });
      var body = fetch(url, { signal: controller.signal }).then(function (response) {
        if (!response.ok) throw new Error('Feed unavailable');
        return response.text();
      });
      var html = await Promise.race([body, deadline]);
      var doc = new DOMParser().parseFromString(html, 'text/html');
      var cards = doc.querySelectorAll('#feed .feed > article.card');
      if (!cards.length) throw new Error('Missing updates');
      var fragment = document.createDocumentFragment();
      cards.forEach(function (card) { fragment.appendChild(card); });
      feed.appendChild(fragment);
      filter();
      status.hidden = true;
    } catch {
      var retry = document.createElement('button');
      retry.type = 'button';
      retry.textContent = 'Try again';
      retry.addEventListener('click', loadFeed);
      var fallback = document.createElement('a');
      fallback.href = url;
      fallback.textContent = 'Open all updates';
      status.textContent = 'Could not load updates. ';
      status.append(retry, ' ', fallback);
    } finally {
      clearTimeout(timer);
      pending = false;
    }
  }
  window.addEventListener('hashchange', loadFeed);
  loadFeed();
})();

// Keep the reserved photo boxes, but fetch below-the-fold backgrounds on approach.
(function () {
  if (!document.documentElement.classList.contains('defer-photos')) return;
  var observer = new IntersectionObserver(function (entries) {
    entries.forEach(function (entry) {
      if (!entry.isIntersecting) return;
      entry.target.classList.add('photo-ready');
      observer.unobserve(entry.target);
    });
  }, { rootMargin: '400px' });
  document.querySelectorAll('.hh-recap, .panel-feature, .feat-item, .fw-card').forEach(function (node) {
    observer.observe(node);
  });
})();
