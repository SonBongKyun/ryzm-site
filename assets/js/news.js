// The news-first home: topic chips, search, day labels, and key cards that open their row.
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
  var days = Array.prototype.slice.call(list.querySelectorAll('.n-day'));
  var chips = document.querySelectorAll('.chip');
  var box = document.getElementById('n-q');
  var more = document.getElementById('n-more');
  var none = document.getElementById('n-none');
  var keys = document.querySelector('.n-keys');
  // "All updates" and "Latest" keep the same search: ?topic=Korea&q=won
  var wide = document.querySelectorAll('a[href="/updates/"]');
  var foot = document.querySelector('.n-foot a[href="/updates/"]');
  var footText = foot ? foot.textContent : '';
  var category = 'All';
  var expanded = false;
  var text = rows.map(function (row) { 
    return [].map.call(row.querySelectorAll('strong, .n-tag, .n-src'), function (n) { return n.textContent; }).slice(0, 3).join(' ').toLowerCase();
  });

  function apply() {
    var query = box.value.trim().toLowerCase();
    var filtering = category !== 'All' || query !== '';
    var shown = 0, late = 0;
    rows.forEach(function (row, i) {
      var match = (category === 'All' || row.dataset.cat === category) && text[i].indexOf(query) !== -1;
      var held = match && !filtering && !expanded && row.classList.contains('n-late');
      row.hidden = !match || held;
      if (match && !held) shown++;
      if (held) late++;
    });
    // A day heading stays while it still has a visible row below it.
    days.forEach(function (day) {
      var next = day.nextElementSibling;
      while (next && !next.classList.contains('n-day') && next.hidden) next = next.nextElementSibling;
      day.hidden = !next || next.classList.contains('n-day');
    });
    if (more) more.hidden = late === 0;
    if (keys) keys.hidden = filtering;
    none.hidden = shown > 0;
    none.textContent = shown ? '' : 'No recent' + (category === 'All' ? '' : ' ' + category) + ' headline matches. Try another topic, or open all updates below.';
    chips.forEach(function (chip) { chip.setAttribute('aria-pressed', String(chip.dataset.cat === category)); });
    var params = new URLSearchParams(location.search);
    if (category === 'All') params.delete('topic'); else params.set('topic', category);
    if (box.value.trim()) params.set('q', box.value.trim()); else params.delete('q');
    var search = params.toString() ? '?' + params : '';
    try {  // some browsers limit how often an address may change
      if (search !== location.search) history.replaceState(history.state, '', location.pathname + search + location.hash);
    } catch (e) { /* the links below still carry the search */ }
    wide.forEach(function (a) { a.href = '/updates/' + search; });
    if (foot) foot.textContent = !filtering ? footText : 'Search all updates' +
      (box.value.trim() ? ' for "' + box.value.trim() + '"' : '') + (category === 'All' ? '' : ' in ' + category);
  }
  function readAddress() {
    var params = new URLSearchParams(location.search), topic = params.get('topic');
    // A topic without a recent headline has no chip here, but the search keeps it
    category = /^(Rates|Funding|FX|Credit|Korea|Equities|Tech|Crypto|Commodities|Policy)$/.test(topic) ? topic : 'All';
    box.value = params.get('q') || '';
  }
  chips.forEach(function (chip) {
    chip.addEventListener('click', function () { category = chip.dataset.cat; apply(); });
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
    if (row.hidden) { category = 'All'; box.value = ''; expanded = true; apply(); }
    var details = row.querySelector('details');
    if (details) details.open = true;
    row.scrollIntoView({ block: 'center' });
  }
  document.querySelectorAll('.key').forEach(function (card) {
    card.addEventListener('click', function () { setTimeout(openRow); });
  });
  window.addEventListener('hashchange', function () { route(); openRow(); });

  // Headlines are dated in Korea time, so "Today" is the Korean date for every reader.
  function label(offset) {
    return new Intl.DateTimeFormat('en-US', { month: 'short', day: 'numeric', timeZone: 'Asia/Seoul' })
      .format(new Date(Date.now() - offset * 864e5));
  }
  var names = {};
  names[label(1)] = 'Yesterday';
  names[label(0)] = 'Today';
  list.querySelectorAll('[data-day]').forEach(function (heading) {
    if (names[heading.dataset.day]) heading.textContent = names[heading.dataset.day] + ' · ' + heading.dataset.day;
  });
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
})();
