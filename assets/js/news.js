// The news-first home: topic chips, search, day labels, key cards that open their row,
// and what this reader saved, read and has not seen yet. That part stays in this browser and is never sent.
(function () {
  var list = document.querySelector('.news-list');
  if (!list) return;
  // Addresses of views that used to live on this page.
  var moved = { '#calendar': '/tools/#calendar', '#frameworks': '/articles/frameworks/' };
  function route() {
    if (moved[location.hash]) location.replace(moved[location.hash]);
  }
  route();

  var rows = Array.prototype.slice.call(list.querySelectorAll('li[data-cat]'));
  var ids = rows.map(function (row) { return row.id; });
  var days = Array.prototype.slice.call(list.querySelectorAll('.n-day'));
  var bar = document.querySelector('.n-chips');
  var box = document.getElementById('n-q');
  var more = document.getElementById('n-more');
  var none = document.getElementById('n-none');
  var keys = document.querySelector('.n-keys');
  var savedButton = document.getElementById('n-saved');
  // "All updates" and "Latest" keep the same search: ?topic=Korea&q=won
  var wide = document.querySelectorAll('a[href="/updates/"]');
  var foot = document.querySelector('.n-foot a[href="/updates/"]');
  var footText = foot ? foot.textContent : '';
  var category = 'All';
  var view = '';         // '', 'New' or 'Saved'
  var expanded = false;
  var ready = false;     // true once the address of the page has been followed

  function load(key, empty) {
    try {
      var value = JSON.parse(localStorage.getItem(key));
      return value && typeof value === 'object' && Array.isArray(value) === Array.isArray(empty) ? value : empty;
    } catch (e) { return empty; }
  }
  var failed = {};  // storage that is full or blocked: the change lasts until the page closes, or until there is room
  function keep(key, value) {
    try { localStorage.setItem(key, JSON.stringify(value)); failed[key] = false; } catch (e) { failed[key] = true; }
  }
  function parts(row) {
    return [].map.call(row.querySelectorAll('.n-tag, strong, .n-src'), function (n) { return n.textContent; }).slice(0, 3);
  }
  function el(name, cls, text) {
    var node = document.createElement(name);
    if (cls) node.className = cls;
    if (text) node.textContent = text;
    return node;
  }
  var text = rows.map(function (row) { return parts(row).join(' ').toLowerCase(); });

  // New since the last visit. A visit ends 30 minutes after the last time the page was opened, so a reload keeps the marks.
  var visit = load('ryzm-visit', {}), now = Date.now();
  var seen = Array.isArray(visit.seen) ? visit.seen : null;
  if (Array.isArray(visit.shown) && !(Math.abs(now - visit.at) < 18e5)) seen = visit.shown;
  keep('ryzm-visit', { at: now, seen: seen, shown: ids });
  var fresh = rows.filter(function (row) { return seen && seen.indexOf(row.id) < 0; });
  var line = null;
  if (fresh.length) {
    fresh.forEach(function (row) { row.classList.add('is-new'); });
    var chip = el('button', 'chip chip-new', 'New ');
    chip.type = 'button';
    chip.dataset.view = 'New';
    chip.setAttribute('aria-pressed', 'false');
    chip.appendChild(el('span', 'cnt', fresh.length === rows.length ? fresh.length + '+' : String(fresh.length)));
    bar.insertBefore(chip, bar.children[1] || null);
    var old = rows.filter(function (row) { return fresh.indexOf(row) < 0; })[0];
    if (old && old !== rows[0]) {
      line = el('li', 'n-was', 'You were here last time');
      var head = old.previousElementSibling;
      list.insertBefore(line, head && head.classList.contains('n-day') ? head : old);
    }
  }
  var chips = bar.querySelectorAll('.chip');

  // Saved headlines keep their words, because the list only holds the newest rows.
  function savedList() {
    return load('ryzm-saved', []).filter(function (s) {
      try { return s && typeof s.id === 'string' && typeof s.head === 'string' && encodeURIComponent(s.head) !== ''; } catch (e) { return false; }
    });
  }
  var saved = savedList(), added = [], dropped = [];  // the last two: changes that could not be stored yet
  function isSaved(id) { return saved.some(function (s) { return s.id === id; }); }
  function fetchSaved() {  // another tab may have changed it
    var disk = savedList();
    if (!failed['ryzm-saved']) { added = []; dropped = []; }
    saved = added.concat(disk.filter(function (s) {
      return dropped.indexOf(s.id) < 0 && !added.some(function (a) { return a.id === s.id; });
    }));
  }
  var stars = [];
  function count() {
    if (savedButton) {
      savedButton.querySelector('.cnt').textContent = saved.length;
      savedButton.setAttribute('aria-label', 'Saved headlines: ' + saved.length);
    }
    stars.forEach(function (s) { s.button.setAttribute('aria-pressed', String(isSaved(s.id))); });
  }
  function star(item) {
    var button = el('button', 'star');
    button.type = 'button';
    button.setAttribute('aria-label', 'Save: ' + item.head);
    stars.push({ id: item.id, button: button });
    if (savedButton) button.appendChild(savedButton.querySelector('svg').cloneNode(true));
    button.addEventListener('click', function () {
      fetchSaved();
      var had = isSaved(item.id);
      saved = saved.filter(function (s) { return s.id !== item.id; });
      added = added.filter(function (s) { return s.id !== item.id; });
      dropped = dropped.filter(function (id) { return id !== item.id; });
      if (had) dropped.push(item.id); else { saved.unshift(item); added.unshift(item); }
      saved = saved.slice(0, 300);
      keep('ryzm-saved', saved);
      count();  // in the Saved view the row stays until the next step, so a slip can be undone
    });
    return button;
  }
  rows.forEach(function (row) {
    var p = parts(row), day = row.previousElementSibling;
    while (day && !day.classList.contains('n-day')) day = day.previousElementSibling;
    row.appendChild(star({ id: row.id, tag: p[0], head: p[1], src: p[2] || '', day: day ? day.querySelector('[data-day]').dataset.day : '' }));
  });
  // Saved rows that have left the list open the full archive with their headline as the search.
  function archived(s) {
    var row = el('li', 'n-kept'), cells = el('div', 'n-line'), title = el('strong'), link = el('a', '', s.head);
    link.href = '/updates/?q=' + encodeURIComponent(s.head);
    title.appendChild(link);
    cells.appendChild(el('time', '', String(s.day || '')));
    cells.appendChild(el('span', 'n-tag', String(s.tag || '')));
    cells.appendChild(title);
    cells.appendChild(el('span', 'n-src', String(s.src || '')));
    row.appendChild(cells);
    row.appendChild(star(s));
    row.hidden = true;
    row.dataset.saved = s.id;
    return row;
  }
  var kept = [], keptDay = null;
  function showArchived() {
    saved.forEach(function (s) {
      if (ids.indexOf(s.id) >= 0 || kept.some(function (row) { return row.dataset.saved === s.id; })) return;
      if (!keptDay) {
        keptDay = el('li', 'n-day n-kept-day');
        keptDay.appendChild(el('h2', '', 'Saved earlier'));
        keptDay.hidden = true;
        list.appendChild(keptDay);
      }
      kept.push(archived(s));
      list.appendChild(kept[kept.length - 1]);
    });
  }
  showArchived();
  count();

  // A headline that was opened turns quiet after it is closed.
  function readList() { return load('ryzm-read', []).filter(function (id) { return typeof id === 'string'; }); }
  function note(row, words) {  // the color of a row in words, for a screen reader
    var line = row.querySelector('.n-line'), said = line.querySelector('.n-state') || line.appendChild(el('span', 'sr-only n-state'));
    said.textContent = words;
  }
  function quiet(row) { row.classList.add('read'); note(row, 'Read'); }
  var read = readList();
  fresh.forEach(function (row) { note(row, 'New'); });
  rows.forEach(function (row) {
    if (read.indexOf(row.id) >= 0) quiet(row);
    var details = row.querySelector('details');
    if (details) details.addEventListener('toggle', function () {
      if (!details.open) { if (read.indexOf(row.id) >= 0) quiet(row); return; }
      if (read.indexOf(row.id) >= 0) return;
      var disk = readList();  // with what another tab opened, oldest first
      read = disk.concat(read.filter(function (id) { return disk.indexOf(id) < 0; }), row.id).slice(-400);
      keep('ryzm-read', read);
    });
  });
  window.addEventListener('storage', function (e) {
    if (e.key !== 'ryzm-saved') return;
    var before = saved;
    fetchSaved();
    showArchived();
    count();
    var same = before.length === saved.length && before.every(function (s) { return isSaved(s.id); });
    if (view === 'Saved' && !same) apply();
  });

  function apply() {
    var query = box.value.trim().toLowerCase();
    var filtering = view !== '' || category !== 'All' || query !== '';
    var shown = 0, late = 0;
    rows.forEach(function (row, i) {
      var inView = view === 'New' ? fresh.indexOf(row) >= 0 : view === 'Saved' ? isSaved(row.id) : category === 'All' || row.dataset.cat === category;
      var match = inView && text[i].indexOf(query) !== -1;
      var held = match && !filtering && !expanded && row.classList.contains('n-late');
      row.hidden = !match || held;
      if (match && !held) shown++;
      if (held) late++;
    });
    var earlier = 0;
    kept.forEach(function (row) {
      row.hidden = view !== 'Saved' || !isSaved(row.dataset.saved) || parts(row).join(' ').toLowerCase().indexOf(query) === -1;
      if (!row.hidden) earlier++;
    });
    if (keptDay) keptDay.hidden = earlier === 0;
    shown += earlier;
    // A day heading stays while it still has a visible row below it. The time zone button stands in the first one.
    var first = null;
    days.forEach(function (day) {
      var next = day.nextElementSibling;
      while (next && !next.classList.contains('n-day') && (next.hidden || !next.dataset.cat)) next = next.nextElementSibling;
      day.hidden = !next || next.classList.contains('n-day');
      if (!day.hidden && !first) first = day;
    });
    if (zone && first && zone.parentNode !== first) first.appendChild(zone);
    if (line) {
      var below = line.nextElementSibling;
      while (below && !below.dataset.cat) below = below.nextElementSibling;
      line.hidden = filtering || !below || below.hidden;
    }
    document.body.classList.toggle('filtering', filtering);
    if (more) more.hidden = late === 0;
    if (keys) keys.hidden = filtering;
    none.hidden = shown > 0;
    none.textContent = shown ? '' : view === 'Saved' ? (query ? 'No saved headline matches.' : 'Nothing saved yet. The star on a headline keeps it here, in this browser only.') :
      view === 'New' ? 'No new headline matches.' :
      'No recent' + (category === 'All' ? '' : ' ' + category) + ' headline matches. Try another topic, or open all updates below.';
    chips.forEach(function (chip) { chip.setAttribute('aria-pressed', String(view ? chip.dataset.view === view : chip.dataset.cat === category)); });
    if (savedButton) savedButton.setAttribute('aria-pressed', String(view === 'Saved'));
    var params = new URLSearchParams(location.search);
    if (category === 'All') params.delete('topic'); else params.set('topic', category);
    if (box.value.trim()) params.set('q', box.value.trim()); else params.delete('q');
    var search = params.toString() ? '?' + params : '';
    // A row that the reader has just filtered away must not come back with a reload.
    var target = ready && /^#n-\w+$/.test(location.hash) && document.getElementById(location.hash.slice(1));
    var hash = target && target.hidden ? '' : location.hash;
    try {  // some browsers limit how often an address may change
      if (search !== location.search || hash !== location.hash) history.replaceState(history.state, '', location.pathname + search + hash);
    } catch (e) { /* the links below still carry the search */ }
    wide.forEach(function (a) { a.href = '/updates/' + search; });
    if (foot) foot.textContent = category === 'All' && !query ? footText : 'Search all updates' +
      (box.value.trim() ? ' for "' + box.value.trim() + '"' : '') + (category === 'All' ? '' : ' in ' + category);
  }
  function readAddress() {
    var params = new URLSearchParams(location.search), topic = params.get('topic');
    // A topic without a recent headline has no chip here, but the search keeps it
    category = /^(Rates|Funding|FX|Credit|Korea|Equities|Tech|Crypto|Commodities|Policy)$/.test(topic) ? topic : 'All';
    box.value = params.get('q') || '';
  }
  // A second click on New or Saved goes back to every headline.
  function show(name) { view = view === name ? '' : name; category = 'All'; apply(); }
  chips.forEach(function (chip) {
    chip.addEventListener('click', function () {
      if (chip.dataset.view) return show(chip.dataset.view);
      view = '';
      category = chip.dataset.cat;
      apply();
    });
  });
  if (savedButton) savedButton.addEventListener('click', function () { show('Saved'); });
  document.querySelectorAll('.n-topics button').forEach(function (button) {
    button.addEventListener('click', function () {
      view = '';
      category = 'All';
      box.value = button.dataset.q;
      apply();
      window.scrollTo(0, 0);
      box.focus({ preventScroll: true });  // the button is gone now
    });
  });
  box.addEventListener('input', apply);
  if (more) more.addEventListener('click', function () {
    var first = list.querySelector('li[data-cat].n-late');
    expanded = true;
    apply();
    var target = first && (first.querySelector('summary') || first);
    if (target) target.focus({ preventScroll: true });
  });

  function openRow() {
    var row = /^#n-\w+$/.test(location.hash) && document.getElementById(location.hash.slice(1));
    if (!row) return;
    if (row.hidden) { category = 'All'; view = ''; box.value = ''; expanded = true; apply(); }
    var details = row.querySelector('details');
    if (details) details.open = true;
    row.scrollIntoView({ block: 'center' });
  }
  document.querySelectorAll('.key').forEach(function (card) {
    card.addEventListener('click', function () { setTimeout(openRow); });
  });
  window.addEventListener('hashchange', function () { route(); openRow(); });

  // Headlines are dated in Korea time, so "Today" is the Korean date for every reader who does not ask for the own clock.
  function dayName(date, place) {
    return new Intl.DateTimeFormat('en-US', { month: 'short', day: 'numeric', timeZone: place }).format(date);
  }
  function label(name, place) {
    var before = new Date();
    if (place) before = new Date(Date.now() - 864e5); else before.setDate(before.getDate() - 1);  // a day of 23 or 25 hours
    return name === dayName(new Date(), place) ? 'Today · ' + name : name === dayName(before, place) ? 'Yesterday · ' + name : name;
  }
  days.forEach(function (day) {
    var heading = day.querySelector('[data-day]');
    heading.textContent = label(heading.dataset.day, 'Asia/Seoul');
  });

  // The same list on the reader's own clock: other times, and other days where midnight falls elsewhere.
  var zone = null, own = false, korea = days.map(function (day) { return { day: day, row: day.nextElementSibling }; }), local = null;
  var times = rows.map(function (row) { var t = row.querySelector('.n-line time'); return { node: t, korea: t.textContent, date: new Date(t.getAttribute('datetime') || NaN) }; });
  var cards = [].map.call(document.querySelectorAll('.keys .key'), function (card) {
    return { node: card.querySelector('time'), korea: card.querySelector('time') && card.querySelector('time').textContent, at: ids.indexOf(card.hash.slice(1)) };
  });
  function clockOf(date) { return ('0' + date.getHours()).slice(-2) + ':' + ('0' + date.getMinutes()).slice(-2); }
  function setClock(mine) {
    own = mine;
    if (mine && !local) {
      var last = '';
      local = [];
      rows.forEach(function (row, i) {
        var name = dayName(times[i].date);
        if (name === last) return;
        last = name;
        var day = el('li', 'n-day'), heading = el('h2', '', label(name));
        heading.dataset.day = name;
        day.appendChild(heading);
        local.push({ day: day, row: row });
      });
    }
    days.forEach(function (day) { day.remove(); });
    days = (mine ? local : korea).map(function (group) {
      list.insertBefore(group.day, group.row);
      return group.day;
    });
    times.forEach(function (t) { t.node.textContent = mine ? clockOf(t.date) : t.korea; });
    cards.forEach(function (card) {
      if (!card.node || card.at < 0) return;
      var date = times[card.at].date;
      card.node.textContent = !mine ? card.korea : dayName(date) === dayName(times[0].date) ? clockOf(date) : dayName(date);
    });
    zone.textContent = mine ? 'Your time' : 'Korea time';
    zone.setAttribute('aria-label', mine ? 'Times are on your clock. Switch to Korea time' : 'Times are Korea time. Switch to your own clock');
    keep('ryzm-clock', { own: mine });
  }
  if (times.every(function (t) { return !isNaN(t.date); }) && times.some(function (t) { return clockOf(t.date) !== t.korea; })) {
    zone = el('button', 'n-zone', 'Korea time');
    zone.type = 'button';
    zone.addEventListener('click', function () { setClock(!own); apply(); zone.focus({ preventScroll: true }); });
    setClock(load('ryzm-clock', {}).own === true);
  }

  // Back to the top, once the first headlines are out of sight
  var up = el('button', 'n-up');
  up.type = 'button';
  up.hidden = true;
  up.setAttribute('aria-label', 'Back to the top');
  up.innerHTML = '<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 19V5M6 11l6-6 6 6"/></svg>';
  up.addEventListener('click', function () {
    var logo = document.querySelector('header .logo');
    if (logo) logo.focus({ preventScroll: true });  // this button is about to go
    window.scrollTo({ top: 0, behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' });
  });
  document.body.appendChild(up);
  window.addEventListener('scroll', function () { up.hidden = window.scrollY < 1200; }, { passive: true });

  // A short note closes on a click elsewhere or on Escape.
  function closeNotes(e) {
    document.querySelectorAll('.info[open]').forEach(function (d) {
      if (e.key === 'Escape' || (e.type === 'click' && !d.contains(e.target))) d.open = false;
    });
  }
  document.addEventListener('click', closeNotes);
  document.addEventListener('keydown', closeNotes);

  // Prices that do not fit: a button beside them moves the row, and turns back at the end.
  var prices = document.getElementById('n-ticker'), next = document.getElementById('tk-more');
  function priceEnd(measure) {
    if (measure) next.hidden = true;
    var rest = prices.scrollWidth - prices.clientWidth, back = prices.scrollLeft > rest - 8;
    if (measure) next.hidden = rest < 8;  // measured again on load and on a new width, not while the row moves
    next.classList.toggle('back', back);
    next.setAttribute('aria-label', back ? 'Back to the first price' : 'Show more prices');
  }
  if (prices && next) {
    next.addEventListener('click', function () {
      var calm = matchMedia('(prefers-reduced-motion: reduce)').matches;
      prices.scrollTo({ left: next.classList.contains('back') ? 0 : prices.scrollLeft + prices.clientWidth * .8, behavior: calm ? 'auto' : 'smooth' });
    });
    prices.addEventListener('scroll', function () { priceEnd(false); }, { passive: true });
    window.addEventListener('resize', function () { priceEnd(true); });
    window.addEventListener('load', function () { priceEnd(true); });
    priceEnd(true);
  }
  readAddress();
  apply();
  openRow();
  ready = true;
})();
