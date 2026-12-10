// Typography, contrast and touch-target audit for every view, the full coverage page and the Quick read drawer.
// Usage: node tests/type_audit.mjs [baseUrl] [outDir]
// Set SERVE_ROOT=<repo> to serve the files from disk through page routes at http://localhost:8765/ (no http server needed).
// Set AUDIT_STRICT=1 to also fail on off-scale sizes/weights and more than 12 combos per view (target once the inline px sizes in index.html are tokenised).
// AUDIT_STRICT=1 also enforces: rendered text contrast (WCAG AA) per view in Light/Dark/Terminal (Light only on mobile),
// the .prov 24px touch-target extension on mobile, and the Today lead headline size (>=26px desktop, >=20px mobile).
// Overlays: the command bar, shortcuts, export dialog, country / theatre / chart / what's new drawers, provenance popover, toast, theatre map card and tooltip
// are opened and audited like views, with role-parity checks against the page (body, .bl, citation markers, uppercase labels, compact popups, toast),
// zero inline font styles in the brief and in every open dialog, no typography change while a chart is exported, and the Terminal date register.
// The maplibre popup needs the CDN script, which is blocked offline, so it is reported as INFO only.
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
    if (/^h[123]$/i.test(el.tagName) && cs.textTransform === 'uppercase' && !el.matches('.kd-g')) uc.push(sel); // .kd-g is the shortcuts group label (label role), not a heading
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
      await ctx.route(url => url.origin === new URL(BASE).origin, r => {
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


    // ---------- Overlays: every popup and dialog is audited like a view, and compared with the page roles ----------
    const closeAll = async () => {
      await page.keyboard.press('Escape').catch(() => {});
      await page.evaluate(() => { document.querySelectorAll('dialog[open]').forEach(d => d.close()); document.querySelectorAll('.prov-pop, .toast').forEach(e => e.remove()); });
      await page.waitForTimeout(150);
    };
    const go = async h => { await closeAll(); await page.evaluate(h => { location.hash = h; }, h); await page.waitForTimeout(1100); };
    const SIG = el => { const cs = getComputedStyle(el), fs = parseFloat(cs.fontSize); return `${fs}px/${cs.lineHeight === 'normal' ? 'normal' : (parseFloat(cs.lineHeight) / fs).toFixed(2)}/${cs.fontWeight}/${cs.letterSpacing}/${cs.textTransform}`; };
    const sigOf = (sel, filter) => page.evaluate(([sel, filter, sigSrc]) => {
      const SIG = new Function('el', sigSrc);
      const els = [...document.querySelectorAll(sel)].filter(e => e.getClientRects().length && (!filter || e.matches(filter)));
      return els.length ? { sig: SIG(els[0]), n: els.length, text: els[0].textContent.trim().slice(0, 30) } : null;
    }, [sel, filter || '', 'const cs=getComputedStyle(el),fs=parseFloat(cs.fontSize);return `${fs}px/${cs.lineHeight==="normal"?"normal":(parseFloat(cs.lineHeight)/fs).toFixed(2)}/${cs.fontWeight}/${cs.letterSpacing}/${cs.textTransform}`']);
    // Uppercase text must use the label role (11px, weight 600, tracking .66px; chips keep their own tracking but still 11px/600).
    const labelScan = rootSel => page.evaluate(rootSel => {
      const CHIP = /pill|grade|stance|flag|badge|conf|chg|prov|stale|status|tier|dchip|sev|sens|own-flag|ev-|new/;
      const out = [];
      for (const root of document.querySelectorAll(rootSel)) for (const el of [root, ...root.querySelectorAll('*')]) {
        if (el.closest('svg, canvas, .maplibregl-map, [hidden]')) continue;
        if (![...el.childNodes].some(n => n.nodeType === 3 && n.textContent.trim())) continue;
        if (!el.getClientRects().length) continue;
        const cs = getComputedStyle(el);
        if (cs.textTransform !== 'uppercase' || cs.visibility === 'hidden') continue;
        const chip = CHIP.test(typeof el.className === 'string' ? el.className : '');
        const fs = parseFloat(cs.fontSize), ls = parseFloat(cs.letterSpacing) || 0;
        const ok = fs === 11 && cs.fontWeight === '600' && (chip || Math.abs(ls - 0.66) < 0.02);
        if (!ok) out.push(`${el.tagName.toLowerCase()}${el.className && typeof el.className === 'string' ? '.' + el.className.trim().split(/\s+/)[0] : ''} "${el.textContent.trim().slice(0, 18)}" ${fs}px/${cs.fontWeight}/${cs.letterSpacing}`);
      }
      return [...new Set(out)];
    }, rootSel);
    const inlineFont = rootSel => page.evaluate(rootSel => [...document.querySelectorAll(rootSel)].reduce((n, r) => n + (r.matches('[style*="font"]') ? 1 : 0) + r.querySelectorAll('[style*="font"]').length, 0), rootSel);
    const opened = [];

    const OVERLAYS = [
      ['command bar', 'dialog#cmd[open]', async () => { await page.evaluate(() => openCmd()); await page.fill('#cmdIn', 'iran'); await page.waitForTimeout(400); }],
      ['shortcuts', 'dialog#kbdDlg[open]', async () => { await page.evaluate(() => openKbd()); }],
      ['export dialog', 'dialog#exportDialog[open]', async () => { await go('brief'); await page.locator('.view[data-view="brief"] .exp').click(); }],
      ['country drawer', 'dialog#drawer[open]', async () => { await page.evaluate(() => openCountry('AE')); }],
      ['theatre drawer', 'dialog#drawer[open]', async () => { await go('theatres'); await page.locator('.view[data-view="theatres"] tr[data-th] td').first().click(); }],
      ['chart drawer', 'dialog#drawer[open]', async () => { await go('markets'); await page.locator('.view[data-view="markets"] [data-equity-chart]').first().click(); }],
      ['what is new drawer', 'dialog#drawer[open]', async () => { await go('overview'); await page.evaluate(() => openNewList('news')); }],
      ['provenance popover', '.prov-pop', async () => { await go('brief'); await page.locator('.prov:visible').first().click(); }],
      ['toast', '.toast', async () => { await go('brief'); await page.locator('#bEmail').click(); }],
      ['theatre map card', '#mapinfo', async () => { await go('theatres'); await page.evaluate(() => { const d = document.getElementById('theatreMap'); if (d) d.open = true; }); await page.waitForTimeout(700); await page.locator('#map svg g.mk').first().click({ force: true }); }],
      ['theatre map tooltip', '#mtip', async () => { await go('theatres'); await page.evaluate(() => { const d = document.getElementById('theatreMap'); if (d) d.open = true; }); await page.waitForTimeout(700); const b = await page.locator('#map svg g.mk').first().boundingBox(); await page.mouse.move(b.x + b.width / 2, b.y + b.height / 2); }],
    ];
    for (const [label, root, open] of OVERLAYS) {
      if (mobile && label === 'theatre map tooltip') { info(`${name} overlay ${label}: hover only, not exercised on touch`); continue; }
      let ok = true;
      try { await closeAll(); await open(); await page.waitForSelector(root, { state: 'visible', timeout: 4000 }); await page.waitForTimeout(350); } catch (e) { ok = false; check(false, `${name} overlay ${label}: could not be opened (${String(e.message).split('\n')[0].slice(0, 80)})`); }
      if (!ok) continue;
      opened.push(label);
      await audit(`overlay ${label}`, root);
      const inl = await inlineFont(root);
      check(inl === 0, `${name} overlay ${label}: no inline font styles in the rendered DOM (${inl})`);
      const lab = await labelScan(root);
      check(lab.length === 0, `${name} overlay ${label}: uppercase text is the 11px/600 label role${lab.length ? ' | ' + lab.slice(0, 5).join('; ') : ''}`);
      await page.screenshot({ path: `${OUT}${name}-overlay-${label.replace(/\W+/g, '-')}.png` }).catch(() => {});
    }
    await closeAll();
    const maplibre = await page.evaluate(() => !!document.querySelector('.maplibregl-popup'));
    if (!maplibre) info(`${name} maplibre popup: not covered (map library is loaded from a CDN that is blocked offline)`);

    // Command input: 16px on touch so iOS does not zoom, 14px with a fine pointer.
    await page.evaluate(() => openCmd());
    const cmdPx = await page.evaluate(() => parseFloat(getComputedStyle(document.getElementById('cmdIn')).fontSize));
    check(cmdPx === (mobile ? 16 : 14), `${name} command input font-size ${cmdPx}px (${mobile ? '16px on touch, no iOS zoom' : '14px with a fine pointer'})`);
    await closeAll();

    // Shortcuts dialog: group labels are the amber 11px label role; commands never break mid-word.
    await page.evaluate(() => openKbd()); await page.waitForTimeout(300);
    const kbd = await page.evaluate(() => {
      const g = [...document.querySelectorAll('dialog#kbdDlg h3.kd-g')].map(e => { const cs = getComputedStyle(e); return `${cs.fontSize}/${cs.fontWeight}/${cs.textTransform}`; });
      const broken = [...document.querySelectorAll('dialog#kbdDlg .kd-r code, dialog#kbdDlg .kd-r kbd')].filter(e => {
        const cs = getComputedStyle(e); const r = e.getBoundingClientRect(); const lh = parseFloat(cs.lineHeight) || parseFloat(cs.fontSize) * 1.35;
        return cs.whiteSpace !== 'nowrap' || r.height > lh + 8 || e.scrollWidth > e.clientWidth + 1;
      }).map(e => e.textContent);
      return { g: [...new Set(g)], broken };
    });
    check(kbd.g.length === 1 && kbd.g[0] === '11px/600/uppercase', `${name} shortcuts: group labels are 11px/600 uppercase (${kbd.g.join(', ')})`);
    check(kbd.broken.length === 0, `${name} shortcuts: commands do not wrap or clip mid-word${kbd.broken.length ? ' | ' + kbd.broken.join(', ') : ''}`);
    await closeAll();

    // ---------- Role parity: the same role renders identically in the page and in a popup ----------
    await go('brief');
    const pageBody = await sigOf('#bBody .bsec li');
    const pageBl = await sigOf('#bBody .bl');
    const pageFn = await sigOf('#bBody button.fn:not(.fn-link):not(.srclink)');
    const pageH3 = await page.evaluate(() => [...document.querySelectorAll('#bBody h3')].filter(e => e.getClientRects().length).map(e => { const cs = getComputedStyle(e); return `${cs.fontSize}/${cs.fontWeight}/${cs.color}/${cs.textTransform}`; }));
    const briefLabels = await labelScan('#bBody, .view[data-view="brief"] aside');
    check(briefLabels.length === 0, `${name} brief: uppercase text is the 11px/600 label role${briefLabels.length ? ' | ' + briefLabels.slice(0, 5).join('; ') : ''}`);
    check(pageBody && pageBl && pageFn, `${name} brief: body list item, bottom line and citation marker are present`);
    await page.evaluate(() => openCountry('AE')); await page.waitForTimeout(600);
    const dlgBody = await sigOf('dialog#drawer[open] .overlay-body p:not(.mute):not(.prov-line):not(.bl):not(.note):not(.eyebrow)');
    const dlgLi = await sigOf('dialog#drawer[open] .overlay-body li');
    const dlgBl = await sigOf('dialog#drawer[open] .bl');
    const dlgFn = await sigOf('dialog#drawer[open] button.fn:not(.fn-link):not(.srclink)');
    const dlgLink = await sigOf('dialog#drawer[open] button.fn.fn-link');
    const same = (a, b, what) => check(!!a && !!b && a.sig === b.sig, `${name} role parity ${what}: page ${a ? a.sig : 'missing'} = dialog ${b ? b.sig : 'missing'}`);
    same(pageBody, dlgBody, 'body text (brief list item vs country drawer paragraph)');
    same(pageBody, dlgLi, 'body text (brief list item vs country drawer list item)');
    same(pageBl, dlgBl, '.bl bottom line (brief vs country drawer)');
    same(pageFn, dlgFn, 'citation marker');
    check(!!pageFn && pageFn.sig.startsWith('11px/') && (!dlgFn || dlgFn.sig.startsWith('11px/')), `${name} citation marker is 11px in the brief and the country drawer`);
    const mk = await page.evaluate(() => [...document.querySelectorAll('#bBody button.fn:not(.fn-link):not(.srclink), dialog[open] button.fn:not(.fn-link):not(.srclink)')].filter(e => e.getClientRects().length).map(e => getComputedStyle(e).verticalAlign));
    check(mobile ? mk.length > 0 : (mk.length > 0 && mk.every(v => v === 'super')), `${name} citation markers are superscript${mobile ? ' (middle on touch so the 44px target stays inline)' : ''} (${[...new Set(mk)].join(', ')})`);
    check(!dlgLink || /^14px\//.test(dlgLink.sig), `${name} source-title link (.fn-link) is 14px body size, not a marker${dlgLink ? ' (' + dlgLink.sig + ')' : ''}`);
    const lb = await page.evaluate(() => { const l = document.querySelector('dialog#drawer[open] button.fn.fn-link'); return l ? getComputedStyle(l).verticalAlign : 'baseline'; });
    check(lb === 'baseline', `${name} source-title link sits on the baseline (${lb})`);
    await closeAll();

    // The brief: one heading style, list measure capped like paragraphs, judgments leaded like other lists, no inline type.
    await go('brief');
    check(new Set(pageH3).size === 1, `${name} brief: every section heading (h3) shares one size, weight and colour (${[...new Set(pageH3)].length} styles)`);
    const brief = await page.evaluate(() => {
      // 72ch is measured in each element's own font, with an absolutely positioned probe, and compared with the element's content width.
      let over = 0, w72 = 0, widest = 0;
      for (const e of document.querySelectorAll('#bBody .bsec li, #bBody .kj li, #bBody .bl, #bBody .bsec p')) {
        if (!e.getClientRects().length) continue;
        const probe = document.createElement('span'); probe.style.cssText = 'position:absolute;width:72ch;height:0;visibility:hidden'; e.appendChild(probe);
        const m = probe.getBoundingClientRect().width; probe.remove();
        const cs = getComputedStyle(e), content = e.getBoundingClientRect().width - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight) - parseFloat(cs.borderLeftWidth) - parseFloat(cs.borderRightWidth);
        if (content > m + 1) over++;
        if (content > widest) { widest = content; w72 = m; }
      }
      const lhr = e => { const cs = getComputedStyle(e); return (parseFloat(cs.lineHeight) / parseFloat(cs.fontSize)).toFixed(2); };
      const kj = document.querySelector('#bBody .kj li'), bl = document.querySelector('#bBody .bsec li');
      return { over, w72: Math.round(w72), widest: Math.round(widest), kj: kj ? lhr(kj) : null, li: lhr(bl), time: document.getElementById('bDate').tagName, dt: document.getElementById('bDate').getAttribute('datetime') };
    });
    check(brief.over === 0, `${name} brief: list items, judgments, bottom line and paragraphs stay within 72ch (widest ${brief.widest}px, 72ch = ${brief.w72}px, ${brief.over} over)`);
    check(brief.kj === brief.li, `${name} brief: key judgments (${brief.kj}) are leaded like list items (${brief.li})`);
    check(brief.time === 'TIME' && /^\d{4}-\d{2}-\d{2}$/.test(brief.dt || ''), `${name} brief: the date is a <time datetime> element (${brief.time} ${brief.dt})`);
    for (const rs of ['#bBody', '.view[data-view="brief"] aside']) {
      const n = await inlineFont(rs);
      check(n === 0, `${name} brief: no inline font styles in ${rs} (${n})`);
    }
    const srcInline = (fs.readFileSync(path.join(__dirname, '..', 'index.html'), 'utf8').match(/style="[^"]*font/g) || []).length;
    check(srcInline === 0, `${name} index.html source: inline font styles at the ratchet of 0 (${srcInline})`);

    // Toast owns its font: identical on the page and over a dialog.
    await go('brief');
    // toast() appends a div.toast to the open dialog or to the body; the same markup is built here.
    const makeToast = () => page.evaluate(() => { const t = document.createElement('div'); t.className = 'toast'; t.setAttribute('role', 'status'); t.textContent = 'Type parity check'; (document.querySelector('.desk-dialog[open]') || document.body).appendChild(t); });
    await makeToast();
    const toastPage = await sigOf('.toast');
    await page.evaluate(() => document.querySelectorAll('.toast').forEach(e => e.remove()));
    await page.evaluate(() => openCountry('AE')); await page.waitForTimeout(500);
    await makeToast();
    await page.waitForTimeout(200);
    const toastDlg = await page.evaluate(() => { const t = [...document.querySelectorAll('.toast')].pop(); const cs = getComputedStyle(t), fs = parseFloat(cs.fontSize); return `${fs}px/${(parseFloat(cs.lineHeight) / fs).toFixed(2)}/${cs.fontWeight}/${cs.letterSpacing}/${cs.textTransform}`; });
    check(!!toastPage && toastPage.sig === toastDlg && /^14px\/1\.35\/400\//.test(toastDlg), `${name} toast: 14px/1.35/400 on the page (${toastPage && toastPage.sig}) and over a dialog (${toastDlg})`);
    await closeAll();

    // Compact popups (theatre map card and tooltip): 12px/1.35/400 base, 14px/650 title, no off-scale weight.
    for (const [label, sel] of [['theatre map card', '#mapinfo'], ['theatre map tooltip', '#mtip']]) {
      if (mobile && label.endsWith('tooltip')) continue; // hover only
      await go('theatres');
      await page.evaluate(() => { const d = document.getElementById('theatreMap'); if (d) d.open = true; }); await page.waitForTimeout(700);
      const b = await page.locator('#map svg g.mk').first().boundingBox();
      if (label.endsWith('card')) await page.locator('#map svg g.mk').first().click({ force: true }); else await page.mouse.move(b.x + b.width / 2, b.y + b.height / 2);
      await page.waitForTimeout(400);
      const pop = await page.evaluate(sel => {
        const r = document.querySelector(sel); if (!r || !r.getClientRects().length) return null;
        const f = e => { const cs = getComputedStyle(e), fs = parseFloat(cs.fontSize); return `${fs}/${(parseFloat(cs.lineHeight) / fs).toFixed(2)}/${cs.fontWeight}`; };
        const t = r.querySelector('b, h3'), p = r.querySelector('p');
        return { base: f(r), title: t ? f(t) : null, p: p ? f(p) : null };
      }, sel);
      check(!!pop && pop.base === '12/1.35/400', `${name} ${label}: compact base 12px/1.35/400 (${pop && pop.base})`);
      check(!!pop && (!pop.title || /^14\/1\.2\d?\/650$/.test(pop.title)), `${name} ${label}: title 14px/650 (${pop && pop.title})`);
      check(!!pop && (!pop.p || pop.p === '12/1.35/400'), `${name} ${label}: paragraph stays on the compact size (${pop && pop.p})`);
    }
    await closeAll();

    // Export: the page keeps every type rule while a chart is exported (no flash back to the legacy typography).
    await go('theatres');
    await page.evaluate(() => { const d = document.getElementById('theatreMap'); if (d) d.open = true; }); await page.waitForTimeout(700);
    // chartPng is not global, so the real button drives it; observers record the page typography at every class change and animation frame.
    await page.evaluate(() => {
      const root = document.documentElement, probe = () => { const b = document.querySelector('#bBody .bl'), p = document.querySelector('.view[data-view="theatres"] td'); const f = e => { const cs = getComputedStyle(e); return `${cs.fontSize}/${cs.lineHeight}/${cs.fontWeight}/${cs.fontFamily}`; }; return { term: root.classList.contains('term'), exporting: root.classList.contains('exporting'), bl: f(b), td: f(p) }; };
      const X = window.__exp = { before: probe(), samples: [], on: true };
      X.mo = new MutationObserver(() => X.samples.push(probe())); X.mo.observe(root, { attributes: true, attributeFilter: ['class', 'data-theme'] });
      (function tick() { if (X.on) { X.samples.push(probe()); requestAnimationFrame(tick); } })();
      window.__probe = probe;
    });
    await page.locator('#theatreMap [data-png="map"]').click();
    await page.waitForTimeout(1500);
    const exp = await page.evaluate(() => { const X = window.__exp; X.on = false; X.mo.disconnect(); return { before: X.before, samples: X.samples, after: window.__probe() }; });
    const during = exp.samples.filter(s => s.exporting);
    check(during.length > 0, `${name} export: the exporting state was observed (${during.length} samples of ${exp.samples.length})`);
    check(exp.samples.every(s => s.term && s.bl === exp.before.bl && s.td === exp.before.td), `${name} export: html.term and the brief and table type never change while exporting (${exp.before.bl.split('/').slice(0, 3).join('/')})`);
    check(!exp.after.exporting && exp.after.term, `${name} export: the page is restored afterwards (exporting ${exp.after.exporting}, term ${exp.after.term})`);
    check(!/classList\.remove\("term"\)/.test(fs.readFileSync(path.join(__dirname, '..', 'index.html'), 'utf8')), `${name} index.html: no export path removes the term class`);
    await closeAll();

    // Terminal: the brief date is in the data register like the Today date, and key-number labels stay sans.
    if (!mobile) {
      await go('brief');
      // The fixture brief has no key numbers; the block renderBrief() builds is inserted so its type roles are exercised.
      await page.evaluate(() => { document.querySelector('#bBody').insertAdjacentHTML('afterbegin', '<div class="knum"><div><small>Brent</small><b>91</b><span>+1.2% d/d</span></div></div>'); document.querySelector('meta[name="color-scheme"]').content = 'dark'; document.documentElement.dataset.skin = 'terminal'; });
      await page.waitForTimeout(300);
      const term = await page.evaluate(() => { const ff = id => getComputedStyle(document.getElementById(id)).fontFamily; const k = document.querySelector('#bBody .knum small'); return { b: ff('bDate'), t: ff('todayDate'), small: k ? getComputedStyle(k).fontFamily : null, big: document.querySelector('#bBody .knum b') ? getComputedStyle(document.querySelector('#bBody .knum b')).fontFamily : null }; });
      const isMono = f => /ui-monospace|SF Mono|Consolas|Liberation Mono|monospace/.test(f || '');
      check(isMono(term.b) && term.b === term.t, `${name} terminal: #bDate uses the data face like #todayDate (${(term.b || '').split(',')[0]})`);
      check(!!term.small && !isMono(term.small), `${name} terminal: .knum labels stay sans (${(term.small || 'missing').split(',')[0]})`);
      check(isMono(term.big), `${name} terminal: .knum values use the data face (${(term.big || 'missing').split(',')[0]})`);
      await page.evaluate(() => { delete document.documentElement.dataset.skin; document.querySelector('meta[name="color-scheme"]').content = 'light'; });
    }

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
