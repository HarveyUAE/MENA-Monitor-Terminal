import { chromium } from 'playwright';
import fs from 'node:fs';
import { spawn } from 'node:child_process';
const req = JSON.parse(fs.readFileSync('request.json')), OUT = process.env.OUT, BASE = 'http://localhost:8765/';
const browser = await chromium.launch();
const shot = async s => {
  const w = s.w || 1440, h = s.h || (w < 600 ? 844 : 900), name = s.name || `${(s.hash || 'overview').replace(/[^a-z0-9]+/gi, '-')}-${w}${s.theme ? '-' + s.theme : ''}`;
  const ctx = await browser.newContext({ viewport: { width: w, height: h }, deviceScaleFactor: s.dpr || 1, isMobile: w < 600, hasTouch: w < 600, reducedMotion: 'reduce' });
  const page = await ctx.newPage(), errs = [];
  page.on('pageerror', e => errs.push(String(e).slice(0, 200)));
  try {
    if (s.theme || s.store) await page.addInitScript(o => { for (const [k, v] of Object.entries(o)) localStorage.setItem(k, v); }, { ...(s.store || {}) });
    await page.goto(BASE + '#' + (s.hash || 'overview'), { waitUntil: 'load' });
    await page.waitForTimeout(s.wait || 3500);
    if (s.js) { const r = await page.evaluate(s.js); if (r !== undefined) console.log(name, 'JS', JSON.stringify(r)); await page.waitForTimeout(700); }
    const m = await page.evaluate(() => ({ sw: document.documentElement.scrollWidth, cw: document.documentElement.clientWidth, h: document.documentElement.scrollHeight }));
    if (!s.noshot) await page.screenshot({ path: `${OUT}/${name}.png`, fullPage: s.full !== false, ...(s.clip ? { clip: s.clip } : {}) });
    console.log(name, JSON.stringify(m), errs.length ? 'ERR ' + errs.join(' | ') : '');
  } catch (e) { console.log(name, 'FAILED', String(e).slice(0, 300)); }
  await ctx.close();
};
const q = [...(req.shots || [])];
await Promise.all(Array.from({ length: 4 }, async () => { while (q.length) await shot(q.shift()); }));
await browser.close();
const run = f => new Promise(res => { const p = spawn('node', [`tests/${f}.mjs`, BASE, `${process.cwd()}/${OUT}/${f}`], { cwd: process.env.SITE, env: { ...process.env, ROOT: fs.realpathSync(process.env.SITE), SERVE_ROOT: fs.realpathSync(process.env.SITE) } }); let o = ''; p.stdout.on('data', d => o += d); p.stderr.on('data', d => o += d); const t = setTimeout(() => p.kill(), 280000); p.on('close', c => { clearTimeout(t); console.log(`\n#### ${f} exit ${c}\n` + o.split('\n').filter(l => !/^PASS|^ok /.test(l)).join('\n').slice(0, 5000)); res(); }); });
const smokes = [...(req.smokes || [])];
await Promise.all(Array.from({ length: 3 }, async () => { while (smokes.length) { const f = smokes.shift(); fs.mkdirSync(`${OUT}/${f}`, { recursive: true }); await run(f); } }));
if (req.script) await new Promise(r => { const p = spawn('node', ['extra.mjs'], { stdio: 'inherit', env: process.env }); p.on('close', r); });
