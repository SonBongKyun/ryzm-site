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
  async function visit(path) {
    await page.goto(path, {waitUntil: 'domcontentloaded'});
    await page.locator('.mkt-rail').waitFor();
    await page.evaluate(() => document.fonts.ready);
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), width, path);
  }

  for (const path of ['/subscribe/', '/briefs/', '/about/', '/regime-dial/', '/priced-in-map/']) {
    await visit(path);
    const main = await box('main'), rail = await box('.mkt-rail');
    assert(rail.y >= main.y + main.height - 1 || rail.x >= main.x + main.width - 1, path);
    const tool = await page.locator('.tool-head').count();
    // Section tabs sit above the heading on /briefs/ and the tools; the form must still fit the first screen.
    assert((await box('h1')).y <= (tool ? 280 : path === '/briefs/' ? 220 : 140), path);
    if (!tool) {
      const input = page.locator('.dispatch-box input');
      const field = await input.boundingBox();
      const button = await box('.dispatch-box button');
      assert(button.y + button.height < height && field.y + field.height < height, path);
      if (path === '/subscribe/') assert(field.y <= 320 && button.y <= 420);
      // Exercise native validation and serialization without sending an address.
      await input.fill('invalid');
      assert.equal(await input.evaluate(el => el.checkValidity()), false);
      await input.fill('reader+test@example.com');
      assert.equal(await input.evaluate(el => el.checkValidity()), true);
      assert.equal(await input.evaluate(el => new FormData(el.form).get('email')), 'reader+test@example.com');
    }
    if (path === '/briefs/') assert((await page.locator('.brief-card').first().boundingBox()).y < height);
  }

  const plain = await browser.newPage({ baseURL, javaScriptEnabled: false, viewport: {width, height} });
  await plain.goto('/');
  const state = await (await plain.request.get('/data/dashboard_state.json')).json();
  assert.equal(await plain.locator('#proof-regime').innerText(), state.regime.label);
  await plain.close();

  await visit('/');
  const input = await box('#intro-email');
  assert(input.y + input.height < height);
  if (mobile) {
    assert(input.y <= 340);
    assert((await box('.proof-snapshot')).y <= 520);
    const lines = await page.locator('.intro-lead').evaluate(el =>
      Math.round(el.offsetHeight / parseFloat(getComputedStyle(el).lineHeight)));
    assert(lines >= 2 && lines <= 4);
  }
  assert.equal(await page.locator('.intro form').getAttribute('action'),
               await page.locator('.subscribe form').getAttribute('action'));
  assert.equal(await page.locator('.proof-snapshot strong').innerText(),
               await page.locator('#regime-name').textContent());
  const sections = ['.intro', '#breaking', '.hh-pulse', '#cockpit', '.home-panels-wrap'];
  const tops = await Promise.all(sections.map(async sel => (await box(sel)).y));
  assert.deepEqual(tops, [...tops].sort((a,b) => a-b));
  assert(tops[1] < height, JSON.stringify(tops));
  if (mobile) await page.locator('.live-proof summary').click();
  assert.equal(await page.locator('.proof-latest').getAttribute('href'),
               await page.locator('#latest-brief-title + .panel-feature').evaluate(el => el.href));
  if (mobile) await page.locator('.hh-schedule > summary').click();
  await page.locator('.hh-ev > summary').first().click();
  await page.locator('.hh-ev[open] .hh-if').first().waitFor();
  // Old hash links and the four-item menu lead to the same views.
  assert.deepEqual(await page.locator('header nav a').allInnerTexts(), ['Feed', 'Briefs', 'Frameworks', 'Tools']);
  await page.locator('header nav a').first().click();
  await page.locator('#feed .sec-tabs a', {hasText: /^Breaking$/i}).click();
  await page.locator('#breaking.tab-active').waitFor();
  assert((await box('#breaking')).y < height);
  assert.equal(await page.locator('header nav a.active').innerText(), 'Feed');
  await page.goto('/#calendar');
  await page.locator('#calendar.tab-active').waitFor();
  assert.equal(await page.locator('header nav a.active').innerText(), 'Tools');
  // Past releases disappear, future ones stay: the same page seen before and after every event.
  for (const [year, shown] of [[2020, true], [2040, false]]) {
    const later = await browser.newPage({ baseURL, viewport: {width, height} });
    await later.clock.setFixedTime(new Date(Date.UTC(year, 0, 1)));
    // One fixed event, so the check still bites in a week without releases.
    await later.route(url => ['/', '/tools/'].includes(url.pathname), async route => {
      const response = await route.fetch();
      const body = (await response.text()).replace('<div class="calendar-card">',
        '$&<div class="calendar-item" data-ts="2030-01-01T22:30:00+09:00"><div class="cal-time">Test</div></div>');
      await route.fulfill({ response, body });
    });
    for (const path of ['/#calendar', '/tools/#calendar']) {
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
    const text = await box('.prose, .brief-body'), side = width < 1100 ? 0 : (await box('body > header')).width;
    const left = text.x - side, right = width - text.x - text.width;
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
  console.log(width, 'passed', Object.fromEntries(sections.map((sel,i) => [sel,Math.round(tops[i])])));
  await page.close();
}

(async () => {
  const browser = await chromium.launch();
  try {
    for (const [width, height] of [[375,812], [1280,715], [1440,900]]) await check(browser, width, height);
  } finally { await browser.close(); }
})();
