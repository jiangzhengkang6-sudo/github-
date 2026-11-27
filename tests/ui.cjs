/* Optional browser smoke tests. Production does not depend on Node.js. */
const assert = require('node:assert/strict');
const path = require('node:path');
const fs = require('node:fs');
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || '../.qa/node_modules/playwright');

async function main() {
  const browser = process.env.REPOREADY_CDP
    ? await chromium.connectOverCDP(process.env.REPOREADY_CDP)
    : await chromium.launch({ headless: true, ...(process.env.PLAYWRIGHT_CHANNEL ? { channel: process.env.PLAYWRIGHT_CHANNEL } : {}) });
  const page = await browser.newPage({ viewport: { width: 1440, height: 1080 }, deviceScaleFactor: 1 });
  const errors = [];
  const assets = [];
  page.on('pageerror', e => errors.push(e.message));
  page.on('response', response => { if (response.status() >= 400 && !response.url().includes('/api/')) assets.push(response.url()); });
  const base = process.env.REPOREADY_URL || 'http://127.0.0.1:8765';
  const images = path.resolve(__dirname, '../docs/screenshots');
  fs.mkdirSync(images, { recursive: true });
  try {
    await page.goto(base);
    assert.equal(await page.locator('#empty').isVisible(), true);
    await page.getByRole('button', { name: '查看样例' }).click();
    await page.locator('#report:not([hidden])').waitFor();
    assert.equal(await page.locator('#repo-name').textContent(), 'demo/checkout-kit');
    assert.equal(await page.locator('#score').textContent(), '48');
    assert.equal(await page.locator('.finding').count(), 8);
    assert.equal(await page.locator('#ai').isDisabled(), true);
    await page.screenshot({ path: path.join(images, 'desktop.png'), fullPage: true });

    await page.locator('#tabs button[data-category="security"]').click();
    assert.equal(await page.locator('.finding').count(), 3);
    await page.locator('#severity').selectOption('high');
    assert.equal(await page.locator('.finding').count(), 2);
    await page.locator('#search').fill('nothing-matches-this');
    assert.equal(await page.locator('.finding').count(), 0);
    assert.equal(await page.locator('.no-findings').isVisible(), true);
    await page.locator('#search').fill('');
    await page.locator('#severity').selectOption('all');
    await page.locator('#tabs button[data-category="all"]').click();

    const downloadWait = page.waitForEvent('download');
    await page.locator('#export-json').click();
    const download = await downloadWait;
    const body = JSON.parse(fs.readFileSync(await download.path(), 'utf8'));
    assert.equal(body.repository.source, 'demo');
    assert.equal(JSON.stringify(body).includes('SYNTHETIC0123456789'), false);
    const markdownWait = page.waitForEvent('download');
    await page.locator('#export-md').click();
    const markdown = await markdownWait;
    assert.match(fs.readFileSync(await markdown.path(), 'utf8'), /扣分明细/);

    await page.locator('#repository').fill('https://example.com/a/b');
    await page.locator('#scan').click();
    await page.locator('#error:not([hidden])').waitFor();
    assert.equal(await page.locator('#repo-name').textContent(), 'demo/checkout-kit');
    assert.match(await page.locator('#scan-state').textContent(), /保留上一份报告/);

    await page.locator('#demo').click();
    await page.waitForFunction(() => !document.querySelector('#scan').disabled);
    for (const width of [375, 768, 1024, 1440]) {
      await page.setViewportSize({ width, height: width === 375 ? 812 : 1080 });
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), true, `horizontal overflow at ${width}`);
      assert.equal(await page.evaluate(() => [...document.images].every(i => i.complete && i.naturalWidth > 0)), true, 'icons failed to load');
      if (width === 375) await page.screenshot({ path: path.join(images, 'mobile.png'), fullPage: true });
    }
    assert.deepEqual(errors, []);
    assert.deepEqual(assets, []);
    console.log('PASS: demo, filters, search, JSON/Markdown exports, invalid URL, retained report, 4 viewport widths, icons, no browser errors');
  } finally { await browser.close(); }
}

main().catch(error => { console.error(error); process.exitCode = 1; });
