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
      return (luminance(getComputedStyle(node).color) + .05) /
             (luminance(getComputedStyle(bg).backgroundColor) + .05);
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
  assert(await top('.key') < (width < 900 ? 350 : 260), 'key news starts at ' + await top('.key'));
  if (width >= 1100) assert(await top('.news-list li[data-cat]') < height);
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
      while (n && !n.classList.contains('n-day')) { if (!n.hidden) return true; n = n.nextElementSibling; }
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
  await checkDial(page);
  assert.deepEqual(errors, []);
  await page.close();

  const plain = await browser.newPage({ baseURL, javaScriptEnabled: false, viewport: { width, height } });
  await plain.goto('/');
  assert.equal(await plain.locator('.news-list li[data-cat]:visible').count(), total);
  for (const selector of ['#n-q', '.n-chips', '#n-more', '#n-none']) {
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
    for (const width of [390, 1440]) await checkHome(browser, width);
  } finally {
    await browser.close();
  }
})();
