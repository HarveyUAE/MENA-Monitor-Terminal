/* The map on Today: real terrain and sea depth (map/*.webp), country shapes (map/shapes.json), the lanes ships use, and what
   has been hit. It draws what situation-now.js hands it and keeps no figures of its own.
   Grid: x = (longitude - 26) * 100, y = Mercator degrees below 41N * 100. The pictures and shapes use the same grid. */
window.MenaGulfMap = (() => {
  "use strict";
  const esc = v => String(v ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;"}[c]));
  const merc = la => Math.asinh(Math.tan(la * Math.PI / 180)) * 180 / Math.PI, TOP = merc(41);
  const P = ([lo, la]) => [Math.round((lo - 26) * 1000) / 10, Math.round((TOP - merc(la)) * 1000) / 10];
  const PICTURES = {region:[26, 9, 70, 41], gulf:[46.5, 21.5, 61, 31.5], hormuz:[53.9, 24.2, 59.1, 27.9], babelmandeb:[41.2, 11, 45.7, 14.5], suez:[30.2, 28.9, 35, 31.9]};
  const FRAME = {region:[30.6, 64.4, 21.9], small:[31.4, 60.9, 21.6], hormuz:[54.3, 58.75, 26.12], babelmandeb:[41.7, 45.5, 12.75], suez:[30.5, 34.7, 30.4]};   // west, east, middle latitude
  // The usual lanes, by the strait that decides whether a ship can use them.
  const LANES = {
    hormuz:[[48.85, 29.5], [49.6, 28.7], [50.9, 27.5], [52.3, 26.6], [53.6, 26.0], [54.7, 26.12], [55.5, 26.32], [56.15, 26.52], [56.5, 26.62], [56.72, 26.42], [56.82, 25.8], [57.2, 25.2], [58.4, 24.7], [60.0, 23.6], [61.4, 21.6], [64.0, 19.6], [68, 17.6]],
    babelmandeb:[[61.4, 21.6], [59.3, 18.3], [56, 15.9], [52, 13.8], [48.5, 12.6], [45.2, 12.1], [43.9, 12.2], [43.35, 12.52], [43.12, 13.0], [42.75, 13.9], [41.9, 15.2], [40.6, 17.3], [39.1, 19.6], [37.9, 21.8]],
    suez:[[37.9, 21.8], [36.4, 24.6], [35.0, 26.8], [34.0, 27.8], [33.2, 28.8], [32.62, 29.7], [32.57, 29.95], [32.58, 30.25], [32.33, 30.45], [32.31, 30.8], [32.32, 31.28], [32.4, 31.7], [31, 32.6]],
  };
  const OUTLETS = [{name:"Yanbu", at:[38.05, 24.08], line:[[49.68, 25.94], [46.7, 24.7], [42, 24.3], [38.05, 24.08]]}, {name:"Fujairah", at:[56.36, 25.17], line:[[53.6, 23.8], [55, 24.4], [56.36, 25.17]]}];
  // What a strait looks like up close. A port with a name in portwatch.json shows its traffic against its usual.
  const CLOSE = {
    hormuz:{across:[[56.37, 26.82], [56.51, 26.50], "About 39 km across", "e"], places:[["Bandar Abbas", 56.21, 27.15, "e", "Bandar Abbas (Shahid Rajaee)"], ["Fujairah", 56.36, 25.17, "w", "Fujairah"], ["Khor Fakkan", 56.36, 25.35, "w", "Khor Fakkan"], ["Jebel Ali", 55.03, 25.01, "e", "Jebel Ali"], ["Jask oil terminal", 57.77, 25.68, "n"]],
      lands:[["IRAN", 57.95, 26.55], ["OMAN", 56.22, 26.1], ["UAE", 55.8, 25.62], ["Qeshm", 55.85, 26.79], ["Musandam", 56.22, 25.98]]},
    babelmandeb:{across:[[43.30, 12.47], [43.46, 12.69], "About 29 km across", "w"], places:[["Mokha", 43.25, 13.32, "e"], ["Aden", 45.03, 12.79, "n"], ["Assab", 42.74, 13.01, "w"], ["Djibouti: US and Chinese bases", 43.12, 11.57, "e"]], lands:[["YEMEN", 44.4, 13.35], ["ERITREA", 42.35, 13.0], ["DJIBOUTI", 42.6, 11.95], ["Perim", 43.68, 12.6]]},
    suez:{places:[["Port Said", 32.3, 31.26, "e"], ["Suez", 32.55, 29.97, "e"], ["Ain Sukhna: pipeline to the Mediterranean", 32.35, 29.6, "w"], ["Ismailia", 32.27, 30.6, "w"]], lands:[["EGYPT", 31.6, 30.1], ["SINAI", 33.5, 30.2]]},
  };
  const NAMES = {IR:[55.6, 30.4], SA:[44.6, 23.4], IQ:[44.3, 30.75], YE:[47.6, 15.7], OM:[56.9, 20.9], AE:[54.2, 23.45], KW:[47.55, 29.25], QA:[51.2, 25.6], BH:[50.55, 26.05]};
  const SMALL = {IR:[52.6, 30.5], SA:[44.2, 22.6]};   // on a phone, clear of the strait and port labels
  const NUDGE = {KW:[-46, 4], QA:[-10, 30], BH:[-34, -14]};   // small states: their label stands beside them, in screen pixels

  const curve = pts => { const p = pts.map(P); let d = `M${p[0]}`; for (let i = 0; i < p.length - 1; i++) { const a = p[i - 1] || p[i], b = p[i], c = p[i + 1], e = p[i + 2] || c; d += `C${[b[0] + (c[0] - a[0]) / 6, b[1] + (c[1] - a[1]) / 6, c[0] - (e[0] - b[0]) / 6, c[1] - (e[1] - b[1]) / 6, c[0], c[1]].map(n => n.toFixed(1)).join(" ")}`; } return d; };
  const theme = () => { const s = getComputedStyle(document.documentElement).colorScheme, dark = matchMedia("(prefers-color-scheme: dark)").matches; return /dark/.test(s) && (!/light/.test(s) || dark) ? "dark" : "light"; };

  /** The part of the grid to show for a place, in the box's own proportions: {x, y, w, h}. */
  function view(id, shapes, cw, ch) {
    const ratio = ch / cw, f = FRAME[id] || (!shapes?.states?.[id] && (cw < 520 ? FRAME.small : FRAME.region));
    if (f) { const [x0, y] = P([f[0], f[2]]), w = (f[1] - f[0]) * 100; return {x:x0, y:y - w * ratio / 2, w, h:w * ratio}; }
    const [x0, y0, x1, y1] = shapes.states[id].box, w = Math.max(1050, (x1 - x0) * 1.24, (y1 - y0) * 1.24 / ratio);
    const x = Math.max(0, Math.min(4400 - w, (x0 + x1) / 2 - w / 2)), h = w * ratio;
    return {x, y:Math.max(0, Math.min(3590 - h, (y0 + y1) / 2 - h / 2)), w, h};
  }

  /** s: {shapes, picked, gates, states:[{id,name,score,band}], ships:[{at,title,key}], strikes:[{at,name,n,key}], ports:[], sites:[], cw, ch} */
  function draw(s) {
    const v = view(s.picked, s.shapes, s.cw, s.ch), z = v.w / s.cw, small = s.cw < 520, px = n => (n * z).toFixed(1), th = theme(), gate = CLOSE[s.picked] ? s.picked : "", far = v.w > 2400;
    const inside = ([lo, la], pad = 0) => { const [x, y] = P([lo, la]); return x > v.x + pad && x < v.x + v.w - pad && y > v.y + pad && y < v.y + v.h - pad; };
    const fits = b => { const [x0, y1] = P([b[0], b[1]]), [x1, y0] = P([b[2], b[3]]); return x0 <= v.x && x1 >= v.x + v.w && y0 <= v.y && y1 >= v.y + v.h; };
    const shows = ["region", ...(gate ? [gate] : fits(PICTURES.gulf) ? ["gulf"] : [])];
    const pictures = shows.map(n => { const b = PICTURES[n], [x0, y1] = P([b[0], b[1]]), [x1, y0] = P([b[2], b[3]]); return `<image href="map/${n}-${th}.webp" x="${x0}" y="${y0}" width="${(x1 - x0).toFixed(1)}" height="${(y1 - y0).toFixed(1)}" preserveAspectRatio="none"/>`; }).join("");
    const text = (x, y, words, cls, size = 12, anchor = "middle") => `<text x="${x.toFixed(1)}" y="${y.toFixed(1)}" class="${cls}" text-anchor="${anchor}" style="font-size:${px(size)}px;stroke-width:${px(3)}px">${esc(words)}</text>`;
    const land = s.states.map(c => { const g = s.shapes.states[c.id]; return g ? `<path d="${g.d}" data-pick="${c.id}" data-hover="${c.id}" class="land${s.picked === c.id ? " is-on" : ""}" style="--risk:var(--lv${c.band || 1})"/>` : ""; }).join("");

    // Two strokes a lane: how much usually passes the strait, and how much passes now.
    const wide = 10 / 600, lanes = s.gates.map(g => { const d = curve(LANES[g.id]), usual = Math.max(4, (g.row?.usual || 0) * wide), now = Math.max(1.5, (g.row?.current || 0) * wide); return `<path d="${d}" class="lane" style="stroke-width:${px(usual)}px"/>${g.row ? `<path d="${d}" class="flow" style="stroke-width:${px(now)}px"/>` : ""}`; }).join("");
    const spot = (at, name, side, cls = "port", more = "") => { const [x, y] = P(at), dx = side === "e" ? 9 : side === "w" ? -9 : 0, dy = side === "n" ? -10 : side === "s" ? 18 : 4; return `<rect x="${(x - 3 * z).toFixed(1)}" y="${(y - 3 * z).toFixed(1)}" width="${px(6)}" height="${px(6)}" class="${cls}"/>${text(x + dx * z, y + (more && side === "n" ? dy - 14 : dy) * z, name, "pl", 12, side === "e" ? "start" : side === "w" ? "end" : "middle")}${more ? text(x + dx * z, y + (side === "n" ? dy : dy + 15) * z, more, "pm", 12, side === "e" ? "start" : side === "w" ? "end" : "middle") : ""}`; };
    const pipes = gate === "babelmandeb" || gate === "suez" ? "" : OUTLETS.filter(o => !small || o.name === "Yanbu" || gate).map(o => `<path d="${curve(o.line)}" class="pipe" style="stroke-width:${px(1.5)}px;stroke-dasharray:${px(5)} ${px(4)}"/>${!gate && far && !small && o.name === "Yanbu" ? spot(o.at, o.name, "e") : ""}`).join("");

    let near = "";
    if (gate) {
      const c = CLOSE[gate], port = n => { const r = s.ports.find(p => p.name === n); return r?.usual ? `${r.current} ships a week, usually ${r.usual}` : ""; };
      near = c.lands.filter(l => l[0] !== "Musandam" && inside([l[1], l[2]], 30 * z)).map(l => { const [x, y] = P([l[1], l[2]]); return text(x, y, l[0], /[a-z]/.test(l[0]) ? "pm" : "ln", 12); }).join("") + c.places.filter(p => inside([p[1], p[2]], 6 * z)).map(p => spot([p[1], p[2]], p[0], p[3], "port", small ? "" : port(p[4]))).join("");
      if (c.across) { const [a, b, words, side] = c.across, [x0, y0] = P(a), [x1, y1] = P(b); near += `<path d="M${x0} ${y0}L${x1} ${y1}" class="across" style="stroke-width:${px(1.5)}px"/>` + text((x0 + x1) / 2 + (side === "e" ? 12 : -12) * z, (y0 + y1) / 2 + (side === "e" ? -14 : 14) * z, words, "pl", 12, side === "e" ? "start" : "end"); }
    } else if (!far) near = s.sites.filter(p => inside(p.at, 10 * z) && !s.strikes.some(m => { const a = P(m.at), b = P(p.at); return Math.hypot(a[0] - b[0], a[1] - b[1]) < 16 * z; })).map(p => spot(p.at, p.name, p.side || "e", p.base ? "base" : "port")).join("");

    const labels = gate ? "" : s.states.filter(c => NAMES[c.id] && (!small || !far || !NUDGE[c.id]) && inside(NAMES[c.id], 12 * z)).map(c => {
      const [x0, y0] = P(small && far && SMALL[c.id] || NAMES[c.id]), n = far ? NUDGE[c.id] || [0, 0] : [0, 0], x = x0 + n[0] * z, y = y0 + n[1] * z, w = 34 * z, h = 18 * z;
      if (!far && c.id !== s.picked) return text(x, y, c.name, "ln");
      return `${text(x, y, c.name, "cn", 13)}${c.score ? `<rect x="${(x - w / 2).toFixed(1)}" y="${(y + 6 * z).toFixed(1)}" width="${w.toFixed(1)}" height="${h.toFixed(1)}" rx="${px(2)}" style="fill:var(--lv${c.band})"/><text x="${x.toFixed(1)}" y="${(y + 19.5 * z).toFixed(1)}" text-anchor="middle" class="sc" style="font-size:${px(13)}px;fill:var(--lv${c.band}-ink)">${c.score}</text>` : ""}`;
    }).join("");

    const strikes = s.strikes.filter(m => inside(m.at, 4 * z)).map(m => { const [x, y] = P(m.at), r = 6 * z; return `<g class="strike" data-hover="${esc(m.key)}"><path d="M${x} ${(y - r).toFixed(1)}L${(x + r).toFixed(1)} ${y}L${x} ${(y + r).toFixed(1)}L${(x - r).toFixed(1)} ${y}Z" style="stroke-width:${px(1.5)}px"/>${far && small ? "" : text(x + (m.name === "Sanaa" ? -10 : 10) * z, y + 4 * z, m.name, "pl", 12, m.name === "Sanaa" ? "end" : "start")}</g>`; }).join("");
    const ships = s.ships.filter(m => inside(m.at, 4 * z)).map(m => { const [x, y] = P(m.at); return `<circle cx="${x}" cy="${y}" r="${px(gate ? 6 : 4)}" class="ship" style="stroke-width:${px(1.5)}px" data-hover="${esc(m.key)}"/>`; }).join("");

    const TAG = {hormuz:[14, -58], babelmandeb:[-14, -30, 1], suez:[14, -14]};   // offset from the strait; 1 = the label ends there
    const tags = s.gates.filter(g => inside(g.at, 0) && !gate).map(g => {
      const [x, y] = P(g.at), name = small ? g.short : g.name, second = `${g.known ? g.word : "Not assessed"}${g.share != null && !small ? ` · ${g.share}% of usual tracked ships` : ""}`, w = (Math.max(name.length * 7.1, second.length * 6) + 20) * z, h = 40 * z;
const flip = TAG[g.id][2] && x - w - 14 * z < v.x, tx = Math.max(v.x + 6 * z, Math.min(v.x + v.w - w - 6 * z, flip ? x + 14 * z : x + TAG[g.id][0] * z - (TAG[g.id][2] ? w : 0))), ty = flip ? y + 12 * z : y + TAG[g.id][1] * z;
      return `<g role="button" tabindex="0" data-pick="${g.id}" data-hover="${g.id}" class="gt" aria-label="${esc(g.name)}: ${esc(second)}. Show it up close"><circle cx="${x}" cy="${y}" r="${px(7)}" class="gate t-${g.tone}" style="stroke-width:${px(3)}px"/><rect x="${tx.toFixed(1)}" y="${ty.toFixed(1)}" width="${w.toFixed(1)}" height="${h.toFixed(1)}" rx="${px(4)}" class="tag" style="stroke-width:${px(1)}px"/><text x="${(tx + 10 * z).toFixed(1)}" y="${(ty + 17 * z).toFixed(1)}" class="tn" style="font-size:${px(12)}px">${esc(name)}</text><text x="${(tx + 10 * z).toFixed(1)}" y="${(ty + 32 * z).toFixed(1)}" class="ts t-${g.tone}" style="font-size:${px(12)}px">${esc(second)}</text></g>`;
    }).join("");
    return `<svg class="${far ? "" : "is-near"}" viewBox="${[v.x, v.y, v.w, v.h].map(n => n.toFixed(1)).join(" ")}" width="${s.cw}" height="${s.ch}" role="group" aria-label="Map of the Gulf and its chokepoints">${pictures}<g class="lands">${land}<path d="${s.shapes.borders}" class="edge"/></g>${lanes}${pipes}<g class="over">${near}${labels}${strikes}${ships}${tags}</g></svg>`;
  }

  /** Move the drawing on screen to another part of the grid, then call done. */
  function fly(svg, to, done) {
    const from = svg.viewBox.baseVal, a = [from.x, from.y, from.width, from.height], b = [to.x, to.y, to.w, to.h];
    if (matchMedia("(prefers-reduced-motion: reduce)").matches || document.hidden) return done();
    svg.classList.add("is-moving"); const t0 = performance.now();
    const step = t => { const k = Math.min(1, (t - t0) / 420), e = 1 - (1 - k) ** 3; if (!svg.isConnected) return done(); svg.setAttribute("viewBox", a.map((n, i) => (n + (b[i] - n) * e).toFixed(1)).join(" ")); k < 1 ? requestAnimationFrame(step) : done(); };
    requestAnimationFrame(step);
  }
  return {draw, view, fly, P};
})();
