// Typography, contrast and touch-target audit for every view, the full coverage page and the Quick read drawer.
// Usage: node tests/type_audit.mjs [baseUrl] [outDir]
// Set SERVE_ROOT=<repo> to serve the files from disk through page routes at http://localhost:8765/ (no http server needed).
// Set AUDIT_STRICT=1 to also fail on off-scale sizes/weights and more than 12 combos per view (target once the inline px sizes in index.html are tokenised).
// AUDIT_STRICT=1 also enforces: rendered text contrast (WCAG AA) per view in Light/Dark/Terminal (Light only on mobile),
// the .prov 24px touch-target extension on mobile, and the Today lead headline size (>=26px desktop, >=20px mobile).
// Set AUDIT_ONLY=desktop|mobile to run one viewport.
// Set AUDIT_REPORT=1 to print each view's distinct size/line-height/weight combinations.
// Exit code = number of failed checks. Lines starting INFO are layout observations owned by other packages and do not fail.
import { chromium } from 'playwright';
import { fileURLToPath } from 'node:url';
import fs from 'node:fs';
import path from 'node:path';
const __dirname = path.dirname(fileURLToPath(import.meta.url));
const BASE = process.argv[2] || 'http://localhost:8765/';
const OUT = (process.argv[3] || path.join(__dirname, 'out')) + '/';
const fails = [];
const check = (ok, msg) => { console.log((ok ? 'PASS ' : 'FAIL ') + msg); if (!ok) fails.push(msg); };
const info = msg => console.log('INFO ' + msg);
const TYPES = { html: 'text/html', js: 'text/javascript', css: 'text/css', json: 'application/json', geojson: 'application/json' };
const VIEWS = ['overview','wires','situation','scenarios','scorecards','theatres','exposure','brief','reports','countries','ask','markets','map','tv','following','alerts','method'];
const SIZES = new Set([11, 12, 14, 16, 20, 26]);
const WEIGHTS = new Set([400, 500, 600, 650]);
const MAX_COMBOS = 12;
const STRICT = !!process.env.AUDIT_STRICT;
// Failing in strict mode, INFO otherwise.
const soft = (ok, msg) => (STRICT ? check(ok, msg) : ok ? check(true, msg) : info('(target, enforced with AUDIT_STRICT=1) ' + msg));

// Rendered text contrast. Blends each text element's colour over the nearest opaque ancestor background.
// Skips svg, canvas, the map, [disabled], [hidden], and anything under an ancestor with a gradient or image background
// (the real colour is then unknowable from CSS, e.g. heatmap cells).
const scanContrast = () => {
  const cv = document.createElement('canvas'); cv.width = cv.height = 1;
  const cx = cv.getContext('2d', { willReadFrequently: true });
  const cache = new Map();
  const parse = c => {
    if (cache.has(c)) return cache.get(c);
    // Exact parse of the serialisations getComputedStyle emits: rgb()/rgba() and color(srgb r g b / a) (what color-mix() yields).
    // Canvas readback is lossy for low alpha (premultiplied 8-bit), so it is only the fallback for other colour spaces.
    const num = (t, i) => t.endsWith('%') ? parseFloat(t) / 100 * (i === 3 ? 1 : 255) : parseFloat(t);
    let m = c.match(/^rgba?\(\s*([\d.]+)[ ,]+([\d.]+)[ ,]+([\d.]+)(?:\s*[,/]\s*([\d.]+%?))?\s*\)$/);
    if (m) { const v = [+m[1], +m[2], +m[3], m[4] === undefined ? 1 : num(m[4], 3)]; cache.set(c, v); return v; }
    m = c.match(/^color\(srgb\s+([-\d.e]+)\s+([-\d.e]+)\s+([-\d.e]+)(?:\s*\/\s*([\d.]+%?))?\s*\)$/);
    if (m) { const k = x => Math.min(255, Math.max(0, parseFloat(x) * 255)); const v = [k(m[1]), k(m[2]), k(m[3]), m[4] === undefined ? 1 : num(m[4], 3)]; cache.set(c, v); return v; }
    cx.clearRect(0, 0, 1, 1); cx.fillStyle = '#000'; cx.fillStyle = c; cx.fillRect(0, 0, 1, 1);
    const d = cx.getImageData(0, 0, 1, 1).data;
    // Canvas premultiplies; recover straight alpha from a second paint over white if translucent.
    let v;
    if (d[3] === 255 || d[3] === 0) v = [d[0], d[1], d[2], d[3] / 255];
    else { cx.clearRect(0, 0, 1, 1); cx.fillStyle = c; cx.fillRect(0, 0, 1, 1); const e = cx.getImageData(0, 0, 1, 1).data; const a = e[3] / 255; v = [Math.round(e[0] / a), Math.round(e[1] / a), Math.round(e[2] / a), a]; }
    cache.set(c, v); return v;
  };
  const over = (f, b) => [0, 1, 2].map(i => f[i] * f[3] + b[i] * (1 - f[3]));
  const lum = ([r, g, b]) => { const f = v => { v /= 255; return v <= .03928 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4; }; return .2126 * f(r) + .7152 * f(g) + .0722 * f(b); };
  const ratio = (a, b) => { const [x, y] = [lum(a), lum(b)].sort((m, n) => n - m); return (x + .05) / (y + .05); };
  const nm = e => e.tagName.toLowerCase() + (typeof e.className === 'string' && e.className.trim() ? '.' + e.className.trim().split(/\s+/).slice(0, 2).join('.') : '') + (e.id ? '#' + e.id : '');
  const out = [];
  const scopes = [...document.querySelectorAll('.view:not([hidden]), dialog[open]')];
  for (const sc of scopes) for (const el of sc.querySelectorAll('*')) {
    if (el.closest('svg, canvas, .maplibregl-map, .map-stage, script, style, [hidden], [disabled], [aria-disabled="true"]')) continue;
    if (![...el.childNodes].some(n => n.nodeType === 3 && n.textContent.trim())) continue;
    const r = el.getBoundingClientRect();
    if (!r.width || !r.height) continue;
    const cs = getComputedStyle(el);
    if (cs.visibility === 'hidden' || cs.display === 'none') continue;
    // Walk up for the backdrop.
    let bg = [255, 255, 255], layers = [], skip = false;
    for (let a = el; a; a = a.parentElement) {
      const s = getComputedStyle(a);
      if (s.backgroundImage !== 'none') { skip = true; break; }
      const c = parse(s.backgroundColor);
      if (c[3] > 0) { layers.push(c); if (c[3] === 1) break; }
    }
    if (skip) continue;
    const rootBg = parse(getComputedStyle(document.documentElement).backgroundColor);
    const base = layers.length && layers[layers.length - 1][3] === 1 ? layers.pop() : (rootBg[3] ? rootBg : [255, 255, 255, 1]);
    bg = base.slice(0, 3);
    while (layers.length) bg = over(layers.pop(), bg);
    const fgc = parse(cs.color);
    const fg = over([fgc[0], fgc[1], fgc[2], fgc[3] * (parseFloat(cs.opacity) || 1)], bg);
    const fsz = parseFloat(cs.fontSize), fw = parseInt(cs.fontWeight, 10);
    const need = (fsz >= 24 || (fsz >= 18.66 && fw >= 600)) ? 3 : 4.5;
    const cr = ratio(fg, bg);
    if (cr < need) out.push({ sel: nm(el) + (el.getAttribute('aria-pressed') === 'true' ? '[pressed]' : '') + (!(typeof el.className === 'string' && el.className.trim()) && el.parentElement ? ' < ' + nm(el.parentElement) : ''), cr: Math.round(cr * 100) / 100, need, text: el.textContent.trim().slice(0, 24) });
  }
  return out;
};

// Collect what is painted inside `root`: text nodes with their computed type, plus heading and numeral checks.
const collect = root => {
  const q = typeof root === 'string' ? document.querySelector(root) : root;
  if (!q) return null;
  const combos = {}, fams = {}, bad = [];
  let uc = [], tnum = [];
  const mono = document.documentElement.dataset.skin === 'terminal';
  for (const el of q.querySelectorAll('*')) {
    if (el.closest('svg, .maplibregl-map, .map-stage, canvas, script, style, [hidden]')) continue;
    const r = el.getBoundingClientRect();
    if (!r.width || !r.height) continue;
    const cs = getComputedStyle(el);
    if (cs.visibility === 'hidden' || cs.display === 'none') continue;
    const nm = e => e.tagName.toLowerCase() + (typeof e.className === 'string' && e.className.trim() ? '.' + e.className.trim().split(/\s+/).slice(0, 2).join('.') : '') + (e.id ? '#' + e.id : '');
    const sel = nm(el) + (typeof el.className === 'string' && el.className.trim() ? '' : ' < ' + (el.parentElement ? nm(el.parentElement) : ''));
    if (/^h[123]$/i.test(el.tagName) && cs.textTransform === 'uppercase') uc.push(sel);
    if ((el.matches('time, td, .num, .kpi .val')) && !cs.fontVariantNumeric.includes('tabular-nums')) tnum.push(sel);
    if (![...el.childNodes].some(n => n.nodeType === 3 && n.textContent.trim())) continue;
    const fam = cs.fontFamily.split(',')[0].replace(/"/g, '').trim();
    fams[fam] = (fams[fam] || 0) + 1;
    const fs = parseFloat(cs.fontSize), fw = parseInt(cs.fontWeight, 10);
    const key = `${cs.fontSize}/${cs.lineHeight}/${cs.fontWeight}`;
    combos[key] = combos[key] || { n: 0, ex: [] };
    combos[key].n++;
    if (combos[key].ex.length < 3) combos[key].ex.push(sel);
    if (!(fs === 11 || fs === 12 || fs === 14 || fs === 16 || fs === 20 || fs === 26) || ![400, 500, 600, 650].includes(fw)) bad.push(`${sel} ${fs}px/${fw}`);
  }
  return { combos, fams, bad: [...new Set(bad)], uc: [...new Set(uc)], tnum: [...new Set(tnum)], mono };
};

const rgb = c => c.match(/[\d.]+/g).slice(0, 3).map(Number);
const lum = ([r, g, b]) => { const f = v => { v /= 255; return v <= .03928 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4; }; return .2126 * f(r) + .7152 * f(g) + .0722 * f(b); };
const ratio = (a, b) => { const [x, y] = [lum(rgb(a)), lum(rgb(b))].sort((m, n) => n - m); return (x + .05) / (y + .05); };

(async () => {
  fs.mkdirSync(OUT, { recursive: true });
  const proxy = process.env.HTTPS_PROXY || process.env.https_proxy;
  const browser = await chromium.launch({
    ...(proxy ? { proxy: { server: proxy, bypass: 'localhost,127.0.0.1' } } : {}),
    ...(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {}),
  });
  for (const [name, vp, mobile] of [['desktop', { width: 1440, height: 900 }, false], ['mobile', { width: 390, height: 844 }, true]].filter(c => !process.env.AUDIT_ONLY || c[0] === process.env.AUDIT_ONLY)) {
    const ctx = await browser.newContext({ viewport: vp, deviceScaleFactor: 1, isMobile: mobile, hasTouch: mobile, ignoreHTTPSErrors: true });
    if (process.env.SERVE_ROOT) {
      await ctx.route(url => url.origin !== new URL(BASE).origin, route => route.abort());
      await ctx.route(/^http:\/\/localhost:8765\//, r => {
        let p = new URL(r.request().url()).pathname; if (p.endsWith('/')) p += 'index.html';
        const f = process.env.SERVE_ROOT + p;
        if (!fs.existsSync(f) || fs.statSync(f).isDirectory()) return r.fulfill({ status: 404, body: '' });
        r.fulfill({ status: 200, contentType: TYPES[f.split('.').pop()] || 'application/octet-stream', body: fs.readFileSync(f) });
      });
    }
    const page = await ctx.newPage();
    if (process.env.SERVE_ROOT) {
      const snapshot = JSON.parse(fs.readFileSync(path.join(process.env.SERVE_ROOT, 'data/feed.json'), 'utf8'));
      const now = new Date(snapshot.lastSuccessfulCheck || snapshot.checkedAt);
      await page.clock.setFixedTime(new Date(+now + 15 * 60000));
    }
    await page.addInitScript(() => { try { localStorage.setItem('color-scheme', 'light'); } catch {} });
    await page.goto(BASE + '#overview', { waitUntil: 'domcontentloaded' });
    await page.locator('#todayLead h3 a').first().waitFor();
    await page.waitForTimeout(800);

    const audit = async (label, root) => {
      const R = await page.evaluate(collect, root);
      if (!R) { check(false, `${name} ${label}: root ${root} missing`); return; }
      const combos = Object.keys(R.combos).length;
      if (process.env.AUDIT_REPORT) {
        console.log(`== ${name} ${label}: ${combos} combos, families ${JSON.stringify(R.fams)}`);
        Object.entries(R.combos).sort((a, b) => b[1].n - a[1].n).forEach(([k, o]) => console.log(`   ${k} x${o.n} ${o.ex.join(' ')}`));
      }
      const fam0 = Object.keys(R.fams);
      check(fam0.every(f => /system-ui|-apple-system|BlinkMacSystemFont|Segoe UI|Noto Sans Arabic|sans-serif/.test(f) || (R.mono && /ui-monospace|SF Mono|Consolas|Liberation Mono|monospace/.test(f))),
        `${name} ${label}: sans family only (${fam0.join(', ')})`);
      const strict = !!process.env.AUDIT_STRICT;
      const soft = (ok, msg) => (strict ? check(ok, msg) : ok ? check(true, msg) : info('(target, enforced with AUDIT_STRICT=1) ' + msg));
      soft(R.bad.length === 0, `${name} ${label}: sizes in {11,12,14,16,20,26} and weights in {400,500,600,650}${R.bad.length ? ' | off-scale: ' + R.bad.slice(0, 8).join('; ') : ''}`);
      soft(combos <= MAX_COMBOS, `${name} ${label}: ${combos} distinct size/line-height/weight combos (max ${MAX_COMBOS})`);
      check(R.uc.length === 0, `${name} ${label}: no uppercase h1/h2/h3${R.uc.length ? ' | ' + R.uc.join(', ') : ''}`);
      check(R.tnum.length === 0, `${name} ${label}: tabular-nums on time, td, .num, .kpi .val${R.tnum.length ? ' | ' + R.tnum.join(', ') : ''}`);
    };

    for (const v of VIEWS) {
      await page.evaluate(v => { location.hash = v; }, v);
      await page.waitForTimeout(1200);
      await audit(`view ${v}`, `.view[data-view="${v}"]:not([hidden])`);
      const geom = await page.evaluate(() => ({ h: document.documentElement.scrollHeight, sw: document.documentElement.scrollWidth, iw: innerWidth }));
      check(geom.sw <= geom.iw + 1, `${name} view ${v}: no horizontal page scroll (${geom.sw} <= ${geom.iw})`);
      if (name === 'mobile') info(`mobile ${v} page height ${geom.h}px`);
    }

    // Full coverage page
    await page.evaluate(() => { location.hash = 'overview'; });
    await page.locator('#todayLead h3 a').first().click();
    await page.waitForSelector('.event-paper');
    await page.waitForTimeout(800);
    await audit('event page', '.view[data-view="event"]:not([hidden])');
    info(`${name} event page height ${await page.evaluate(() => document.documentElement.scrollHeight)}px`);

    // Quick read drawer
    await page.evaluate(() => { location.hash = 'wires'; });
    await page.waitForTimeout(1200);
    await page.waitForSelector('#feed .item');
    await page.evaluate(() => openReader('n:0'));
    await page.getByRole('dialog').waitFor();
    await page.waitForTimeout(400);
    await audit('reader drawer', 'dialog[open]');
    const fonts = await page.getByRole('dialog').evaluate(el => ['#drTitle', '.story-meta time', '.story-summary', '.story-actions .btn', '.story-reports button']
      .map(s => el.querySelector(s)).filter(Boolean).map(e => getComputedStyle(e).fontFamily));
    check(new Set(fonts).size === 1, `${name} reader drawer: one font family across title, meta, summary, buttons, reports`);
    const title = await page.getByRole('dialog').evaluate(el => {
      const t = parseFloat(getComputedStyle(el.querySelector('#drTitle')).fontSize);
      const s = el.querySelector('.story-summary');
      return { t, s: s ? parseFloat(getComputedStyle(s).fontSize) : 0 };
    });
    check(title.t >= title.s, `${name} reader drawer: title (${title.t}px) is not smaller than summary (${title.s}px)`);
    if (mobile) {
      const small = await page.getByRole('dialog').evaluate(el => [...el.querySelectorAll('button:not(.prov), a.btn, summary, [role="tab"]')]
        .filter(b => { const r = b.getBoundingClientRect(); return r.width && r.height && r.height < 43.5; }).map(b => (b.textContent || b.getAttribute('aria-label') || '').trim().slice(0, 24)));
      check(small.length === 0, `mobile reader drawer: all controls >= 44px${small.length ? ' | ' + small.join(', ') : ''}`);
    }
    await page.keyboard.press('Escape');

    // Touch targets on the main views (mobile only)
    if (mobile) {
      for (const v of ['overview', 'wires', 'scenarios', 'markets']) {
        await page.evaluate(v => { location.hash = v; }, v);
        await page.waitForTimeout(1000);
        const small = await page.evaluate(v => [...document.querySelectorAll(`.view[data-view="${v}"]:not([hidden]) :is(button:not(.prov), a.btn, summary, [role="tab"])`)]
          .filter(b => { const r = b.getBoundingClientRect(); const s = getComputedStyle(b); return r.width && r.height && s.visibility !== 'hidden' && r.height < 43.5; })
          .map(b => (b.textContent || b.getAttribute('aria-label') || '').trim().slice(0, 24)), v);
        const okT = small.length === 0, msgT = `mobile view ${v}: all buttons, a.btn, summary and tabs >= 44px${small.length ? ' | ' + [...new Set(small)].slice(0, 6).join(', ') : ''}`;
        if (process.env.AUDIT_STRICT) check(okT, msgT); else if (okT) check(true, msgT); else info('(target, enforced with AUDIT_STRICT=1) ' + msgT);
      }
    }

    // Rendered text contrast per view, event page and drawer: Light, Dark, Terminal on desktop; Light on mobile.
    const setScheme = scheme => page.evaluate(scheme => {
      document.querySelector('meta[name="color-scheme"]').content = scheme === 'terminal' ? 'dark' : scheme;
      if (scheme === 'terminal') document.documentElement.dataset.skin = 'terminal'; else delete document.documentElement.dataset.skin;
    }, scheme);
    for (const scheme of mobile ? ['light'] : ['light', 'dark', 'terminal']) {
      await setScheme(scheme);
      const bad = new Map();
      const scan = async tag => { for (const o of await page.evaluate(scanContrast)) { const k = `${o.sel} ${o.cr}<${o.need}`; if (!bad.has(k)) bad.set(k, `${o.sel} "${o.text}" ${o.cr} (<${o.need}) [${tag}]`); } };
      for (const v of VIEWS) {
        await page.evaluate(v => { location.hash = v; }, v);
        await page.waitForTimeout(700);
        await scan(v);
      }
      await page.evaluate(() => { location.hash = 'overview'; });
      await page.locator('#todayLead h3 a').first().click();
      await page.waitForSelector('.event-paper');
      await page.waitForTimeout(500);
      await scan('event page');
      await page.evaluate(() => { location.hash = 'wires'; });
      await page.waitForSelector('#feed .item');
      await page.waitForTimeout(500);
      await page.evaluate(() => openReader('n:0'));
      await page.getByRole('dialog').waitFor();
      await page.waitForTimeout(300);
      await scan('reader drawer');
      await page.keyboard.press('Escape');
      const list = [...bad.values()];
      soft(list.length === 0, `${name} ${scheme}: rendered text contrast >= 4.5 (3 for large text), ${list.length} offenders${list.length ? ' | ' + list.slice(0, 40).join('; ') : ''}`);
    }
    await setScheme('light');

    // Today lead headline must be a visual lead (M1).
    await page.evaluate(() => { location.hash = 'overview'; });
    await page.waitForTimeout(600);
    const leadPx = await page.evaluate(() => { const h = document.querySelector('.today-story-lead h3'); return h ? parseFloat(getComputedStyle(h).fontSize) : 0; });
    const leadMin = mobile ? 20 : 26;
    soft(leadPx >= leadMin, `${name} Today lead headline font-size ${leadPx}px >= ${leadMin}px`);

    // .prov hit area: >=24px tall (vertical extension only) on coarse pointers (item 5).
    if (mobile) {
      for (const v of ['overview', 'scenarios', 'markets']) {
        await page.evaluate(v => { location.hash = v; }, v);
        await page.waitForTimeout(1000);
        const res = await page.evaluate(v => {
          const out = { n: 0, bad: [] };
          for (const el of document.querySelectorAll(`.view[data-view="${v}"]:not([hidden]) .prov`)) {
            const s0 = getComputedStyle(el);
            if (s0.visibility === 'hidden' || s0.display === 'none') continue;
            el.scrollIntoView({ block: 'center' });
            const r = el.getBoundingClientRect();
            if (!r.width || !r.height || r.top < 0 || r.bottom > innerHeight) continue;
            out.n++;
            const cx = r.left + r.width / 2, cy = r.top + r.height / 2;
            const hit = (x, y) => { const e = document.elementFromPoint(x, y); return !!e && (e === el || el.contains(e)); };
            const why = [];
            if (!hit(cx, cy - 11)) why.push('top');
            if (!hit(cx, cy + 11)) why.push('bottom');
            if (hit(r.left - 1, cy)) why.push('left-overlap');
            if (hit(r.right + 1, cy)) why.push('right-overlap');
            if (why.length) out.bad.push(`${(el.textContent || '').trim().slice(0, 16)} (${Math.round(r.height)}px: ${why.join(',')})`);
          }
          return out;
        }, v);
        if (!res.n) info(`mobile view ${v}: no visible .prov chips to check`);
        else soft(res.bad.length === 0, `mobile view ${v}: .prov hit area >= 24px tall, no horizontal overlap (${res.n} checked)${res.bad.length ? ' | ' + res.bad.slice(0, 6).join('; ') : ''}`);
      }
    }

    // Contrast of --ink/--mute/--data over --panel and --bg in Light, Dark and Terminal
    await page.evaluate(() => { location.hash = 'overview'; });
    await page.waitForTimeout(500);
    for (const scheme of ['light', 'dark', 'terminal']) {
      const res = await page.evaluate(scheme => {
        const root = document.documentElement;
        document.querySelector('meta[name="color-scheme"]').content = scheme === 'terminal' ? 'dark' : scheme;
        if (scheme === 'terminal') root.dataset.skin = 'terminal'; else delete root.dataset.skin;
        const probe = document.createElement('i'); document.body.appendChild(probe);
        const get = v => { probe.style.color = `var(${v})`; return getComputedStyle(probe).color; };
        const out = Object.fromEntries(['--ink', '--mute', '--data', '--panel', '--bg'].map(v => [v, get(v)]));
        probe.remove(); return out;
      }, scheme);
      for (const fg of ['--ink', '--mute', '--data']) for (const bg of ['--panel', '--bg']) {
        const cr = ratio(res[fg], res[bg]);
        check(cr >= 4.5, `${name} ${scheme}: ${fg} on ${bg} contrast ${cr.toFixed(2)} >= 4.5`);
      }
    }
    await page.evaluate(() => { delete document.documentElement.dataset.skin; });
    await ctx.close();
  }
  await browser.close();
  console.log(fails.length ? `\n${fails.length} FAILED` : '\nAll type audit checks passed');
  process.exit(fails.length);
})();
