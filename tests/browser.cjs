// Run from the project root with a local static server on port 8765.
const { chromium } = require('playwright-core');
const assert = require('node:assert/strict');
const checkChurch = require('./church-ui.cjs');
// Independent LA month boundaries in Node, while the simulated device is in Seoul.
process.env.TZ = 'America/Los_Angeles';
const url = (process.argv.includes('--live')
  ? 'https://ilhwan-moon.github.io/2027-jbchusa-callendar/'
  : 'http://127.0.0.1:8765/') + '?lang=ko&m=1';

async function run() {
  const browser = await chromium.launch({ channel: 'chrome', chromiumSandbox: true });
  try {
    for (const width of [390, 1440]) {
      const mobile = width === 390;
      const page = await browser.newPage({
        viewport: { width, height: mobile ? 844 : 900 }, isMobile: mobile,
        hasTouch: mobile, timezoneId: 'Asia/Seoul'
      });
      const errors = [];
      page.on('pageerror', error => errors.push(error.name));
      await page.goto(url);
      await page.locator('#setDialog[open]').waitFor();
      const button = page.locator('[data-church="la-corona"]');
      assert.equal(await button.textContent(), '코로나교회');
      await button.scrollIntoViewIfNeeded();
      await page.locator('#setDialog').screenshot({ path: 'settings-' + width + '.png' });
      if (mobile) await button.tap();
      else await button.click();
      assert.equal(await button.getAttribute('aria-pressed'), 'true');
      await page.locator('#setDone').click();
      await page.evaluate(checkChurch);
      await page.locator('#sec-church').screenshot({ path: 'calendar-' + width + '.png' });
      assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
      assert(await page.locator('#sec-church').isVisible());
      assert(await page.locator('#churchList li').count() === 2);
      console.log('::notice::Chrome ' + width + 'px — 코로나교회 selected, 2 fixture rows, 23:30 LA, no overflow, empty/error and late responses passed');

      // The server serves the job's freshly generated file. No live titles in logs or screenshots.
      const result = await page.request.get(url.split('?')[0] + 'church/la-corona-2027.json');
      assert(result.ok());
      const data = await result.json();
      await page.goto(url + '&church=la-central');
      await page.waitForFunction(() => document.querySelector('#churchStatus').textContent.includes('기준') ||
        document.querySelector('#churchStatus').textContent.includes('불러오지 못했습니다'));
      assert((await page.locator('#churchTitle').textContent()).includes('코로나교회'));
      if (process.argv.includes('--live')) {
        assert(!data.error && data.year === 2027 && data.church === 'la-corona');
        const app = await page.request.get(new URL('app.js', url).href);
        assert(app.ok() && (await app.body()).equals(require('node:fs').readFileSync('app.js')), 'Deployed app.js differs');
      }
      if (data.error) {
        assert.equal(await page.locator('#churchList li').count(), 0);
        assert((await page.locator('#churchStatus').textContent()).includes('불러오지 못했습니다'));
        console.log(width, 'live source unavailable, error state verified');
      } else {
        assert((await page.locator('#churchStatus').textContent()).includes('기준'));
        const counts = [];
        const covered = new Set();
        for (let m = 1; m <= 12; m++) {
          await page.locator('#strip [data-m="' + m + '"]').click();
          const first = +new Date(2027, m - 1, 1);
          const next = +new Date(2027, m, 1);
          const expected = data.events.filter(e => {
            const time = value => Date.parse(e.allDay ? value + 'T00:00:00' : value);
            const start = time(e.start), end = time(e.end);
            return start < next && (end > first || start >= first);
          });
          expected.forEach(e => covered.add(e));
          const titles = await page.locator('#churchList li:not(.empty) b').allTextContents();
          assert.equal(titles.length, expected.length);
          assert.equal(await page.locator('#churchList li.empty').count(), expected.length ? 0 : 1);
          // Avoid any event content in public assertion errors.
          assert(JSON.stringify(titles.sort()) === JSON.stringify(expected.map(e => e.title).sort()), 'Month ' + m + ' titles differ');
          counts.push(titles.length);
        }
        assert.equal(covered.size, data.events.length);
        console.log('::notice::Chrome ' + width + 'px — public feed ' + covered.size +
          ' events in 2027, all 12 months matched (counts and titles), January ' + counts[0] +
          ', December ' + counts[11] + ', stored church restored');
      }
      assert.deepEqual(errors, []);
      await page.close();
    }
  } finally {
    await browser.close();
  }
}
run().catch(error => { console.error(error); process.exitCode = 1; });
