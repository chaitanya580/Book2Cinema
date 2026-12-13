// End-to-end journey against running servers (see TESTING.md).
//   E2E_BASE_URL (default http://localhost:3000)   E2E_SHOTS=dir (optional screenshots)
//   E2E_EMAIL (default random; use an ADMIN_EMAILS address to also check the admin dashboard)
//   E2E_SAMPLE (default ../samples/elves_and_the_shoemaker.epub)
import { createRequire } from 'node:module';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
const require = createRequire(import.meta.url);
const { chromium } = require('playwright');
const HERE = path.dirname(fileURLToPath(import.meta.url));
const BASE = process.env.E2E_BASE_URL || 'http://localhost:3000';
const SHOTS = process.env.E2E_SHOTS;
const EMAIL = process.env.E2E_EMAIL || `e2e-${Date.now()}@example.com`;
const SAMPLE = process.env.E2E_SAMPLE || path.resolve(HERE, '../../samples/elves_and_the_shoemaker.epub');
(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1 });
  const errors = [];
  page.on('console', m => { if (m.type() === 'error') errors.push(m.text()); });
  page.on('pageerror', e => errors.push('PAGEERROR ' + e.message));
  const shot = async (n) => { if (!SHOTS) return; await page.waitForTimeout(400); await page.screenshot({ path: `${SHOTS}/${n}.png`, fullPage: true }); };
  const t0 = Date.now();
  const log = (...a) => console.log(((Date.now()-t0)/1000).toFixed(1)+'s', ...a);

  await page.goto(BASE); await page.waitForLoadState('networkidle'); await shot('01-landing');
  await page.click('text=Get started');
  await page.waitForURL(/signup/);
  await page.fill('input[autocomplete=name]', 'Ada Admin');
  await page.fill('input[type=email]', EMAIL);
  await page.fill('input[type=password]', 'cinema-2026');
  await page.check('input[type=checkbox]');
  await shot('02-signup');
  await page.click('button[type=submit]');
  await page.waitForURL(/dashboard/); await page.waitForLoadState('networkidle'); await shot('03-dashboard-empty');
  log('signed up');

  // Real upload path (EPUB) — verify extraction runs and chapters show.
  await page.click('text=New movie');
  await page.waitForURL(/\/new/);
  await page.setInputFiles('[data-testid=book-file-input]', SAMPLE);
  await page.click('text=It is in the public domain');
  await page.check('label:has-text("I confirm") input[type=checkbox]');
  await shot('04-upload');
  await page.click('text=Upload and analyse');
  await page.waitForURL(/projects\/[0-9a-f-]+$/);
  await page.waitForSelector('text=Chapter', { timeout: 60000 });
  await page.waitForFunction(() => !document.querySelector('[data-testid=job-progress]'), null, { timeout: 120000 });
  await shot('05-project-hub-upload');
  log('upload project ok');

  // Demo project: full pipeline.
  await page.goto(BASE + '/dashboard'); await page.waitForLoadState('networkidle');
  await page.click('button:has-text("Demo project")');
  await page.waitForURL(/projects\/[0-9a-f-]+$/);
  const pid = page.url().split('/').pop();
  await page.waitForFunction(() => !document.querySelector('[data-testid=job-progress]') && document.body.innerText.includes('words'), null, { timeout: 120000 });
  await page.goto(`${BASE}/projects/${pid}/analysis`);
  await page.waitForSelector('text=Approve analysis', { timeout: 120000 });
  await shot('06-analysis');
  await page.click('button:has-text("Approve analysis")');
  await page.waitForSelector('button:has-text("Approved")');
  log('analysis approved');

  await page.goto(`${BASE}/projects/${pid}/characters`);
  await page.waitForSelector('text=Cast your characters');
  await page.locator('button:has-text("Generate reference")').first().click();
  await page.waitForSelector('img[alt^="Reference portrait"]', { timeout: 90000 });
  await page.click('button:has-text("Approve all")');
  await page.waitForFunction(() => !document.body.innerText.includes('Approve all'), null, { timeout: 30000 });
  await shot('07-characters');
  log('characters approved');

  await page.goto(`${BASE}/projects/${pid}/customize`);
  await page.click('text=Illustrated storybook');
  await page.click('button:has-text("Save customization")');
  await page.waitForSelector('text=Saved.');
  await shot('08-customize');

  await page.goto(`${BASE}/projects/${pid}/screenplay`);
  await page.click('button:has-text("Write screenplay")');
  await page.waitForSelector('button:has-text("Approve screenplay")', { timeout: 180000 });
  await shot('09-screenplay');
  await page.click('button:has-text("Approve screenplay")');
  await page.waitForSelector('button:has-text("Approved")');
  log('screenplay approved');

  await page.goto(`${BASE}/projects/${pid}/storyboard`);
  await page.click('button:has-text("Generate storyboard")');
  await page.waitForSelector('button:has-text("Approve all scenes"):not([disabled])', { timeout: 300000 });
  await shot('10-storyboard');
  await page.click('button:has-text("Approve all scenes")');
  await page.waitForSelector('text=Continue to production', { timeout: 30000 });
  log('storyboard approved');

  await page.goto(`${BASE}/projects/${pid}/production`);
  await page.waitForSelector('[data-testid=estimate-total]');
  await shot('11-estimate');
  await page.check('label:has-text("I approve this estimate") input');
  await page.click('button:has-text("Start production")');
  await page.waitForSelector('[data-testid=overall-progress]', { timeout: 30000 });
  await page.waitForTimeout(8000);
  await shot('12-production-progress');
  await page.waitForSelector('text=Watch in the theatre', { timeout: 900000 });
  await shot('13-production-done');
  log('production complete');

  await page.click('text=Watch in the theatre');
  await page.waitForSelector('[data-testid=theatre-video]');
  const v = await page.evaluate(async () => {
    const el = document.querySelector('[data-testid=theatre-video]');
    el.muted = true;
    await new Promise(r => { if (el.readyState >= 1) r(); else el.addEventListener('loadedmetadata', r, { once: true }); });
    el.currentTime = 30;
    await new Promise(r => el.addEventListener('seeked', r, { once: true }));
    return { duration: el.duration, w: el.videoWidth, h: el.videoHeight };
  });
  console.log('video', JSON.stringify(v));
  await shot('14-theatre');

  await page.goto(BASE + '/dashboard'); await page.waitForLoadState('networkidle'); await shot('15-dashboard');
  if (process.env.E2E_EMAIL) { await page.goto(BASE + '/admin'); await page.waitForSelector('text=Job success rate'); await shot('16-admin'); }
  if (!(v.duration > 150 && v.w > 0)) throw new Error('theatre video is not playable');

  // Isolation: a second user must not be able to open this project.
  await page.click('[aria-label="Sign out"]'); await page.waitForURL(BASE + '/');
  await page.goto(BASE + '/signup');
  await page.fill('input[autocomplete=name]', 'Other User');
  await page.fill('input[type=email]', `other-${Date.now()}@example.com`);
  await page.fill('input[type=password]', 'cinema-2026');
  await page.check('input[type=checkbox]');
  await page.click('button[type=submit]'); await page.waitForURL(/dashboard/);
  await page.goto(`${BASE}/projects/${pid}`);
  await page.waitForSelector('text=Movie not found.', { timeout: 15000 });
  if (await page.locator('[data-testid=project-title]').count()) throw new Error('another user could open this project');
  log('isolation ok: other user gets "Movie not found."');

  console.log('PROJECT', pid);
  const real = errors.filter(e => !/status of (404|409)/.test(e));
  if (real.length) console.log('console errors:', real);
  console.log('E2E PASSED');
  await browser.close();
})().catch(e => { console.error('FAILED', e); process.exit(1); });
