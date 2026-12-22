// From the EML checkout, with integrations/web dev dependencies installed.
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { resolve } from 'node:path';
const require = createRequire(resolve('integrations/web/package.json'));
const { chromium, webkit } = require('playwright');
const base = new URL('embed.html', process.argv[2] || 'http://127.0.0.1:8943/3d-human-exercise-model/');
const example = base.href + '?movekit=106&slug=dumbbell-goblet-squat';

for (const engine of [chromium, webkit]) {
  const browser = await engine.launch();
  try {
    const page = await browser.newPage({ viewport: {width: 375, height: 730}, reducedMotion: 'reduce' });
    const errors = [];
    const paths = [];
    page.on('pageerror', error => errors.push(error.message));
    page.on('request', request => paths.push(new URL(request.url()).pathname));
    for (const query of ['?movekit=106', '?movekit=106&slug=kettlebell-goblet-squat',
                         '?movekit=106&movekit=106&slug=dumbbell-goblet-squat']) {
      await page.goto(base.href + query);
      await page.getByText('No exercise matches', {exact:false}).waitFor();
      assert(await page.isHidden('#player'));
    }
    assert(!paths.some(path => path.endsWith('.bin') || path.includes('/clips/')));
    await page.goto(base.href + '?movekit=703&slug=medicine-ball-slam');
    await page.locator('#play').waitFor();
    assert.match(await page.title(), /Medicine Ball Slam/i);
    let previous = 0;
    for (const phase of ['release', 'flight', 'gather']) {
      await page.locator('#phase').selectOption(phase);
      const seconds = Number(await page.inputValue('#time'));
      assert(seconds > previous, phase);
      previous = seconds;
    }
    assert.equal(await page.locator('#play').textContent(), 'Play');
    await page.goto(example);
    await page.locator('#play').waitFor();
    assert.match(await page.title(), /Dumbbell Goblet Squat/i);
    assert.equal(await page.inputValue('#time'), '0');
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    const html = await page.inputValue('textarea');
    assert(html.includes('sandbox="allow-scripts"') && html.includes('referrerpolicy="no-referrer"'));
    assert(html.includes('https://github.com/agrim/exercise-markup-language'));
    assert(html.includes('https://github.com/agrim/3d-human-exercise-model'));
    await page.setContent('<!doctype html><body></body>');
    await page.evaluate(() => {
      window.addEventListener('message', event => {
        if (event.source === document.querySelector('iframe')?.contentWindow && event.origin === 'null') {
          document.body.dataset.state = event.data;
        }
      });
    });
    await page.evaluate(html => { document.body.innerHTML = html; }, html);
    await page.waitForFunction(() => document.body.dataset.state === '3d-hem:ready');
    const frame = page.frameLocator('iframe');
    await frame.locator('[data-view="side"]').click();
    await frame.locator('[data-zoom="in"]').click();
    await frame.locator('#rate').selectOption('0.5');
    await frame.locator('#play').click();
    const child = page.frames().find(f => f.parentFrame() === page.mainFrame() && f.url() === example);
    await child.waitForFunction(() => Number(document.querySelector('#time').value) > .05);
    await frame.locator('#play').click();
    await frame.locator('#phase').selectOption({index: 1});
    assert.equal(await frame.locator('#play').textContent(), 'Play');
    assert(Number(await frame.locator('#time').inputValue()) > .1);
    assert(await child.evaluate(() => document.documentElement.scrollWidth <= innerWidth &&
      document.documentElement.scrollHeight <= innerHeight));
    assert.deepEqual(errors, []);
    console.log(engine.name(), 'standalone and sandbox passed');
  } finally {
    await browser.close();
  }
}
