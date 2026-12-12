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
    assert((await box('h1')).y <= (tool ? 240 : 140), path);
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
    assert(lines >= 2 && lines <= 3);
  }
  assert.equal(await page.locator('.intro form').getAttribute('action'),
               await page.locator('.subscribe form').getAttribute('action'));
  assert.equal(await page.locator('.proof-snapshot strong').innerText(),
               await page.locator('#regime-name').textContent());
  const sections = ['.intro', '.hh-pulse', '#cockpit', '.home-panels-wrap', '#breaking'];
  const tops = await Promise.all(sections.map(async sel => (await box(sel)).y));
  assert.deepEqual(tops, [...tops].sort((a,b) => a-b));
  assert(tops[2] < 1500, JSON.stringify(tops));
  if (mobile) await page.locator('.live-proof summary').click();
  assert.equal(await page.locator('.proof-latest').getAttribute('href'),
               await page.locator('#latest-brief-title + .panel-feature').evaluate(el => el.href));
  if (mobile) await page.locator('.hh-schedule > summary').click();
  await page.locator('.hh-ev > summary').first().click();
  await page.locator('.hh-ev[open] .hh-if').first().waitFor();
  await page.locator('[data-tab-link="breaking"]').click();
  await page.locator('#breaking.tab-active').waitFor();
  assert((await box('#breaking')).y < height);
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
