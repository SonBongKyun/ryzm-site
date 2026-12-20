// Serve the built site locally. Requires playwright-core and Chromium.
// node scripts/tests/reader_browser.cjs http://127.0.0.1:8000
const assert = require('node:assert/strict');
const { chromium } = require('playwright-core');
const baseURL = process.argv[2] || 'http://127.0.0.1:8000';

async function check(browser, width, height) {
  const mobile = width === 375;
  const page = await browser.newPage({ baseURL, viewport: {width, height}, isMobile: mobile });
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  page.setDefaultTimeout(10000);
  const box = selector => page.locator(selector).boundingBox();

  for (const path of ['/subscribe/', '/briefs/', '/about/', '/regime-dial/', '/priced-in-map/', '/articles/frameworks/']) {
    await page.goto(path, {waitUntil: 'load'});
    await page.evaluate(() => document.fonts.ready);
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), width, path);
    assert.equal(await page.locator('.mkt-rail, .mkt-toggle').count(), 0, path);
    assert((await box('h1')).y <= 280, path);
    const input = page.locator('.dispatch-box input');
    if (path !== '/subscribe/') continue;
    const field = await input.boundingBox(), button = await box('.dispatch-box button');
    assert(field.y <= 400 && button.y + button.height < height, path);
    // Exercise native validation and serialization without sending an address.
    await input.fill('invalid');
    assert.equal(await input.evaluate(el => el.checkValidity()), false);
    await input.fill('reader+test@example.com');
    assert.equal(await input.evaluate(el => el.checkValidity()), true);
    assert.equal(await input.evaluate(el => new FormData(el.form).get('email')), 'reader+test@example.com');
  }

  // What moved off the home page: recap and dates on Briefs, notes on Frameworks, market read on Tools.
  await page.goto('/briefs/', {waitUntil: 'domcontentloaded'});
  assert.deepEqual(await page.locator('.moved h2').allInnerTexts(), ['Market recap', 'What to watch']);
  assert(await page.locator('.page-keys .key').count() > 0);
  await page.goto('/articles/frameworks/', {waitUntil: 'domcontentloaded'});
  assert.deepEqual(await page.locator('.moved h2').allInnerTexts(), ['Active frameworks']);
  await page.goto('/tools/', {waitUntil: 'domcontentloaded'});
  assert.equal(await page.locator('.moved').count(), 1);
  assert.equal(await page.locator('.tool-cards .key').count(), 3);
  await page.locator('#markets .mkt-rail').waitFor();
  await page.locator('#markets').scrollIntoViewIfNeeded();
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), width);

  const state = await (await page.request.get('/data/dashboard_state.json')).json();
  await page.goto('/', {waitUntil: 'load'});
  assert.equal(await page.locator('.side-dial strong').innerText(), state.regime.label);
  // Past releases disappear, future ones stay: the same page seen before and after every event.
  for (const [year, shown] of [[2020, true], [2040, false]]) {
    const later = await browser.newPage({ baseURL, viewport: {width, height} });
    await later.clock.setFixedTime(new Date(Date.UTC(year, 0, 1)));
    // One fixed event, so the check still bites in a week without releases.
    await later.route(url => url.pathname === '/tools/', async route => {
      const response = await route.fetch();
      const body = (await response.text()).replace('<div class="calendar-card">',
        '$&<div class="calendar-item" data-ts="2030-01-01T22:30:00+09:00"><div class="cal-time">Test</div></div>');
      await route.fulfill({ response, body });
    });
    for (const path of ['/tools/#calendar']) {
      await later.goto(path, {waitUntil: 'domcontentloaded'});
      const items = later.locator('#calendar .calendar-item[data-ts]');
      assert(await items.count() > 0, path);
      for (let i = 0; i < await items.count(); i++) assert.equal(await items.nth(i).isVisible(), shown, path);
    }
    await later.close();
  }
  await page.goto('/tools/#calendar', {waitUntil: 'domcontentloaded'});
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), width);
  assert.equal(await page.locator('.tool-card').count(), 3);
  assert.match(await page.locator('.sec-tabs [aria-current]').innerText(), /^Calendar$/i);
  const bar = await page.evaluate(() => {
    const r = document.querySelector('body > header').getBoundingClientRect();
    return r.width > innerWidth / 2 ? r.bottom : 0;
  });
  assert((await page.locator('#calendar h2').boundingBox()).y >= bar, 'calendar heading under the header');

  // A Close: next read, then the email form, then the sources. The counter respects ?count=off.
  await page.goto('/articles/us-close-december-18-2026/?count=off&a=1#discussion', {waitUntil: 'load'});
  assert(page.url().endsWith('/?a=1#discussion'), page.url());
  const shared = await browser.newContext({ baseURL, viewport: {width, height} });
  const open = await shared.newPage(), other = await shared.newPage();  // an open tab follows a choice made in another
  const sends = () => open.evaluate(() => [...window.vaq].find(c => c[0] === 'beforeSend')[1]({url: 'x'}) !== null);
  await open.goto('/about/', {waitUntil: 'load'});
  assert.equal(await sends(), true);
  await other.goto('/about/?count=off', {waitUntil: 'load'});
  assert.equal(await sends(), false);
  await other.evaluate(() => localStorage.clear());
  await open.addInitScript(() => { Storage.prototype.setItem = () => { throw new Error('full'); }; });
  await open.goto('/about/?count=off', {waitUntil: 'load'});
  assert.equal(await sends(), false);
  assert.match(await open.locator('.count-note').innerText(), /cannot be saved/);
  await shared.close();
  assert.equal(await page.locator('.close-next .key').count(), 3);
  const order = [await box('.close-next'), await box('.subscribe'), await page.locator('h2', {hasText: /^Sources$/}).boundingBox()];
  assert(order[0].y + order[0].height <= order[1].y && order[1].y + order[1].height <= order[2].y);
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), width);
  const queue = () => page.evaluate(() => {
    const calls = (window.vaq || []).map(a => [...a]), gate = calls.find(c => c[0] === 'beforeSend')[1];
    return { sends: gate({url: 'x'}) !== null, views: calls.filter(c => c[0] === 'pageview').map(c => c[1].path) };
  });
  assert.match(await page.locator('.count-note').innerText(), /not counted/);
  assert.deepEqual(await queue(), {sends: false, views: []});
  await page.goto('/articles/us-close-december-18-2026/', {waitUntil: 'load'});
  assert.deepEqual(await queue(), {sends: false, views: []});
  assert.equal(await page.locator('.count-note').count(), 0);
  await page.goto('/articles/us-close-december-18-2026/?count=on', {waitUntil: 'load'});
  await page.evaluate(() => {
    const form = document.querySelector('form.sub-form');
    form.addEventListener('submit', e => e.preventDefault());
    form.querySelector('input').value = 'reader@example.com';
    form.requestSubmit();
  });
  assert.deepEqual(await queue(), {sends: true, views: ['/go/email/articles/us-close-december-18-2026/']});

  // Reading pages: no Markets panel and no TradingView request until the reader asks.
  for (const path of ['/articles/sofr-vs-iorb-dollar-funding/', '/briefs/us-korea-yield-gap-ktb-flattening-won-2026-12-18/',
                      '/notes/ryzm-daily-brief-2026-11-27/']) {
    await page.goto('about:blank');  // end the last page's chart requests
    const quotes = [];
    const track = r => { if (r.url().includes('tradingview')) quotes.push(r.url()); };
    page.on('request', track);
    await page.goto(path, {waitUntil: 'load'});
    const toggle = page.locator('.mkt-toggle');
    await toggle.waitFor();
    assert.equal(await page.locator('.mkt-rail').count(), 0, path);
    assert.equal(quotes.length, 0, path);
    assert((await toggle.boundingBox()).y < 240, path);
    const text = await box('.prose, .brief-body'), column = await box('main');
    const left = text.x - column.x, right = column.x + column.width - text.x - text.width;
    assert(Math.abs(left - right) < 2 && text.width <= 762, path + JSON.stringify([left, right, text.width]));
    await toggle.click();
    await page.locator('.mkt-rail').waitFor();
    assert.equal(await toggle.getAttribute('aria-expanded'), 'true');
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), width, path);
    const panel = await box('.mkt-rail'), body = await box('main article');
    assert(width >= 1400 ? panel.x >= body.x + body.width : panel.y + panel.height <= body.y + 1, path);
    await page.locator('.mkr-close').click();
    await page.locator('.mkt-rail').waitFor({state: 'hidden'});
    assert.equal(await page.evaluate(() => document.activeElement.className), 'mkt-toggle');
    assert.equal(await page.evaluate(() => document.documentElement.classList.contains('has-market-rail')), false);
    page.off('request', track);
  }
  assert.deepEqual(errors, []);
  console.log(width, 'passed');
  await page.close();
}

(async () => {
  const browser = await chromium.launch();
  try {
    for (const [width, height] of [[375,812], [1280,715], [1440,900]]) await check(browser, width, height);
  } finally { await browser.close(); }
})();
