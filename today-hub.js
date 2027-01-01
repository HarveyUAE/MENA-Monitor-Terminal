/* Today Hub: flagship executive landing page modules & interactive Deep Dives studio.
   Pure helpers are exposed on MenaTodayHub.pure for Node unit testing; DOM wiring runs only in browser. */
(function (root) {
  "use strict";

  const esc = s => String(s ?? "").replace(/[&<>"']/g, m => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[m]));
  const checkedUrls = new Map();   // the same few thousand story links are checked on every redraw
  const safeUrl = u => {
    if (typeof u !== "string" || /[\r\n]/.test(u)) return "";
    if (checkedUrls.has(u)) return checkedUrls.get(u);
    let safe = "";
    try { const p = new URL(u); if (p.protocol === "https:" && !p.username && !p.password) safe = p.href; } catch {}
    if (checkedUrls.size > 6000) checkedUrls.clear();
    checkedUrls.set(u, safe);
    return safe;
  };
  const arr = v => Array.isArray(v) ? v : [];
  function possessive(name) {
    const s = String(name || "").trim();
    if (!s) return "";
    if (/'s?$/i.test(s) || /’s?$/i.test(s)) return s;
    return /s$/i.test(s) ? s + "'" : s + "'s";
  }

  function curateUpcoming(items) {
    const list = arr(items).filter(e => e && typeof e.title === "string" && e.title.trim());
    const chrono = [...list].sort((a, b) => String(a.date || "").localeCompare(String(b.date || "")));
    const seen = new Set();
    const deduped = [];
    for (const item of chrono) {
      const key = item.title.toLowerCase().replace(/[^a-z0-9]+/g, " ").trim();
      if (seen.has(key)) continue;
      seen.add(key);
      deduped.push(item);
    }
    const rank = r => r === "high" ? 0 : r === "medium" ? 1 : 2;
    const near = e => /^(?:gulf|hormuz|iran|iraq|redsea)$/.test(e.theatre) ? 0 : 1;   // of two equal dates, the one on the Gulf
    return deduped.sort((a, b) => rank(a.relevance) - rank(b.relevance) || near(a) - near(b) || String(a.date || "").localeCompare(String(b.date || "")));
  }

  const shortDay = new Intl.DateTimeFormat("en-GB", {day:"numeric", month:"short", timeZone:"UTC"});
  /* The same tracker's other figures, each checked before it is shown and dropped when more than five days old. `theatres`
     picks the ones that bear on a page; the oil that leaves without crossing Hormuz belongs to the Gulf. */
  function trackerRows(data, theatres, nowMs = Date.now()) {
    const whole = n => Number.isSafeInteger(n) && n >= 0;
    const {crossings:all, oilOut:oil, gasOut:gas, dryCargo:cargo, fujairah:port, babCrossings:bab} = data || {}, rows = [];
    const add = (theatre, row, label, value, note, ...needed) => {
      const age = nowMs - Date.parse(row?.through || "");
      if ((!theatres || theatres.includes(theatre)) && age >= 0 && age < 5 * 864e5 && [row.current, ...needed].every(whole))
        rows.push({label, value:value(), note:note(), through:row.through, change:row === port && row.prior !== row.current ? `${row.current > row.prior ? "up" : "down"} from ${millions(row.prior)}` : ""});
    };
    const millions = n => (n / 1e6).toFixed(1) + "m", ships = (n, one, many) => `${n} ${n === 1 ? one : many}`;
    add("hormuz", all, "Hormuz crossings, small vessels included", () => `${all.current} a week`, () =>
      "Also counts ships whose signal disappeared on the way" + (whole(all.day?.total) && whole(all.day.inbound) && whole(all.day.outbound) && nowMs - Date.parse(all.day.to) < 8 * 36e5 ?
        `. Last 24 hours: ${all.day.total} (${all.day.inbound} in, ${all.day.outbound} out)` : ""));
    add("hormuz", oil, "Oil out through Hormuz, a low estimate", () => `${millions(oil.current)} barrels a day`, () =>
      `${ships(oil.tankers, "tanker", "tankers")} found to have left. Most large tankers hide their signal, so this is a small part of the oil that moves`, oil?.tankers);
    add("hormuz", gas, "Gas out through Hormuz, a low estimate", () => `${(Math.round(gas.current/1000)*1000).toLocaleString("en-GB")} tonnes a week`, () =>
      `LNG and LPG, ${ships(gas.ships, "carrier", "carriers")} found to have left`, gas?.ships);
    add("hormuz", cargo, "Dry cargo through Hormuz", () => `${ships(cargo.current, "ship", "ships")} a week`, () =>
      `Bulk, container and general cargo: at least ${millions(cargo.tonsIn)} tonnes in, ${millions(cargo.tonsOut)} out, as some ships give no size`, cargo?.tonsIn, cargo?.tonsOut);
    add("gulf", port, "Crude loaded at Fujairah, outside Hormuz", () => `${millions(port.current)} barrels a day`, () =>
      `${ships(port.loadings, "tanker", "tankers")}, against ${port.priorLoadings} the week before${whole(port.usual) ? `; the source gives ${millions(port.usual)} as the 2025 average` : ""}. Leaves out mid-size tankers at the port, which may carry fuel oil`, port?.loadings, port?.prior, port?.priorLoadings);
    add("gulf", port?.atSea && {...port.atSea, through:port.through}, "Oil moved between ships in the Gulf of Oman, then exported", () => `${millions(port.atSea.current)} barrels a day`, () =>
      `${ships(port.atSea.transfers, "transfer", "transfers")}, less barrels already counted at Hormuz or Fujairah`, port?.atSea?.transfers);
    add("redsea", bab, "Bab el-Mandeb crossings", () => `${bab.current} a week`, () => "Also counts ships whose signal disappeared on the way");
    return rows;
  }

  const country = new Intl.DisplayNames(["en"], {type:"region", fallback:"none"});
  const countryOf = code => { try { return country.of(code) || ""; } catch { return ""; } };
  // Where a tanker says it is going. A port code (KRUSN, MY PGG) gets its country, for the countries this oil goes to: any
  // five letters look like a code. A country in plain words is named; other text, often a message to attackers, is not a port.
  const PORTS = new Set("SG MY ID KR CN JP IN TH TW VN PH PK LK BD EG ZA KE NL IT ES FR GB US AE OM SA".split(" "));
  function boundFor(text) {
    if (!text) return "no destination given";
    if (/^AE ?FJR$|FUJ/.test(text)) return "destination not updated";   // still names the port it has left
    const code = /^([A-Z]{2}) ?[A-Z]{3}$/.exec(text)?.[1];
    if (PORTS.has(code)) return `bound for ${countryOf(code)}`;
    const named = !/\b(NO|NOT|ALL)\b/i.test(text) && [...PORTS].map(countryOf).find(name => name && text.toUpperCase().includes(name.toUpperCase()));
    return named ? `bound for ${named}` : "destination unclear";
  }

  function trackerTable(data, {theatres = null, ships = true, crossings = true, title = "Oil and ships, 7 days to"} = {}, nowMs = Date.now()) {
    const rows = trackerRows(data, theatres, nowMs).filter(r => crossings || !/crossings/i.test(r.label));
    if (!rows.length) return "";
    const day = value => shortDay.format(Date.parse(value)), through = rows.map(r => r.through).sort().at(-1);
    const left = ships && (!theatres || theatres.includes("gulf")) && nowMs - Date.parse(data.fujairah?.through || "") < 5 * 864e5 ? arr(data.fujairah.ships)
      .filter(s => s && typeof s.name === "string" && Number.isSafeInteger(s.barrels) && Number.isFinite(Date.parse(s.left))) : [];
    return `<div class="ship-est"><p class="ship-est-head">${title} ${day(through)}</p><ul>${rows.map(r =>
        `<li><span>${esc(r.label)}<small>${esc(r.note)}${r.through === through ? "" : `. To ${day(r.through)}`}.</small></span><b>${esc(r.value)}${r.change ? `<small>${esc(r.change)}</small>` : ""}</b></li>`).join("")}</ul>
      ${left.length ? `<details><summary>Latest tankers loaded at Fujairah</summary><ul>${left.map(s =>
        `<li><span>${esc(s.name)}<small>${countryOf(s.flag) ? `${esc(countryOf(s.flag))} flag, ` : ""}${esc(boundFor(s.to))}. Left ${day(s.left)}.</small></span><b>${(s.barrels / 1e6).toFixed(1)}m barrels</b></li>`).join("")}</ul></details>` : ""}
      <p class="ship-est-note">Estimates from ship signals. Tankers are taken as 95% full, and recent days can still change. Not comparable with PortWatch or with total exports from other sources. Source: <a href="https://hormuz.data-tracking.net/" target="_blank" rel="noopener">hormuz.data-tracking.net</a> (CC BY 4.0), added up here.</p></div>`;
  }

  /** The engine's notes on a level, in plain words. Anything it does not know is shown as it came. */
  function reasonText(reasons) {
    const day = d => new Date(d + "T12:00:00Z").toLocaleDateString("en-GB", { day: "numeric", month: "short", timeZone: "UTC" });
    const names = { SA: "Saudi Arabia", AE: "UAE", QA: "Qatar", KW: "Kuwait", BH: "Bahrain", OM: "Oman", YE: "Yemen" };
    return arr(reasons).map(String).map(r => {
      let m;
      if ((m = /^held at (\d): criterion last met (\d{4}-\d\d-\d\d), hold until (\d{4}-\d\d-\d\d)$/.exec(r))) return `Stays at ${m[1]} until at least ${day(m[3])}. The last event this serious was on ${day(m[2])}.`;
      if ((m = /^criterion (\d) met$/.exec(r))) return `This week's reports meet level ${m[1]}.`;
      if ((m = /^chokepoint floor (\d)$/.exec(r))) return `The strait's status sets a minimum of ${m[1]}.`;
      if ((m = /^highest of its countries: (.+)$/.exec(r))) { const top = m[1].split(", ").map(c => names[c] || c); return top.length > 1 ? `Set by its highest countries: ${top.slice(0, -1).join(", ")} and ${top.at(-1)}.` : `Set by its highest country: ${top[0]}.`; }
      if ((m = /^evidence rule failed for proposed level (\d)$/.exec(r))) return `Reports pointing to ${m[1]} came from too few reliable sources to count.`;
      if ((m = /^lowered from (\d):/.exec(r))) return `Reports pointing to ${m[1]} covered too few days or sources.`;
      if ((m = /^second reading: (\d) not confirmed$/.exec(r))) return `A second reading of the reports did not support level ${m[1]}.`;
      if (r === "no assessment this run") return "Not rated again in the latest review.";
      return r;
    }).join(" ");
  }

  // Coverage groups combine reporting only. Published ratings stay attached to their theatre.
  function theatreStories(items,group) {
    const stories=new Map();
    for(const row of arr(items)){
      // Set by scripts/fetch_feeds.py: an accident, a culture piece or a story no theatre rule matched.
      if(!row?.title || !safeUrl(row.url) || row.offTheatre)continue;
      if(!group.theatres.includes(row.theatre) &&
          !arr(row.countries).some(code=>arr(group.countries).includes(code)))continue;
      const stamp=Date.parse(row.publishedAt||row.t);
      if(!Number.isFinite(stamp))continue;
      const key=row.eventKey||row.story||row.url;
      if(!stories.has(key)||stamp>stories.get(key).stamp)stories.set(key,{row,stamp});
    }
    return [...stories.values()].sort((a,b)=>b.stamp-a.stamp);
  }
  const pure = {
    trackerTable,
    theatreStories,
    reasonText,
    possessive,
    curateUpcoming,
  };

  /* ---------- Browser runtime ---------- */
  if (typeof document === "undefined") {
    if (typeof module !== "undefined" && module.exports) module.exports = { pure };
    root.MenaTodayHub = { pure };
    return;
  }

  let cfg = null;
  function bindEvents() {
    document.addEventListener("click", e => {
      const report = e.target.closest("[data-open-report]");
      if (report) cfg?.openReportDrawer?.(report.dataset.openReport);
    });

    // In-place Story Reader intercept on Today links (preserving href for middle-click/new tab/SEO).
    document.addEventListener("click", e => {
      if (e.defaultPrevented || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || e.button !== 0) return;
      const a = e.target.closest(':is(.view[data-view="overview"], html.theatre-open .theatre-panel) a:is([href^="#event/"],[href^="#wires/story/"])');
      if (!a) return;
      const href = a.getAttribute("href") || "";
      if (!/^#(?:event\/|wires\/story\/)/.test(href)) return;
      if (cfg?.openStoryInDrawer?.(href, a)) e.preventDefault();
    });
  }

  function start(options) {
    cfg = options;
    bindEvents();
  }

  root.MenaTodayHub = { pure, start };
})(typeof window !== "undefined" ? window : globalThis);
