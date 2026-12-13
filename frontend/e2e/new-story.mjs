// Browser journey for a story the app has no curated data for (see TESTING.md).
// Uploads ../samples/robert_of_sicily.pdf (public domain, no PDF metadata) and checks that every stage is built
// from its text, that voices can be chosen, that usage and demo/real labels are shown, and that the project is
// still there after signing out and back in.
//   E2E_BASE_URL (default http://localhost:3000)   E2E_SHOTS=dir (optional screenshots)
import { createRequire } from 'node:module';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
const require = createRequire(import.meta.url);
const { chromium } = require('playwright');
const HERE = path.dirname(fileURLToPath(import.meta.url));
const BASE = process.env.E2E_BASE_URL || 'http://localhost:3000';
const SHOTS = process.env.E2E_SHOTS;
const EMAIL = `story-${Date.now()}@example.com`;
const PASSWORD = 'cinema-2026';
const SAMPLE = path.resolve(HERE, '../../samples/robert_of_sicily.pdf');
const expect = (cond, msg) => { if (!cond) throw new Error('ASSERTION FAILED: ' + msg); };

(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1 });
  const errors = [];
  page.on('console', m => { if (m.type() === 'error') errors.push(m.text()); });
  page.on('pageerror', e => errors.push('PAGEERROR ' + e.message));
  const shot = async (n) => { if (!SHOTS) return; await page.waitForTimeout(400); await page.screenshot({ path: `${SHOTS}/${n}.png`, fullPage: true }); };
  const t0 = Date.now();
  const log = (...a) => console.log(((Date.now() - t0) / 1000).toFixed(1) + 's', ...a);
  const text = () => page.evaluate(() => document.body.innerText);

  await page.goto(BASE + '/signup');
  await page.fill('input[autocomplete=name]', 'Story Tester');
  await page.fill('input[type=email]', EMAIL);
  await page.fill('input[type=password]', PASSWORD);
  await page.check('input[type=checkbox]');
  await page.click('button[type=submit]');
  await page.waitForURL(/dashboard/);
  log('signed up');

  await page.click('text=New movie');
  await page.waitForURL(/\/new/);
  await page.setInputFiles('[data-testid=book-file-input]', SAMPLE);
  await page.click('text=It is in the public domain');
  await page.check('label:has-text("I confirm") input[type=checkbox]');
  await page.click('text=Upload and analyse');
  await page.waitForURL(/projects\/[0-9a-f-]+$/);
  const pid = page.url().split('/').pop();
  await page.waitForFunction(() => !document.querySelector('[data-testid=job-progress]') && document.body.innerText.includes('words'), null, { timeout: 120000 });
  await shot('n01-hub');
  expect((await text()).includes('Robert of Sicily'), 'title read from the PDF page');
  log('uploaded + analysed', pid);

  await page.goto(`${BASE}/projects/${pid}/analysis`);
  await page.waitForSelector('text=Approve analysis', { timeout: 60000 });
  const analysis = (await text()) + ' ' + (await page.evaluate(() => [...document.querySelectorAll('input, textarea')].map(e => e.value).join(' ')));
  expect(analysis.includes('Robert'), 'Robert in the analysis');
  expect(analysis.includes('Sara Cone Bryant'), 'author read from the byline');
  expect(analysis.includes('silent prayer'), 'original ending preserved');
  expect(!/shoemaker|elves/i.test(analysis), 'no demo-story data');
  await shot('n02-analysis');
  await page.click('button:has-text("Approve analysis")');
  await page.waitForSelector('button:has-text("Approved")');
  log('analysis approved');

  await page.goto(`${BASE}/projects/${pid}/characters`);
  await page.waitForSelector('text=Cast your characters');
  expect((await text()).includes('royal robes'), 'appearance taken from the text');
  await page.locator('button:has-text("Generate reference")').first().click();
  await page.waitForSelector('img[alt="Reference portrait of Robert"]', { timeout: 90000 });
  await page.waitForSelector('[data-testid=portrait-badge]:has-text("Demo placeholder")');
  // choose a voice for Robert
  await page.locator('button:has-text("Edit")').first().click();
  const voiceSelect = page.locator('label:has-text("Character voice") select, select').filter({ has: page.locator('option:has-text("Automatic")') }).first();
  await voiceSelect.selectOption({ index: 2 });
  const chosen = await voiceSelect.evaluate((el) => el.options[el.selectedIndex].text.split(' — ')[0]);
  await page.click('button:has-text("Save changes")');
  await page.waitForFunction((name) => document.querySelector('[data-testid=assigned-voice]')?.textContent === name, chosen, { timeout: 15000 });
  await shot('n03-characters');
  await page.click('button:has-text("Approve all")');
  await page.waitForFunction(() => !document.body.innerText.includes('Approve all'), null, { timeout: 30000 });
  log('characters approved, voice set to', chosen);

  await page.goto(`${BASE}/projects/${pid}/customize`);
  await page.click('text=Fantasy cinema');
  const narr = page.locator('select').filter({ has: page.locator('option:has-text("Default narrator")') });
  await narr.selectOption({ index: 1 });
  await page.click('button:has-text("Save customization")');
  await page.waitForSelector('text=Saved.');
  await shot('n04-customize');

  await page.goto(`${BASE}/projects/${pid}/screenplay`);
  await page.click('button:has-text("Write screenplay")');
  await page.waitForSelector('button:has-text("Approve screenplay")', { timeout: 180000 });
  const sp = await text();
  expect(sp.includes('Robert'), 'screenplay features Robert');
  await shot('n05-screenplay');
  await page.click('button:has-text("Approve screenplay")');
  await page.waitForSelector('button:has-text("Approved")');
  log('screenplay approved');

  await page.goto(`${BASE}/projects/${pid}/storyboard`);
  await page.click('button:has-text("Generate storyboard")');
  await page.waitForSelector('button:has-text("Approve all scenes"):not([disabled])', { timeout: 300000 });
  const frameBadges = await page.locator('[data-testid=frame-badge]').allInnerTexts();
  expect(frameBadges.length > 0 && frameBadges.every(b => b.toLowerCase() === 'demo placeholder'), 'every demo frame labelled: ' + frameBadges.join(','));
  expect((await text()).includes('Character references: Robert'), 'storyboard used the approved reference');
  await shot('n06-storyboard');
  await page.click('button:has-text("Approve all scenes")');
  await page.waitForSelector('text=Continue to production', { timeout: 30000 });
  log('storyboard approved');

  await page.goto(`${BASE}/projects/${pid}/production`);
  await page.waitForSelector('[data-testid=estimate-total]');
  await page.check('label:has-text("I approve this estimate") input');
  await page.click('button:has-text("Start production")');
  await page.waitForSelector('[data-testid=usage-panel]', { timeout: 30000 });
  await page.waitForSelector('text=Watch in the theatre', { timeout: 900000 });
  await page.waitForFunction(() => { const t = document.querySelector('[data-testid=usage-scenes]')?.textContent || ''; const [a, b] = t.split('/').map(s => s.trim()); return a && a === b; }, null, { timeout: 30000 });
  expect((await page.locator('[data-testid=usage-failed]').innerText()).startsWith('0'), 'no failed generations');
  await shot('n07-production');
  log('production complete');

  await page.click('text=Watch in the theatre');
  await page.waitForSelector('[data-testid=theatre-video]');
  const v = await page.evaluate(async () => {
    const el = document.querySelector('[data-testid=theatre-video]');
    await new Promise(r => { if (el.readyState >= 1) r(); else el.addEventListener('loadedmetadata', r, { once: true }); });
    return { duration: el.duration, w: el.videoWidth, h: el.videoHeight };
  });
  expect(v.duration > 60 && v.w > 0, 'theatre video playable ' + JSON.stringify(v));
  expect((await text()).includes('demo placeholder'), 'theatre states which media are demo placeholders');
  await shot('n08-theatre');
  log('theatre ok', JSON.stringify(v));

  // persistence: sign out, sign back in, everything is still there
  await page.click('[aria-label="Sign out"]');
  await page.waitForURL(BASE + '/');
  await page.goto(BASE + '/login');
  await page.fill('input[type=email]', EMAIL);
  await page.fill('input[type=password]', PASSWORD);
  await page.click('button[type=submit]');
  await page.waitForURL(/dashboard/);
  await page.waitForSelector('text=Robert of Sicily');
  await page.goto(`${BASE}/projects/${pid}/theatre`);
  await page.waitForSelector('[data-testid=theatre-video]');
  await page.goto(`${BASE}/projects/${pid}/characters`);
  await page.waitForFunction((name) => document.querySelector('[data-testid=assigned-voice]')?.textContent === name, chosen, { timeout: 15000 });
  log('persistence after logout/login ok');

  const real = errors.filter(e => !/status of (404|409)/.test(e));
  if (real.length) console.log('console errors:', real);
  console.log('PROJECT', pid);
  console.log('NEW-STORY E2E PASSED');
  await browser.close();
})().catch(e => { console.error(e); process.exit(1); });
