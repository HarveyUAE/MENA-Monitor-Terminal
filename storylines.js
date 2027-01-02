/* Storylines: the config that groups News into the running stories a Gulf reader follows.
 *
 * Edit STORYLINES to add, rename or retire a storyline. Order matters. A storyline marked first claims any headline
 * that matches its subject and names one of its keywords (so a Houthi strike on Riyadh reads as a Gulf story). Otherwise an event goes to the
 * first storyline whose theatres include the event's theatre, then to the first whose keywords appear in its headline. Anything else lands in Unassigned,
 * which is shown last so nothing is hidden.
 * Inputs: events shaped like the News clusters in index.html ({items, lead, ranked}).
 * Outputs: window.MenaStorylines = {STORYLINES, UNASSIGNED, assign, severity, signal, group}. Also exported for Node tests. */
(function (root) {
  "use strict";
  /* Storyline names come from taxonomy.js so a header reads the same as the theatre name on the card, rail and map. */
  const TAX = (root && root.MenaTaxonomy) || (typeof require === "function" ? require("./taxonomy.js") : null);
  const nm = (id, fallback) => (TAX ? TAX.storylineName(id, fallback) : fallback);
  const STORYLINES = [
    { id: "gulf-security", name: nm("gulf-security", "Attacks on Gulf states"), theatres: ["gulf"], first: true,
      about: /\b(?:struck|airstrikes?|air defen[cs]e\w*|missile\w*|drones?|bomb(?:ing|ed|s)|shell(?:ing|ed)|intercept\w*|(?:houthi|iranian|military) attacks?|strikes? (?:on|against|hit)|security threat\w*)\b/i,
      keywords: ["riyadh", "jeddah", "abu dhabi", "dubai", "doha", "kuwait", "manama", "muscat", "fujairah", "ras tanura", "aramco", "khor fakkan"] },
    { id: "hormuz", name: nm("hormuz", "Strait of Hormuz"), theatres: ["hormuz"],
      keywords: ["hormuz", "tanker", "ukmto", "strait", "lng carrier"] },
    { id: "iran-war", name: nm("iran-war", "Iran war and nuclear file"), theatres: ["iran"],
      keywords: ["irgc", "blockade", "centcom"],
      about: /\b(?:war|strikes?|attacks?|missiles?|drones?|blockade|irgc|revolutionary guard|nuclear|enrichment|iaea|sanctions?|ceasefire|military|navy|naval|hormuz|tankers?|oil exports?|talks|negotiat\w*|retaliat\w*|troops|centcom|pentagon|israel\w*|united states|u\.s\.|us|trump|washington)\b/i },
    { id: "red-sea", name: nm("red-sea", "Red Sea and the Houthis"), theatres: ["redsea"],
      keywords: ["houthi", "red sea", "bab el-mandeb", "sanaa", "yemen", "suez"] },
    { id: "israel-gaza", name: nm("israel-gaza", "Israel, Gaza and the West Bank"), theatres: ["levant"],
      keywords: ["gaza", "west bank", "netanyahu", "eisenkot", "idf", "hamas"] },
    { id: "lebanon-syria", name: nm("lebanon-syria", "Lebanon and Syria"), theatres: ["lebanon"],
      keywords: ["lebanon", "hezbollah", "beirut", "syria", "damascus"] },
    { id: "oil-policy", name: nm("oil-policy", "Oil, OPEC+ and markets"), theatres: [],
      keywords: ["opec", "brent", "crude", "oil price", "oil output", "oil export", "oil market", "barrels", "natural gas", "central bank", "interest rate"] },
    { id: "iraq", name: nm("iraq", "Iraq"), theatres: ["iraq"], keywords: ["iraq", "baghdad", "erbil"] },
    { id: "north-africa", name: nm("north-africa", "Sudan, Egypt and North Africa"), theatres: ["sudan", "nile", "libya"],
      keywords: ["sudan", "rsf", "egypt", "libya", "gerd", "algeria", "morocco", "tunisia"] },
    { id: "turkey", name: nm("turkey", "Turkey"), theatres: ["turkey"], keywords: ["turkey", "türkiye", "ankara", "erdogan"] }
  ];
  const UNASSIGNED = { id: "unassigned", name: "Unassigned" };
  /* A story from a storyline's theatre that is not about the storyline's subject (carbon monoxide deaths in Iran are
     not part of "Iran war and the blockade") goes here, under its own country, instead of being forced in. */
  const ELSEWHERE = { id: "other-news", name: "Other regional news" };

  const lower = (s) => String(s || "").toLowerCase();
  const leadOf = (event) => event.lead || (event.items && event.items[0]) || {};

  /* Every assignment says why the event belongs: the keyword its headline names, or its theatre plus the subject
     words that tie it to the storyline. "reason" is shown to readers next to the event. */
  function explain(event, storylines = STORYLINES) {
    const lead = leadOf(event);
    const theatre = (event.ranked && event.ranked.theatre) || lead.theatre;
    const title = (event.ranked && event.ranked.title) || lead.title;
    const text = lower(title);
    const keyword = (s) => s.keywords.find((k) => text.includes(k));
    for (const s of storylines) if (s.first && keyword(s) && (!s.about || s.about.test(title))) return { storyline: s, reason: `Names ${titleCase(keyword(s))} and a security development` };
    let offTopic = null;
    for (const s of storylines) {
      if (!theatre || !s.theatres.includes(theatre)) continue;
      if (!s.about) return { storyline: s, reason: "Reported from this storyline's area" };
      const m = String(title || "").match(s.about);
      if (m) return { storyline: s, reason: `Reported from this area and mentions ${m[0]}` };
      offTopic = s;
      break;
    }
    for (const s of storylines) if (s !== offTopic && keyword(s) && (!s.about || s.about.test(title))) return { storyline: s, reason: `Names ${titleCase(keyword(s))}` };
    if (offTopic) return { storyline: ELSEWHERE, reason: `From the ${offTopic.name} area, but not about it` };
    return { storyline: UNASSIGNED, reason: "No storyline matched" };
  }
  const titleCase = (k) => k.replace(/\b\p{L}/gu, (c) => c.toUpperCase()).replace(/^(Irgc|Ukmto|Lng|Rsf|Idf|Gerd|Opec)\b/, (w) => w.toUpperCase());
  const assign = (event, storylines = STORYLINES) => explain(event, storylines).storyline;

  /* The event's severity: the ranked event's when the collector scored it, else the highest item score. An item has a storySeverity
     when two AI readers settled another level for its story. */
  function severity(event) {
    const ranked = Number(event.ranked && event.ranked.severity);
    if (Number.isFinite(ranked) && ranked > 0) return ranked;
    return Math.max(0, ...(event.items || []).map((x) => Number(x.storySeverity ?? x.severity) || 0));
  }

  const isRelay = (x) => lower(x.label) === "aggregator";

  // Older feeds may lack a collector count. Never count relays or repeats of one wire.
  const origins = event => new Set((event.items || [])
    .filter(x => !isRelay(x) && !["state","partisan","analysis","social","osint"].includes(lower(x.label)))
    .map(x => lower(x.reportingOrigin || x.source).replace(/ \(via google news\)$/, "")).filter(Boolean)).size;
  // News-only placement. Never change the risk score, evidence count or source text.
  function editorial(event, now = Date.now()) {
    const lead = leadOf(event), title = lower(lead.title), ev = event.ranked?.evidence;
    const age = (now - Date.parse(lead.t)) / 36e5;
    if (!(age >= 0 && age < 18) || event.ranked?.digestEligible !== true || !ev ||
        ev.partisanOnly || !(ev.official || ev.independentCount >= 1) ||
        /disput|contest|conflict/.test(ev.status || "") || (event.items || []).every(isRelay)) return "";
    if (/\?|\b(holds? .*meeting|calls for|no|not|never|may|might|could|would|will|likely|expected|unconfirmed|reportedly|rumou?rs?|speculation|must|warns?|proposes?|urges?|plans? to|denies|denied|rejects claims|analysts?|survey|unchanged|years? ago|years? since|anniversary|holidays?|concerns?|praises?|rules out|to lift|to cut|to withdraw|retract\w*)\b/.test(title)) return "";
    if (/\b(recall(?:s|ed)? (?:its |the |an? )?ambassador|(?:withdraws?|withdrew|withdrawn|pulls? out|evacuates?|evacuated|expels?)\b.{0,34}\b(?:diplomats?|embassy staff|diplomatic staff)|embassy staff .{0,14}(?:withdrawn|evacuated)|severs? diplomatic ties)\b/.test(title)) return "Diplomatic action";
    if (/\b(central bank|cbuae|monetary authority|finance ministry|minister of finance|treasury|imf|world bank)\b/.test(title) &&
        /\b(cuts?|raises?|raised|lowers?|trims?|hikes?|approves?|revises?|slashes|downgrades?)\b.{0,38}\b(rates?|outlook|gdp|growth|forecast|inflation|budget|borrowing|debt)\b/.test(title)) return "Economic decision";
    if (/\b(imposes?|lifts?|adopts?|ratifies|approves?|signs?|suspends?|closes?|reopens?|rejects?|accepts?|agrees? to)\b.{0,40}\b(sanctions|ceasefire|truce|peace deal|treaty|airspace|crossing|budget|trade deal|talks|remittances?)\b/.test(title)) return "Policy decision";
    if (/\b(mandate (?:ends|expires|extended)|(?:ends|extends|renews) .{0,28}mandate|(?:un|unicef|unhcr|iom)\b.{0,65}\b(?:displaced|displacement|famine))\b/.test(title)) return "Humanitarian and security update";
    return "";
  }

  function placement(event, now, base) {
    const lead = leadOf(event), age = (now - Date.parse(lead.t)) / 36e5;
    if (!Number.isFinite(age)) return base;
    const noise = /\b(fake colonel|fake .{0,12}colonel|rapper|shoplifting|influencer|traffic fine|recipes?)\b/i.test(lead.title);
    // Reward breadth only while new facts are arriving. Never count reprints
    // or combine this credit with the existing editorial priority.
    const r = event.ranked, ev = r?.evidence;
    const elapsed = (now - Date.parse(r?.newFactAt)) / 36e5;
    const active = age >= 0 && age < 12 && elapsed >= 0 && elapsed < 3 &&
      r?.digestEligible === true && severity(event) >= 3 && ev?.status === "confirmed" &&
      ev.provenance === true && ev.contestChecked === true && ev.partisanOnly === false &&
      Number.isInteger(ev.independentCount) && ev.independentCount >= 6 &&
      (event.items || []).some(x => !isRelay(x));
    const breadth = active ? Math.min(2.5, Math.log2(ev.independentCount / 4)) * (1 - elapsed / 3) : 0;
    return base + (editorial(event, now) ? 4.6 : breadth) - (noise ? 4 : 0) -
      Math.min(2.5, Math.max(0, age - 12) * .105);
  }

  // Diversify the lead shelf only. Shared topic does not imply a shared incident.
  function leadTopic(event) {
    const t = lower(leadOf(event).title);
    if (/\b(?:unifil|un peacekeeping force)\b/.test(t) && /\b(?:withdraw\w*|mandate|exit|pullout)\b/.test(t)) return "peacekeeping-transition";
    if (/\b(?:oil|brent|crude)\b/.test(t) && /\b(?:prices?|futures?|surge\w*|rises?|jumps?|falls?|climb\w*|soar\w*)\b/.test(t)) return "oil-prices";
    const city = t.match(/\b(beirut|damascus|tehran|riyadh|baghdad|doha|dubai|sanaa|cairo|aden)\b/);
    if (city && /\b(airport|flights?)\b/.test(t) && /\b(blockade|reopen\w*|resum\w*|suspend\w*|cancel\w*|closure|shutdown)\b/.test(t)) return city[1] + "-airport";
    if (/\b(tanker|ukmto)\b/.test(t)) {
      const sites = new Set();
      for (const item of event.matchItems || event.items || []) {
        const s = lower(item.title + (item.source === "UKMTO" ? " " + item.summary : ""));
        if (/\b(tanker|ukmto)\b/.test(s) && /\b(hit|attack|struck|projectile)\b/.test(s)) {
          for (const m of s.matchAll(/\b(j[ia]zan|yanbu|ras tanura|fujairah|ruwais|jubail|salalah|sohar|kharg|ras laffan)\b/g)) sites.add(m[1].replace("jizan","jazan"));
        }
      }
      if (sites.size === 1) return [...sites][0] + "-shipping";
    }
    return "";
  }

  function signal(events, now = Date.now()) {
    return events.filter((event) => {
      const sev = severity(event), items = event.items || [];
      if (event.ranked?.digestEligible === false) return false;
      if (sev >= 3 || editorial(event, now)) return true;
      if (sev < 2) return false;
      if (event.ranked?.evidence?.partisanOnly || (items.length && items.every(isRelay))) return false;
      return (event.ranked?.evidence?.independentCount ?? origins(event)) >= 2;
    });
  }

  const words = (s) => new Set(lower(s).replace(/[^\p{L}\p{N}\s]/gu, " ").split(/\s+/).filter((w) => w.length > 3));
  function overlap(A, B) {
    if (!A.size || !B.size) return 0;
    let n = 0;
    for (const w of A) if (B.has(w)) n++;
    return n / Math.min(A.size, B.size);
  }


  /* Group events by storyline. Inside a storyline, events whose headlines share most of their words within 24 hours
     are folded into the stronger one, so the same development does not show twice. Storylines keep the order of the
     config (Gulf first), so readers find them in the same place every day; Unassigned always goes last. */
  function group(events, { storylines = STORYLINES, fold = 0.6 } = {}) {
    // Each comparison reuses the same headline and timestamp. Merged events
    // get new identities, so their timestamps include the folded reports.
    const times = new Map(), tokens = new Map();
    function time(event) {
      if (!times.has(event)) times.set(event, Math.max(0, ...(event.items || []).map(x => Date.parse(x.t) || 0)));
      return times.get(event);
    }
    function terms(title) {
      if (!tokens.has(title)) tokens.set(title, words(title));
      return tokens.get(title);
    }
    const by = new Map();
    for (const raw of events) {
      const { storyline: s, reason } = explain(raw, storylines);
      const event = { ...raw, storylineReason: reason };
      if (!by.has(s.id)) by.set(s.id, { storyline: s, events: [] });
      const bucket = by.get(s.id).events;
      const title = leadOf(event).title;
      const twin = bucket.find((other) => !(event.ranked?.key && other.ranked?.key && event.ranked.key !== other.ranked.key) &&
        !root?.MenaWireClusters?.reportConflict?.(leadOf(other).title,title) &&
        ![leadOf(other).title,title].some(t => /\b(?:denies|denied|denial|false|retracts?|correction|disputes?|not|unconfirmed)\b/i.test(t)) &&
        Math.abs(time(other) - time(event)) < 24 * 3600e3 && overlap(terms(leadOf(other).title), terms(title)) >= fold);
      if (twin) {
        const keep = severity(event) > severity(twin) ? event : twin, drop = keep === event ? twin : event;
        const merged = { ...keep, items: [...keep.items, ...drop.items], folded: (keep.folded || 0) + 1 + (drop.folded || 0) };
        bucket.splice(bucket.indexOf(twin), 1, merged);
      } else bucket.push(event);
    }
    const groups = [...by.values()];
    for (const g of groups) {
      g.events.sort((a, b) => severity(b) - severity(a) || time(b) - time(a));
      g.top = g.events.length ? severity(g.events[0]) : 0;
      g.last = Math.max(0, ...g.events.map(time));
    }
    const rank = (g) => { const i = storylines.findIndex((s) => s.id === g.storyline.id); return i >= 0 ? i : g.storyline.id === ELSEWHERE.id ? storylines.length : storylines.length + 1; };
    return groups.sort((a, b) => rank(a) - rank(b));
  }

  const api = { STORYLINES, UNASSIGNED, ELSEWHERE, assign, explain, severity, signal, group, editorial, placement, leadTopic };
  if (typeof module === "object" && module.exports) module.exports = api;
  if (root) root.MenaStorylines = api;
})(typeof window !== "undefined" ? window : null);
