// Optional integration test. Serve the built tree locally, then run with
// playwright-core and Chromium installed: node scripts/tests/home_browser.cjs http://127.0.0.1:8000
const assert = require('node:assert/strict');
const { chromium } = require('playwright-core');
const baseURL = process.argv[2] || 'http://127.0.0.1:8000';
const FIRST = 20;

async function checkDial(page) {
  await page.goto('/regime-dial/', { waitUntil: 'domcontentloaded' });
  await page.locator('#cockpit').scrollIntoViewIfNeeded();
  await page.locator('#cockpit.is-ready').waitFor();
  await page.evaluate(() => document.fonts.ready);
  const metrics = await page.evaluate(() => {
    const label = document.querySelector('.cmp-ghost-t');
    const box = label.getBBox(), view = label.ownerSVGElement.viewBox.baseVal;
    function luminance(rgb) {
      const [r, g, b] = rgb.match(/\d+/g).slice(0, 3).map(n => n / 255)
        .map(n => n <= 0.04045 ? n / 12.92 : ((n + 0.055) / 1.055) ** 2.4);
      return 0.2126 * r + 0.7152 * g + 0.0722 * b;
    }
    const contrasts = ['regime-name', 'ro-rates', 'ro-liq'].map(id => {
      const node = document.getElementById(id);
      let bg = node;
      while (getComputedStyle(bg).backgroundColor === 'rgba(0, 0, 0, 0)') bg = bg.parentElement;
      const [low, high] = [getComputedStyle(node).color, getComputedStyle(bg).backgroundColor].map(luminance).sort((a, b) => a - b);
      return (high + .05) / (low + .05);  // the site is dark on light since the cream theme
    });
    return { contrasts, left: box.x - view.x, right: view.x + view.width - box.x - box.width };
  });
  assert(metrics.left >= 0 && metrics.right >= 0, JSON.stringify(metrics));
  assert(metrics.contrasts.every(c => c >= 4.5), JSON.stringify(metrics));
  await page.locator('#scenario-pills button').nth(1).click();
  await page.locator('#cockpit.is-sim').waitFor();
  await page.locator('#ck-reset').click();
  await page.locator('#cockpit.is-sim').waitFor({ state: 'detached' });
}

// A reader who comes back: what is new, what was saved, the names in the news and the reader's own clock.
async function checkReturn(browser, width) {
  const context = await browser.newContext({ baseURL, viewport: { width, height: 844 }, timezoneId: 'America/New_York' });
  const page = await context.newPage();
  const errors = [];
  page.setDefaultTimeout(9000);
  page.on('pageerror', err => errors.push(err.message));
  const rows = page.locator('.news-list li[data-cat]'), shown = page.locator('.news-list li[data-cat]:visible');
  await page.goto('/');
  assert.equal(await page.locator('.is-new, .chip-new, .n-was').count(), 0, 'a first visit has nothing new');
  assert.equal(await page.locator('.n-ours:visible').count(), 1);
  const ids = await rows.evaluateAll(nodes => nodes.map(n => n.id));
  const setVisit = visit => page.evaluate(v => localStorage.setItem('ryzm-visit', JSON.stringify(v)), visit);
  const hour = 36e5, now = await page.evaluate(() => Date.now());

  // Three rows came in since the visit an hour ago. A reload in the same visit keeps the marks.
  await setVisit({ at: now - hour, seen: null, shown: ids.slice(3) });
  for (let i = 0; i < 2; i++) {
    await page.reload();
    assert.deepEqual(await page.locator('.is-new').evaluateAll(nodes => nodes.map(n => n.id)), ids.slice(0, 3));
  }
  assert(await page.locator('.n-was').isVisible());
  await page.locator('.chip-new').click();
  assert.equal(await shown.count(), 3);
  assert.equal(await page.locator('.n-was').isVisible(), false);
  await page.locator('.chip-new').click();
  assert.equal(await shown.count(), Math.min(FIRST, ids.length));

  // Broken or foreign data in the browser never stops the page.
  for (const bad of ['{', '[]', '"x"', 'null', '{"at":"x","shown":[null]}', '[null,3,{"id":7}]', '[{"id":"n-1","head":"\\ud800"}]']) {
    await page.evaluate(v => ['visit', 'saved', 'read', 'clock'].forEach(k => localStorage.setItem('ryzm-' + k, v)), bad);
    await page.reload();
    assert.equal(await rows.count(), ids.length, bad);
    assert.equal(await page.locator('#n-saved .cnt').innerText(), '0', bad);
  }
  await page.evaluate(() => localStorage.clear());
  await page.reload();

  // Saved rows stay after they leave the list, as plain text and with a way back to the archive.
  await page.locator('#n-saved').click();
  assert.match(await page.locator('#n-none').innerText(), /^Nothing saved yet/);
  await page.locator('#n-saved').click();
  await page.locator('.star:visible').nth(1).click();
  await page.evaluate(() => {
    const all = JSON.parse(localStorage.getItem('ryzm-saved'));
    localStorage.setItem('ryzm-saved', JSON.stringify(all.concat({ id: 'n-gone', tag: 'Korea', head: 'Old <img src=x onerror=alert(1)> & news', src: 'Wire', day: 'Dec 1' })));
  });
  await page.reload();
  assert.equal(await page.locator('#n-saved .cnt').innerText(), '2');
  assert.equal(await page.locator('.n-kept:visible').count(), 0);
  await page.locator('#n-saved').click();
  assert.deepEqual(await shown.evaluateAll(nodes => nodes.map(n => n.id)), [ids[1]]);
  assert.equal(await page.locator('.n-kept img').count(), 0);
  assert.equal(new URL(await page.locator('.n-kept a').evaluate(a => a.href)).searchParams.get('q'), 'Old <img src=x onerror=alert(1)> & news');
  await page.locator('.n-kept .star').click();
  assert.equal(await page.locator('#n-saved .cnt').innerText(), '1');
  assert(await page.locator('.n-kept').isVisible(), 'a slip can be undone');
  await page.locator('#n-q').fill('a');
  assert.equal(await page.locator('.n-kept:visible').count(), 0);
  await page.locator('#n-q').fill('');

  // Two tabs show the same stars, and neither forgets what the other one read.
  const other = await context.newPage();
  await other.goto('/');
  const before2 = await shown.count();  // still in the Saved view
  await other.locator('.star:visible').first().click();
  await page.waitForFunction(() => document.querySelector('#n-saved .cnt').textContent === '2');
  assert.equal(await shown.count(), before2 + 1, 'the open Saved view takes in a star from another tab');
  await page.locator('#n-saved').click();
  await other.locator('.news-list summary').first().click();
  await other.waitForFunction(() => JSON.parse(localStorage.getItem('ryzm-read') || '[]').length === 1);
  await page.evaluate(() => localStorage.setItem('ryzm-read', JSON.stringify(JSON.parse(localStorage.getItem('ryzm-read')).concat('n-newer'))));
  await page.locator('.news-list summary:visible').nth(3).click();
  await page.waitForFunction(() => JSON.parse(localStorage.getItem('ryzm-read')).length === 3);
  const long = Array.from({ length: 399 }, (_, i) => 'n-old' + i);
  await other.evaluate(ids => localStorage.setItem('ryzm-read', JSON.stringify(ids)), long);
  await other.locator('.news-list summary:visible').nth(1).click();
  await other.waitForFunction(() => JSON.parse(localStorage.getItem('ryzm-read')).length === 400);
  await page.locator('.news-list summary:visible').nth(5).click();
  const kept = await page.evaluate(() => new Promise(done => setTimeout(() => done(JSON.parse(localStorage.getItem('ryzm-read'))), 200)));
  assert(kept.length === 400 && kept.includes(ids[1]) && !kept.includes('n-old0'), 'the oldest go first, never what was just read');
  await page.locator('#n-saved').click();
  const listed = await shown.count();
  await other.locator('.star:visible').first().click();
  await page.waitForFunction(() => document.querySelector('#n-saved .cnt').textContent === '1');
  assert.equal(await shown.count(), listed - 1, 'a star removed in another tab leaves the open Saved view');
  await page.locator('#n-saved').click();
  await other.close();
  await page.waitForFunction(() => document.querySelector('#n-saved .cnt').textContent === '1');

  // Without room to store, a star still works until the page closes.
  const full = await browser.newPage({ baseURL });
  await full.addInitScript(() => { const real = Storage.prototype.setItem; window.room = () => { Storage.prototype.setItem = real; }; Storage.prototype.setItem = () => { throw new Error('full'); }; });
  await full.goto('/');
  for (const [n, want] of [[0, '1'], [1, '2'], [0, '1']]) {
    await full.locator('.star:visible').nth(n).click();
    assert.equal(await full.locator('#n-saved .cnt').innerText(), want);
  }
  // Once there is room again, what another tab saved meanwhile stays, and so does what was starred here.
  await full.evaluate(() => { window.room(); localStorage.setItem('ryzm-saved', JSON.stringify([{ id: 'n-far', head: 'Far' }])); });
  await full.locator('.star:visible').nth(2).click();
  assert.equal(await full.evaluate(() => JSON.parse(localStorage.getItem('ryzm-saved')).length), 3);
  await full.evaluate(() => localStorage.setItem('ryzm-saved', '[]'));  // all removed in another tab
  await full.locator('.star:visible').nth(4).click();
  assert.equal(await full.locator('#n-saved .cnt').innerText(), '1');
  await full.close();

  // A row opened from its address stays away after the reader filters it out.
  await page.goto('/#' + ids[ids.length - 1]);
  assert(await page.locator('#' + ids[ids.length - 1]).isVisible());
  await page.locator('#n-q').fill('no such headline zzz');
  await page.reload();
  assert.equal(await shown.count(), 0);
  await page.goto('/');
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), width);
  await page.reload();
  assert.equal(await page.locator('.n-kept').count(), 0);

  // A name in the news shows as many rows as it says.
  for (let i = 0; i < await page.locator('.n-topics button').count(); i++) {
    const name = page.locator('.n-topics button').nth(i), said = Number(await name.locator('i').innerText());
    await name.click();
    assert.equal(await shown.count(), said, 'topic ' + i);
    await page.locator('#n-q').fill('');
  }

  // The reader's own clock: the same moments, other hours and days, and back again.
  const read = () => rows.evaluateAll(nodes => nodes.map(n => n.querySelector('time').textContent));
  const list = () => page.locator('.news-list > li').evaluateAll(nodes => nodes.map(n => n.dataset.cat ? n.id : n.className + n.textContent.replace(/(Your|Korea) time/, '')));
  const korea = await read(), before = await list();
  await page.locator('.n-zone').click();
  const own = await read(), dates = await rows.evaluateAll(nodes => nodes.map(n => n.querySelector('time').getAttribute('datetime')));
  dates.forEach((date, i) => assert.equal(own[i], new Intl.DateTimeFormat('en-GB', { hour: '2-digit', minute: '2-digit', timeZone: 'America/New_York' }).format(new Date(date)), date));
  assert.equal(await page.locator('.n-zone').innerText(), 'Your time');
  await page.reload();
  assert.deepEqual(await read(), own);
  await page.locator('.n-zone').click();
  assert.deepEqual(await read(), korea);
  assert.deepEqual(await list(), before);
  assert.deepEqual(errors, []);
  await context.close();

  const seoul = await browser.newContext({ baseURL, viewport: { width, height: 844 }, timezoneId: 'Asia/Seoul' });
  const home = await seoul.newPage();
  await home.goto('/');
  assert.equal(await home.locator('.n-zone').count(), 0, 'no clock button where it would change nothing');
  await seoul.close();
  console.log(width, 'new, saved, names in the news and own clock OK');
}

async function checkHome(browser, width) {
  const height = 844;
  const page = await browser.newPage({ baseURL, viewport: { width, height } });
  const errors = [];
  page.setDefaultTimeout(9000);
  page.on('pageerror', err => errors.push(err.message));
  const quotes = [];
  page.on('request', r => { if (r.url().includes('tradingview')) quotes.push(r.url()); });
  await page.goto('/', { waitUntil: 'load' });
  const rows = page.locator('.news-list li[data-cat]'), shown = page.locator('.news-list li[data-cat]:visible');
  const days = page.locator('.news-list .n-day:visible');
  const total = await rows.count();
  const wide = () => page.evaluate(() => document.documentElement.scrollWidth);
  assert.equal(await wide(), width);

  // News is on the first screen: key cards, and on a computer the list as well.
  const top = async sel => (await page.locator(sel).first().boundingBox()).y;
  // On a phone the one-line introduction and the names in the news stand above it, and the list must start on the same screen.
  assert(await top('.key') < (width < 900 ? 420 : 320), 'key news starts at ' + await top('.key'));
  assert(await top('.news-list li[data-cat]') < height, 'headlines start at ' + await top('.news-list li[data-cat]'));
  assert.equal(await shown.count(), Math.min(FIRST, total));
  if (total > FIRST) {
    await page.locator('#n-more').click();
    assert.equal(await shown.count(), total);
    assert.equal(await page.locator('#n-more').isVisible(), false);
    assert.equal(await page.evaluate(() => document.activeElement.closest('li[data-cat]') ===
      document.querySelectorAll('.news-list li[data-cat]')[20]), true, 'focus goes to the first new row');
  }

  // Each topic shows exactly its rows, and only days that still have a row.
  const cats = await rows.evaluateAll(nodes => nodes.map(n => n.dataset.cat));
  for (const chip of await page.locator('.chip').all()) {
    await chip.click();
    const cat = await chip.getAttribute('data-cat');
    assert.equal(await chip.getAttribute('aria-pressed'), 'true');
    assert.equal(await page.locator('.chip[aria-pressed="true"]').count(), 1);
    assert.deepEqual(await shown.evaluateAll(nodes => nodes.map(n => n.dataset.cat)),
      cats.filter(c => cat === 'All' || c === cat));
    assert.equal(await page.locator('.n-keys').isVisible(), cat === 'All');
    assert.equal(await page.evaluate(() => [...document.querySelectorAll('.n-day')].filter(d => !d.hidden).every(d => {
      let n = d.nextElementSibling;
      while (n && !n.classList.contains('n-day')) { if (!n.hidden && n.dataset.cat) return true; n = n.nextElementSibling; }
      return false;
    })), true);
    assert.equal(await wide(), width, cat);
  }
  await page.locator('.chip[data-cat="All"]').click();
  const word = (await rows.last().locator('strong').innerText()).split(' ').slice(0, 4).join(' ');
  await page.locator('#n-q').fill(word.toUpperCase());
  assert(await shown.count() >= 1 && await shown.count() < total, word);
  await page.locator('#n-q').fill('no such headline zzz');
  assert.equal(await shown.count() + await days.count(), 0);
  assert(await page.locator('#n-none').isVisible());
  await page.locator('#n-q').fill('');
  assert.equal(await shown.count(), total);
  assert.equal(await page.locator('#n-none').isVisible(), false);

  // A row opens in place. A key card opens its own row, also on the second click.
  const details = page.locator('.news-list details');
  await details.first().locator('summary').click();
  assert.equal(await details.first().evaluate(d => d.open), true);
  await details.first().locator('summary').click();
  for (const card of await page.locator('.key').all()) {
    const id = (await card.getAttribute('href')).slice(1);
    const row = page.locator('#' + id);
    assert.equal(await row.locator('strong').first().innerText(), await card.locator('strong').innerText());
    for (let i = 0; i < 2; i++) {
      await card.click();
      if (await row.locator('details').count()) {
        await row.locator('details[open]').waitFor();
        await row.locator('details').evaluate(d => { d.open = false; });
      }
    }
  }
  assert.equal(quotes.length, 0, 'the news page loads no market charts');
  assert.deepEqual(await page.locator('header nav a').allInnerTexts(), ['Feed', 'Briefs', 'Frameworks', 'Tools']);
  assert.equal(await page.locator('header nav a.active').innerText(), 'Feed');

  // Every address that used to be a view of this page still leads there.
  for (const [hash, path] of [['#calendar', '/tools/'], ['#frameworks', '/articles/frameworks/']]) {
    await page.goto('about:blank');
    await page.goto('/' + hash);
    await page.waitForURL(url => url.pathname === path);
  }
  for (const hash of ['#feed', '#breaking']) {
    await page.goto('about:blank');
    await page.goto('/' + hash);
    assert((await top('.key')) < height, hash);
  }

  // "Today" and "Yesterday" follow the Korean date, whatever the reader's clock zone.
  const [month, day] = (await page.locator('[data-day]').first().getAttribute('data-day')).split(' ');
  for (const [shift, label] of [[0, /^Today/], [1, /^Yesterday/], [5, new RegExp('^' + month)]]) {
    const later = await browser.newPage({ baseURL, viewport: { width, height }, timezoneId: 'America/New_York' });
    const date = new Date(`${month} ${day} 2026 00:30 GMT+0900`);
    await later.clock.setFixedTime(new Date(+date + shift * 864e5));
    await later.goto('/');
    assert.match(await later.locator('[data-day]').first().innerText(), label);
    await later.close();
  }

  // All updates: every category filter on the full archive.
  await page.goto('/');
  await page.locator('.n-foot a').click();
  await page.waitForURL('**/updates/');
  const cards = await page.locator('.feed .card').evaluateAll(nodes => nodes.map(n => n.dataset.cat));
  assert(cards.length > 0);
  for (const button of await page.locator('.filter-btn').all()) {
    await button.click();
    const cat = await button.getAttribute('data-cat');
    const visible = await page.locator('.feed .card:visible').evaluateAll(nodes => nodes.map(n => n.dataset.cat));
    assert.deepEqual(visible, cards.filter(c => cat === 'All' || c === cat));
  }
  // Older updates: one page a month, days that open, and a search on /updates/ that reads every month.
  await page.locator('.filter-btn').first().click();
  const months = await page.locator('.feed-months a[data-month]').evaluateAll(nodes => nodes.map(n => [n.getAttribute('href'), +n.querySelector('span').textContent]));
  assert(months.length > 0);
  const more = await page.locator('.feed-onward a').count();  // no older days while the archive is small
  if (more) await page.locator('.feed-onward a').first().click();
  if (more) await page.waitForURL(/\/updates\/\d{4}-\d\d\/#d-/);
  const linked = new URL(page.url()).hash;
  if (more) await page.waitForFunction(id => { const top = document.querySelector(id).getBoundingClientRect().top; return top >= 0 && top < innerHeight / 2; }, linked);
  let old, oldId;
  for (const [href, size] of months) {
    await page.goto(href);
    assert.equal(await page.locator('.feed .card').count(), size, href);
    assert.equal(await page.locator('.feed-months [aria-current]').getAttribute('href'), href);
    const box = await page.locator('.feed-months [aria-current]').boundingBox();
    assert(box.x >= 0 && box.x + box.width <= width, 'the open month is on screen');
    old = await page.locator('.feed .card h3').last().innerText();
    oldId = await page.locator('.feed .card').last().getAttribute('id');
  }
  await page.locator('#feed-q').fill(old);
  await page.locator('#feed-count a').click();
  await page.waitForURL(/\/updates\/\?q=/);
  await page.locator('#' + oldId).waitFor();
  const found = await page.locator('.feed .card:visible').evaluateAll(nodes => nodes.map(n => n.textContent.toLowerCase()));
  assert(found.every(text => text.includes(old.toLowerCase())));
  assert(await page.locator('.feed-day:visible').count() <= found.length, 'a day without a match keeps no heading');
  assert.equal(await page.locator('.feed-onward:visible').count(), 0);
  await page.locator('#feed-q').fill('');
  assert.equal(await page.locator('.feed .card:visible').count(), cards.length);
  await page.locator('#feed-q').fill('no such words here');
  await page.waitForFunction(() => /^No update/.test(document.getElementById('feed-count').textContent));
  await page.locator('#feed-q').fill('');
  await page.goto('/updates/#main');
  await page.locator('.filter-btn').nth(1).click();
  await page.goBack();
  assert.equal(await page.locator('.filter-btn.active').getAttribute('data-cat'), new URL(page.url()).searchParams.get('topic') || 'All');
  if (more) {
  await page.route('**/updates/20*/', route => route.abort());
  await page.goto('/updates/?q=' + encodeURIComponent(old));
  await page.locator('#feed-count button').waitFor();
  assert.match(await page.locator('#feed-count').innerText(), /did not load/);
  await page.unroute('**/updates/20*/');
  await page.route('**/updates/20*/', async route => {  // a page that lost an update is not a searched month
    const response = await route.fetch();
    await route.fulfill({ response, body: (await response.text()).replace(/<article class="card[^]*?<\/article>/, '') });
  });
  await page.locator('#feed-count button').click();
  await page.waitForFunction(() => /did not load/.test(document.getElementById('feed-count').textContent));
  await page.unroute('**/updates/20*/');
  await page.locator('#feed-count button').click();
  await page.locator('#' + oldId).waitFor();
  }

  // A long article: one closed line on a phone, an open list on a wide screen, and links that reach their section.
  await page.goto('/articles/how-global-liquidity-affects-semiconductor-stocks/');
  const contents = page.locator('.toc details');
  assert.equal(await contents.evaluate(n => n.open), width > 720);
  if (width <= 720) await contents.locator('summary').click();
  const last = contents.locator('a').last();
  await last.click();
  await page.waitForFunction(id => { const top = document.querySelector(id).getBoundingClientRect().top; return top > 0 && top < innerHeight; }, await last.getAttribute('href'));
  await page.goto('/');
  await checkDial(page);
  assert.deepEqual(errors, []);
  await page.close();

  const plain = await browser.newPage({ baseURL, javaScriptEnabled: false, viewport: { width, height } });
  await plain.goto('/');
  assert.equal(await plain.locator('.news-list li[data-cat]:visible').count(), total);
  for (const selector of ['#n-q', '#n-saved', '.n-chips', '.n-topics', '#n-more', '#n-none']) {
    assert.equal(await plain.locator(selector + ':visible').count(), 0, selector);
  }
  for (const selector of ['header nav', '.header-cta', 'footer', '.sub-form input']) {
    assert(await plain.locator(selector).first().isVisible(), selector);
  }
  await plain.locator('.news-list summary').first().click();
  assert(await plain.locator('.n-body').first().isVisible());
  await plain.locator('.n-foot a').click();
  assert.equal(await plain.locator('.feed .card:visible').count(), cards.length);
  await plain.locator('header .logo').click();
  assert.equal(new URL(plain.url()).pathname, '/');
  await plain.close();
  console.log(width, total, 'headlines,', cards.length, 'updates: topics, search, key cards, old links OK');
}

(async () => {
  const browser = await chromium.launch();
  try {
    await Promise.all([390, 1440].flatMap(width => [checkHome(browser, width), checkReturn(browser, width)]));
  } finally {
    await browser.close();
  }
})();
