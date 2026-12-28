/* The map on Today: real terrain, sea depth and night lights (map/*.webp), country shapes (map/shapes.json) and one lens of
   data at a time. It draws what situation-now.js hands it and keeps no figures of its own.
   Grid: x = (longitude - 26) * 100, y = Mercator degrees below 41N * 100. The pictures and shapes use the same grid. */
window.MenaGulfMap = (() => {
  "use strict";
  const esc = v => String(v ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;"}[c]));
  const merc = la => Math.asinh(Math.tan(la * Math.PI / 180)) * 180 / Math.PI, TOP = merc(41);
  const P = ([lo, la]) => [Math.round((lo - 26) * 1000) / 10, Math.round((TOP - merc(la)) * 1000) / 10];
  const latAt = y => Math.atan(Math.sinh((TOP - y / 100) * Math.PI / 180)) * 180 / Math.PI;
  const PICTURES = {region:[26, 9, 70, 41], gulf:[46.5, 21.5, 61, 31.5], hormuz:[53.9, 24.2, 59.1, 27.9], babelmandeb:[41.2, 11, 45.7, 14.5], suez:[30.2, 28.9, 35, 31.9]};
  const FRAME = {region:[30.1, 66.7, 21.95], small:[31.4, 60.9, 21.6], hormuz:[54.2, 58.85, 26.12], babelmandeb:[41.6, 45.6, 12.75], suez:[30.4, 34.8, 30.4]};   // west, east, middle latitude
  // The usual lanes, by the strait that decides whether a ship can use them. Approximate.
  const LANES = {
    hormuz:[[48.85, 29.5], [49.6, 28.7], [50.9, 27.5], [52.3, 26.6], [53.6, 26.0], [54.7, 26.12], [55.5, 26.32], [56.15, 26.52], [56.5, 26.62], [56.72, 26.42], [56.82, 25.8], [57.2, 25.2], [58.4, 24.7], [60.0, 23.6], [61.4, 21.6], [64.0, 19.6], [68, 17.6]],
    babelmandeb:[[61.4, 21.6], [59.3, 18.3], [56, 15.9], [52, 13.8], [48.5, 12.6], [45.2, 12.1], [43.9, 12.2], [43.35, 12.52], [43.12, 13.0], [42.75, 13.9], [41.9, 15.2], [40.6, 17.3], [39.1, 19.6], [37.9, 21.8]],
    suez:[[37.9, 21.8], [36.4, 24.6], [35.0, 26.8], [34.0, 27.8], [33.2, 28.8], [32.62, 29.7], [32.57, 29.95], [32.58, 30.25], [32.33, 30.45], [32.31, 30.8], [32.32, 31.28], [32.4, 31.7], [31, 32.6]],
  };
  const CLOSE = {
    hormuz:{across:[[56.37, 26.82], [56.51, 26.50], "About 39 km across", "e"], lands:[["IRAN", 57.95, 26.55], ["OMAN", 56.22, 26.02], ["UAE", 55.75, 25.4], ["Qeshm", 55.85, 26.79]]},
    babelmandeb:{across:[[43.30, 12.47], [43.46, 12.69], "About 29 km across", "w"], lands:[["YEMEN", 44.4, 13.45], ["ERITREA", 42.3, 13.35], ["DJIBOUTI", 42.55, 11.9]]},
    suez:{lands:[["EGYPT", 31.4, 30.1], ["SINAI", 33.6, 30.2]]},
  };
  const NAMES = {IR:[55.6, 30.4], SA:[44.6, 23.4], IQ:[44.0, 30.65], YE:[47.9, 15.9], OM:[56.9, 20.9], AE:[54.2, 23.45], KW:[47.55, 29.25], QA:[51.2, 25.6], BH:[50.55, 26.05]};
  const SMALL = {IR:[52.6, 30.5], SA:[44.2, 22.6]};   // on a phone, clear of the strait and port labels
  const NUDGE = {KW:[-46, 4], QA:[-34, 26], BH:[-46, -16]};   // small states: their label stands beside them, in screen pixels
  const SEAS = [["The Gulf", 53.4, 25.05, 0], ["Gulf of Oman", 59.0, 25.05, 0], ["Arabian Sea", 62.0, 17.0, 0], ["Gulf of Aden", 48.2, 13.2, -14], ["Red Sea", 36.55, 23.1, 56]];

  const curve = pts => { const p = pts.map(P); let d = `M${p[0]}`; for (let i = 0; i < p.length - 1; i++) { const a = p[i - 1] || p[i], b = p[i], c = p[i + 1], e = p[i + 2] || c; d += `C${[b[0] + (c[0] - a[0]) / 6, b[1] + (c[1] - a[1]) / 6, c[0] - (e[0] - b[0]) / 6, c[1] - (e[1] - b[1]) / 6, c[0], c[1]].map(n => n.toFixed(1)).join(" ")}`; } return d; };
  const theme = () => { const s = getComputedStyle(document.documentElement).colorScheme, dark = matchMedia("(prefers-color-scheme: dark)").matches; return /dark/.test(s) && (!/light/.test(s) || dark) ? "dark" : "light"; };

  /** The part of the grid to show for a place, in the box's own proportions: {x, y, w, h}. */
  function view(id, shapes, cw, ch) {
    const ratio = ch / cw, f = FRAME[id] || (!shapes?.states?.[id] && (cw < 520 ? FRAME.small : FRAME.region));
    if (f) { const [x0, y] = P([f[0], f[2]]), w = (f[1] - f[0]) * 100; return {x:x0, y:y - w * ratio / 2, w, h:w * ratio}; }
    const [x0, y0, x1, y1] = shapes.states[id].box, w = Math.max(900, (x1 - x0) * 1.24, (y1 - y0) * 1.24 / ratio);
    const x = Math.max(0, Math.min(4400 - w, (x0 + x1) / 2 - w / 2)), h = w * ratio;
    return {x, y:Math.max(0, Math.min(3590 - h, (y0 + y1) / 2 - h / 2)), w, h};
  }

  /** s: {lens, shapes, picked, gates, states:[{id,name,chip,band}], ships:[{at,key,fresh,age}], strikes:[{at,name,key}],
      sites:[{key,kind,at,name,more,now,usual,first}], lines:[{d:[[lon,lat]],kind}], north:[{at,words,pick,hover}], cells:[{ring,level,key}], cw, ch}
      kind: port, oil, gas, base, baseus, nuclear, town. */
  function draw(s) {
    const v = view(s.picked, s.shapes, s.cw, s.ch), z = v.w / s.cw, small = s.cw < 520, px = n => +(n * z).toFixed(2), th = theme(), gate = CLOSE[s.picked] ? s.picked : "", far = v.w > 2400, war = s.lens === "conflict";
    const inside = ([lo, la], pad = 0) => { const [x, y] = P([lo, la]); return x > v.x + pad * z && x < v.x + v.w - pad * z && y > v.y + pad * z && y < v.y + v.h - pad * z; };
    const fits = b => { const [x0, y1] = P([b[0], b[1]]), [x1, y0] = P([b[2], b[3]]); return x0 <= v.x && x1 >= v.x + v.w && y0 <= v.y && y1 >= v.y + v.h; };
    const f1 = n => n.toFixed(1);
    const text = (x, y, words, cls, size = 12, anchor = "middle", more = "") => `<text x="${f1(x)}" y="${f1(y)}" class="${cls}" text-anchor="${anchor}" style="font-size:${px(size)}px;stroke-width:${px(3)}px"${more}>${esc(words)}</text>`;

    // Labels claim their room in order of importance; one that would cover another is left to the card on hover.
    const taken = [], room = (x, y, w, h, keep = true) => { const b = [x, y, x + w, y + h]; if (b[0] < v.x || b[2] > v.x + v.w || b[1] < v.y || b[3] > v.y + v.h || taken.some(t => b[0] < t[2] && b[2] > t[0] && b[1] < t[3] && b[3] > t[1])) return false; if (keep) taken.push(b); return true; };
    const claim = (x, y, w, h) => taken.push([x, y, x + w, y + h]);
    if (s.picked) claim(v.x, v.y, 150 * z, 52 * z); if (!small) claim(v.x + v.w - 130 * z, v.y + v.h - 44 * z, 130 * z, 44 * z);

    const shows = ["region", ...(gate ? [gate] : fits(PICTURES.gulf) ? ["gulf"] : [])];
    const ground = shows.map(n => { const b = PICTURES[n], [x0, y1] = P([b[0], b[1]]), [x1, y0] = P([b[2], b[3]]); return `<image href="map/${n}-${th}${n === "region" && small ? "-s" : ""}.webp" x="${x0}" y="${y0}" width="${f1(x1 - x0)}" height="${f1(y1 - y0)}" preserveAspectRatio="none"/>`; }).join("");

    // A quiet chart grid, with the figures at the edge.
    const step = far ? 10 : gate ? 1 : 5, grid = []; for (let lo = Math.ceil((v.x / 100 + 26) / step) * step; lo < (v.x + v.w) / 100 + 26; lo += step) { const [x] = P([lo, 0]); grid.push(`<path d="M${x} ${f1(v.y)}V${f1(v.y + v.h)}" class="grid"/>`, small || !far || x > v.x + v.w - 280 * z ? "" : text(x + 4 * z, v.y + v.h - 6 * z, `${lo}°E`, "gl", 11, "start")); }
    for (let la = Math.ceil(latAt(v.y + v.h) / step) * step; la < latAt(v.y); la += step) { const [, y] = P([0, la]); grid.push(`<path d="M${f1(v.x)} ${y}H${f1(v.x + v.w)}" class="grid"/>`, small || !far ? "" : text(v.x + 6 * z, y - 4 * z, `${la}°N`, "gl", 11, "start")); }

    // An atlas edge: the country's colour is strongest along its own border and leaves the land inside visible.
    const clip = [], land = s.states.map(c => { const g = s.shapes.states[c.id]; if (!g) return ""; const on = s.picked === c.id; if (war) clip.push(`<clipPath id="gc${c.id}"><path d="${g.d}"/></clipPath>`);
      return `<g class="state${on ? " is-on" : ""}" style="--risk:var(--lv${c.band || 1});--k:${[.2, .2, .25, .4, .7, 1][c.band || 0]}">${war ? `<g clip-path="url(#gc${c.id})" class="rim"><path d="${g.d}" style="stroke-width:${px(26)}px"/><path d="${g.d}" style="stroke-width:${px(12)}px"/><path d="${g.d}" style="stroke-width:${px(4)}px"/></g>` : ""}<path d="${g.d}" data-pick="${c.id}" data-hover="${c.id}" class="land"/></g>`; }).join("");

    const cells = arr(s.cells).map(c => { const [x0, y0] = P([c.ring[0][0], c.ring[2][1]]), [x1, y1] = P([c.ring[1][0], c.ring[0][1]]); return `<rect x="${x0}" y="${y0}" width="${f1(x1 - x0)}" height="${f1(y1 - y0)}" class="jam is-${esc(c.level)}" data-hover="${esc(c.key)}"/>`; }).join("");
    const lines = arr(s.lines).map(l => `<path d="${l.d.length > 6 ? "M" + l.d.map(P).join("L") : curve(l.d)}" class="ln-${l.kind}" style="stroke-width:${px(l.kind === "cable" ? 1 : 2)}px;${l.kind === "cable" ? "" : `stroke-dasharray:${px(6)} ${px(4)}`}"/>`).join("");

    // Shipping: every dot is ten ships a week, dim for the usual number and bright for this week's. Elsewhere: one thin line.
    const lanes = s.gates.map(g => {
      const d = curve(LANES[g.id]), usual = (g.row?.usual || 0) / 10, now = (g.row?.current || 0) / 10;
      if (s.lens === "shipping" && !gate && usual) return `<path d="${d}" class="dots" pathLength="${usual}" style="stroke-width:${px(4)}px"/>${now ? `<path d="${d}" class="dots is-now" pathLength="${now}" style="stroke-width:${px(6)}px;--n:${Math.max(1, Math.round(now / usual * 12))}"/>` : ""}`;
      return `<path d="${d}" class="lane" style="stroke-width:${px(s.lens === "shipping" || gate ? 10 : 6)}px"/>${g.row ? `<path d="${d}" class="flow" style="stroke-width:${px(Math.max(1.25, 10 * now / Math.max(usual, .1) * (s.lens === "shipping" || gate ? 1 : .6)))}px"/>` : ""}`;
    }).join("");

    const TAG = {hormuz:[14, -58], babelmandeb:[-14, -30, 1], suez:[14, -14]};   // offset from the strait; 1 = the label ends there
    const tags = s.gates.filter(g => inside(g.at) && !gate).map(g => {
      const [x, y] = P(g.at), name = small ? g.short : g.name, second = small ? g.word : g.line, w = (Math.max(name.length * 7.1, second.length * 6.1) + 20) * z, h = 40 * z;
      const flip = TAG[g.id][2] && x - w - 14 * z < v.x, tx = Math.max(v.x + 6 * z, Math.min(v.x + v.w - w - 6 * z, flip ? x + 14 * z : x + TAG[g.id][0] * z - (TAG[g.id][2] ? w : 0))), ty = flip ? y + 12 * z : y + TAG[g.id][1] * z; claim(tx, ty, w, h);
      return `<g role="button" tabindex="0" data-pick="${g.id}" data-hover="${g.id}" class="gt" aria-label="${esc(g.name.endsWith(name) ? g.name : name)} ${esc(second)}. Show it up close"><circle cx="${x}" cy="${y}" r="${px(7)}" class="gate t-${g.tone}" style="stroke-width:${px(3)}px"/><rect x="${f1(tx)}" y="${f1(ty)}" width="${f1(w)}" height="${f1(h)}" rx="${px(4)}" class="tag" style="stroke-width:${px(1)}px"/><text x="${f1(tx + 10 * z)}" y="${f1(ty + 17 * z)}" class="tn" style="font-size:${px(12)}px">${esc(name)}</text> <text x="${f1(tx + 10 * z)}" y="${f1(ty + 32 * z)}" class="ts t-${g.tone}" style="font-size:${px(12)}px">${esc(second)}</text></g>`;
    }).join("");

    let near = "";
    if (gate) {
      const c = CLOSE[gate]; near = c.lands.filter(l => inside([l[1], l[2]], 30)).map(l => { const [x, y] = P([l[1], l[2]]); claim(x - l[0].length * 4 * z, y - 12 * z, l[0].length * 8 * z, 16 * z); return text(x, y, l[0], /[a-z]/.test(l[0]) ? "pm" : "ln", 12); }).join("");
      if (c.across) { const [a, b, words, side] = c.across, [x0, y0] = P(a), [x1, y1] = P(b), tx = (x0 + x1) / 2 + (side === "e" ? 12 : -12) * z, ty = (y0 + y1) / 2 + (side === "e" ? -14 : 14) * z, w = words.length * 6.6 * z; claim(side === "e" ? tx : tx - w, ty - 12 * z, w, 16 * z); near += `<path d="M${x0} ${y0}L${x1} ${y1}" class="across" style="stroke-width:${px(1.5)}px"/>` + text(tx, ty, words, "pl", 12, side === "e" ? "start" : "end"); }
    }
    const areas = [];   // drawn under the marks, so a port or base beside a name keeps its own card
    const labels = gate ? "" : s.states.filter(c => NAMES[c.id] && (!small || !far || !NUDGE[c.id]) && inside(NAMES[c.id], 12)).map(c => {
      const [x0, y0] = P(small && far && SMALL[c.id] || NAMES[c.id]), n = far ? NUDGE[c.id] || [0, 0] : [0, 0], x = x0 + n[0] * z, y = y0 + n[1] * z, main = far || c.id === s.picked, w = (c.chip ? c.chip.length * 7.4 + 12 : 0) * z, wide = Math.max(w, c.name.length * 7.4 * z);
      claim(x - wide / 2, y - 13 * z, wide, (main && c.chip ? 38 : 17) * z);
      // A name or number belongs to its own country, though on a small state it lies over the neighbour's land.
      const own = inner => { areas.push(`<rect data-pick="${c.id}" data-hover="${c.id}" class="area" x="${f1(x - wide / 2 - 4 * z)}" y="${f1(y - 14 * z)}" width="${f1(wide + 8 * z)}" height="${f1((main && c.chip ? 40 : 20) * z)}"/>`); return `<g data-of="${c.id}" class="lab">${inner}</g>`; };
      if (!main) return own(text(x, y, c.name, "ln"));
      return own(`${text(x, y, c.name, "cn", 13)}${c.chip ? `<rect x="${f1(x - w / 2)}" y="${f1(y + 6 * z)}" width="${f1(w)}" height="${px(18)}" rx="${px(2)}" class="chip"${war ? ` style="fill:var(--lv${c.band})"` : ""}/><text x="${f1(x)}" y="${f1(y + 19.5 * z)}" text-anchor="middle" class="sc" style="font-size:${px(13)}px;${war ? `fill:var(--lv${c.band}-ink)` : ""}">${esc(c.chip)}</text>` : ""}`);
    }).join("");
    if (far || !gate) for (const [name, lo, la, turn] of SEAS) if (!small && far && inside([lo, la], 30)) { const [x, y] = P([lo, la]); near += text(x, y, name, "sea", 13, "middle", turn ? ` transform="rotate(${turn} ${x} ${y})"` : ""); if (!turn) claim(x - name.length * 4 * z, y - 13 * z, name.length * 8 * z, 17 * z); }

    const dot = (x, y, r) => claim(x - r, y - r, r * 2, r * 2), name = (x, y, r, words, more, cls = "pl") => {   // beside a mark: right, left, above, below
      const w = Math.max(words.length * 6.7, (more || "").length * 6.1) * z, h = (more ? 30 : 15) * z, g = r + 5 * z;
      for (const [bx, by, a, tx] of [[x + g, y - 9 * z, "start", x + g], [x - g - w, y - 9 * z, "end", x - g], [x - w / 2, y - g - h, "middle", x], [x - w / 2, y + g - 2 * z, "middle", x]]) if (room(bx, by, w, h)) return text(tx, by + 12 * z, words, cls, 12, a) + (more ? text(tx, by + 27 * z, more, "pm", 12, a) : "");
      return "";
    };
    const seen = (list, pad = 6) => list.filter(m => inside(m.at, pad)).map(m => ({...m, xy:P(m.at)}));
    const ships = seen(s.ships), strikes = seen(s.strikes); ships.forEach(m => dot(...m.xy, 5 * z)); strikes.forEach(m => dot(...m.xy, 7 * z));
    const strikeMarks = strikes.map(m => { const [x, y] = m.xy, r = (war ? 6.5 : 5) * z; return `<g class="strike" data-hover="${esc(m.key)}"><circle cx="${x}" cy="${y}" r="${px(12)}" class="hold"/><path d="M${x} ${f1(y - r)}L${f1(x + r)} ${y}L${x} ${f1(y + r)}L${f1(x - r)} ${y}Z" style="stroke-width:${px(1.5)}px"/></g>${small && far ? "" : name(x, y, 6 * z, m.name, "")}`; }).join("");
    const glow = war || gate ? ships.map(m => `<circle cx="${m.xy[0]}" cy="${m.xy[1]}" r="${px(gate ? 30 : 22)}" fill="url(#gHeat)"/>`).join("") + strikes.map(m => `<circle cx="${m.xy[0]}" cy="${m.xy[1]}" r="${px(24)}" fill="url(#gHeat)"/>`).join("") : "";
    const shipMarks = ships.map(m => `<g class="ship" data-hover="${esc(m.key)}" style="opacity:${m.fresh ? 1 : Math.max(.55, 1 - m.age * .08).toFixed(2)}">${m.fresh && war ? `<circle cx="${m.xy[0]}" cy="${m.xy[1]}" r="${px(5)}" class="ping" style="stroke-width:${px(2)}px"/>` : ""}<circle cx="${m.xy[0]}" cy="${m.xy[1]}" r="${px(10)}" class="hold"/><circle cx="${m.xy[0]}" cy="${m.xy[1]}" r="${px(gate ? 6 : war ? 4.5 : 3.5)}" class="hit" style="stroke-width:${px(1.5)}px"/></g>`).join("");

    const SHAPE = {
      port:(x, y, m) => { const k = gate || !far ? 1.35 : 1, u = Math.max(4, Math.sqrt(m.usual) * k) * z, n = Math.sqrt(m.now) * k * z; return `<circle cx="${x}" cy="${y}" r="${f1(u)}" class="was" style="stroke-width:${px(1.25)}px"/><circle cx="${x}" cy="${y}" r="${f1(n)}" class="now"/>`; },
      oil:(x, y) => `<rect x="${f1(x - 4.5 * z)}" y="${f1(y - 4.5 * z)}" width="${px(9)}" height="${px(9)}" rx="${px(1.5)}" class="oil" style="stroke-width:${px(1.25)}px"/>`,
      gas:(x, y) => `<circle cx="${x}" cy="${y}" r="${px(5)}" class="gas" style="stroke-width:${px(1.25)}px"/>`,
      town:(x, y) => `<circle cx="${x}" cy="${y}" r="${px(2.5)}" class="town"/>`,
      nuclear:(x, y) => `<circle cx="${x}" cy="${y}" r="${px(5.5)}" class="nuke" style="stroke-width:${px(1.5)}px"/><circle cx="${x}" cy="${y}" r="${px(1.75)}" class="nukec"/>`,
    };
    const tri = us => (x, y) => `<path d="M${x} ${f1(y - 6 * z)}L${f1(x + 6 * z)} ${f1(y + 4.5 * z)}L${f1(x - 6 * z)} ${f1(y + 4.5 * z)}Z" class="base${us ? " is-us" : ""}" style="stroke-width:${px(1.25)}px"/>`; SHAPE.base = tri(false); SHAPE.baseus = tri(true);
    const placed = seen(arr(s.sites), 8).filter((m, i, all) => m.kind !== "town" || !strikes.some(o => o.name === m.name) && !all.some((o, j) => j !== i && o.kind !== "town" && (o.name === m.name || Math.hypot(o.xy[0] - m.xy[0], o.xy[1] - m.xy[1]) < 14 * z))), size = m => (m.kind === "port" ? Math.max(5, Math.sqrt(m.usual) * (gate || !far ? 1.35 : 1)) : 6) * z;
    placed.forEach(m => dot(...m.xy, size(m)));
    const sites = placed.map(m => { const [x, y] = m.xy; return `<g class="site" ${m.key ? `data-hover="${esc(m.key)}"` : ""}><circle cx="${x}" cy="${y}" r="${f1(Math.max(11 * z, size(m)))}" class="hold"/>${SHAPE[m.kind](x, y, m)}</g>`; }).join("");
    const siteNames = placed.map(m => small && far ? "" : name(...m.xy, size(m), m.name, small ? "" : m.more, far ? "pm" : "pl")).join("");

    // How far is far: a bar of a round length at the middle latitude of the view.
    const km = v.w / 100 * 111.32 * Math.cos(latAt(v.y + v.h / 2) * Math.PI / 180) / s.cw, long = [10, 20, 50, 100, 200, 300, 500].filter(n => n / km < 130).at(-1) || 10, bx = v.x + v.w - (small ? 12 : 146) * z, by = v.y + v.h - 14 * z;
    const scale = small ? "" : `<path d="M${f1(bx - long / km * z)} ${f1(by - 4 * z)}v${px(4)}H${f1(bx)}v${px(-4)}" class="scale" style="stroke-width:${px(1.5)}px"/>${text(bx - long / km * z / 2, by - 6 * z, `${long} km`, "gl", 11)}`;
    // What lies beyond the top edge is named there, so a strike on Baghdad or Tehran is not simply missing.
    const north = far ? arr(s.north).map(m => { const [x0] = P(m.at), words = `↑ ${m.words}`, w = (words.length * 6.4 + 16) * z, y = v.y + 8 * z, at = [0, 1, -1, 2, -2, 3, -3, 4, -4, 5, -5, 6, -6].map(n => Math.max(v.x + 8 * z, Math.min(v.x + v.w - w - 8 * z, x0 - w / 2 + n * 32 * z))), x = at.find(x => room(x, y, w, 24 * z)); if (x === undefined) return "";
      return `<g role="button" tabindex="0" data-pick="${esc(m.pick)}" data-hover="${esc(m.hover)}" class="gt far" aria-label="${esc(m.words)}, north of this map. Open the country"><rect x="${f1(x)}" y="${f1(y)}" width="${f1(w)}" height="${px(24)}" rx="${px(4)}" class="tag" style="stroke-width:${px(1)}px"/><text x="${f1(x + 8 * z)}" y="${f1(y + 16 * z)}" class="tn" style="font-size:${px(12)}px">${esc(words)}</text></g>`; }).join("") : "";
    const box = [v.x, v.y, v.w, v.h].map(f1).join(" "), at = `viewBox="${box}" width="${s.cw}" height="${s.ch}"`;
    return `<svg ${at} class="ground" aria-hidden="true">${ground}</svg><svg ${at} class="marks is-${s.lens}${far ? "" : " is-near"}" role="group" aria-label="Map of the Gulf and its chokepoints"><defs><radialGradient id="gHeat"><stop offset="0" stop-color="#ff4a36" stop-opacity=".5"/><stop offset="1" stop-color="#ff4a36" stop-opacity="0"/></radialGradient>${clip.join("")}</defs><g class="under">${grid.join("")}</g><g class="lands">${land}<path d="${s.shapes.borders}" class="edge"/></g>${cells}${lines}${lanes}<g class="over">${glow}${near}${areas.join("")}${sites}${labels}${siteNames}${strikeMarks}${shipMarks}${scale}${tags}${north}</g></svg>`;
  }
  const arr = v => Array.isArray(v) ? v : [];

  /** Move the drawing on screen to another part of the grid, then call done. */
  function fly(box, to, done) {
    const both = [...box.querySelectorAll("svg")], from = both[0].viewBox.baseVal, a = [from.x, from.y, from.width, from.height], b = [to.x, to.y, to.w, to.h];
    if (matchMedia("(prefers-reduced-motion: reduce)").matches || document.hidden) return done();
    both[1].classList.add("is-moving"); const t0 = performance.now();
    const step = t => { const k = Math.min(1, Math.max(0, t - t0) / 420), e = 1 - (1 - k) ** 3, vb = a.map((n, i) => (n + (b[i] - n) * e).toFixed(1)).join(" "); if (!both[0].isConnected) return done(); both.forEach(x => x.setAttribute("viewBox", vb)); k < 1 ? requestAnimationFrame(step) : done(); };
    requestAnimationFrame(step);
  }
  /** Whether a place lies in a country, or within a few kilometres of its coast. */
  let pen; const within = (id, at, shapes) => { pen ||= document.createElement("canvas").getContext("2d"); const p = new Path2D(shapes.states[id].d), [x, y] = P(at); pen.lineWidth = 24; return pen.isPointInPath(p, x, y) || pen.isPointInStroke(p, x, y); };
  return {draw, view, fly, within, P};
})();
