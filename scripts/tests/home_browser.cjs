// Optional integration test. Serve the built tree locally, then run with
// playwright-core and Chromium installed: node scripts/tests/home_browser.cjs http://127.0.0.1:8000
const assert = require('node:assert/strict');
const { chromium } = require('playwright-core');
const baseURL = process.argv[2] || 'http://127.0.0.1:8000';

async function checkDial(page) {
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
  console.log(page.url(), page.viewportSize().width, metrics);
}

async function checkHome(browser, width) {
  const page = await browser.newPage({ baseURL, viewport: { width, height: 844 } });
  const errors = [];
  page.setDefaultTimeout(9000);
  page.on('pageerror', err => errors.push(err.message));
  let requests = 0;
  await page.route('**/updates/', route => ++requests === 1 ? route.abort() : route.continue());
  await page.goto('/', { waitUntil: 'domcontentloaded' });
  assert.equal(requests, 0);
  // RD-44: the BREAKING heading must be on the first screen.
  const breakingTop = await page.locator('#breaking .section-title').first().evaluate(el => el.getBoundingClientRect().top + scrollY);
  assert(breakingTop < 844, `BREAKING heading top ${breakingTop} at ${width}px`);
  const headlines = page.locator('#breaking li');
  assert.equal(await page.locator('#breaking li:visible').count(), Math.min(width < 900 ? 4 : 6, await headlines.count()));
  await page.locator('#breaking-more').click();
  assert.equal(await page.locator('#breaking li:visible').count(), await headlines.count());
  await page.locator('#breaking summary').first().click();
  await page.locator('#breaking details[open]').first().waitFor();
  await checkDial(page);
  if (width < 900) await page.locator('.ck-toggle').click();
  await page.locator(width < 430 ? '#tension-list button' : '#bubble-svg .bm-b').first().waitFor();
  await page.locator('#scenario-pills button').nth(1).click();
  await page.locator('#cockpit.is-sim').waitFor();
  await page.locator('#ck-reset').click();
  await page.locator('#cockpit.is-sim').waitFor({ state: 'detached' });
  await page.locator('.all-feed-link').click();
  await page.locator('#feed-status button').waitFor();
  await page.waitForFunction(() => {
    const rect = document.querySelector('.feed-filters').getBoundingClientRect();
    return rect.top >= 0 && rect.bottom < innerHeight;
  });
  await page.locator('.filter-btn[data-cat="Rates"]').click();
  await page.locator('#feed-status button').click();
  await page.locator('.feed .card').first().waitFor({ state: 'attached' });
  const cards = await page.locator('.feed .card').evaluateAll(nodes => nodes.map(n => n.dataset.cat));
  assert(cards.length > 0);
  for (const button of await page.locator('.filter-btn').all()) {
    await button.click();
    const cat = await button.getAttribute('data-cat');
    const visible = await page.locator('.feed .card:visible').evaluateAll(nodes => nodes.map(n => n.dataset.cat));
    assert.deepEqual(visible, cards.filter(c => cat === 'All' || c === cat));
  }
  await page.locator('.logo').first().click();
  await page.locator('[data-tab-link="feed"]').click();
  assert.equal(requests, 2);
  assert.equal(await page.locator('.feed .card').count(), cards.length);
  assert.deepEqual(errors, []);
  // A direct hash visit must not anchor to content below the incoming list.
  await page.goto('/#feed');
  await page.locator('.feed .card').first().waitFor({ state: 'attached' });
  await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
  const top = await page.locator('.feed-filters').evaluate(el => el.getBoundingClientRect().top);
  assert(top >= (width < 900 ? 110 : 0) && top < 500, 'filters off screen after loading cards: ' + top);
  await page.goto('/regime-dial/', { waitUntil: 'domcontentloaded' });
  await checkDial(page);
  assert.deepEqual(errors, []);
  await page.close();

  const plain = await browser.newPage({ baseURL, javaScriptEnabled: false, viewport: {width, height: 844} });
  await plain.goto('/');
  await plain.locator('.all-feed-link').click();
  assert.equal(await plain.locator('.feed .card:visible').count(), cards.length);
  const header = await plain.locator('body > header').boundingBox();
  const heading = await plain.locator('h1').boundingBox();
  assert.equal(header.x, 0);
  assert(width < 1100 ? heading.y >= header.height : header.width > 0 && heading.x >= header.width);
  for (const selector of ['header nav', '.header-cta', 'footer', '.sub-form input']) {
    assert(await plain.locator(selector).isVisible(), selector);
  }
  await plain.locator('header .logo').click();
  assert.equal(new URL(plain.url()).pathname, '/');
  await plain.close();
  console.log(width, cards.length, 'cards, all categories, retry and static link OK');
}

(async () => {
  const browser = await chromium.launch();
  try {
    for (const width of [390, 1440]) await checkHome(browser, width);
  } finally {
    await browser.close();
  }
})();
