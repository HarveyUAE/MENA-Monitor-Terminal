/* Storylines: the config that groups News into the running stories a Gulf reader follows.
 *
 * Edit STORYLINES to add, rename or retire a storyline. Order matters. A storyline marked first claims any headline
 * that names one of its keywords (so a Houthi strike on Riyadh reads as a Gulf story). Otherwise an event goes to the
 * first storyline whose theatres include the event's theatre, then to the first whose keywords appear in its headline. Anything else lands in Unassigned,
 * which is shown last so nothing is hidden.
 * Inputs: events shaped like the News clusters in index.html ({items, lead, ranked}).
 * Outputs: window.MenaStorylines = {STORYLINES, UNASSIGNED, assign, severity, signal, group}. Also exported for Node tests. */
(function (root) {
  "use strict";
  const STORYLINES = [
    { id: "gulf-security", name: "Attacks on Gulf states", theatres: ["gulf"], first: true,
      keywords: ["riyadh", "jeddah", "abu dhabi", "dubai", "doha", "kuwait", "manama", "muscat", "fujairah", "ras tanura", "aramco", "khor fakkan"] },
    { id: "hormuz", name: "Hormuz and Gulf shipping", theatres: ["hormuz"],
      keywords: ["hormuz", "tanker", "ukmto", "strait", "lng carrier"] },
    { id: "iran-war", name: "Iran war and the blockade", theatres: ["iran"],
      keywords: ["iran", "tehran", "irgc", "blockade", "centcom"] },
    { id: "red-sea", name: "Red Sea and the Houthis", theatres: ["redsea", "horn"],
      keywords: ["houthi", "red sea", "bab el-mandeb", "sanaa", "yemen", "suez"] },
    { id: "israel-gaza", name: "Israel, Gaza and the West Bank", theatres: ["levant"],
      keywords: ["gaza", "west bank", "netanyahu", "eisenkot", "idf", "hamas"] },
    { id: "lebanon-syria", name: "Lebanon and Syria", theatres: ["lebanon", "syria"],
      keywords: ["lebanon", "hezbollah", "beirut", "syria", "damascus"] },
    { id: "oil-policy", name: "Oil, OPEC+ and markets", theatres: ["opec", "eastmed"],
      keywords: ["opec", "brent", "crude", "oil price", "central bank", "interest rate"] },
    { id: "iraq", name: "Iraq", theatres: ["iraq"], keywords: ["iraq", "baghdad", "erbil"] },
    { id: "north-africa", name: "Sudan, Egypt and North Africa", theatres: ["sudan", "nile", "libya", "maghreb"],
      keywords: ["sudan", "rsf", "egypt", "libya", "gerd"] },
    { id: "turkey", name: "Turkey", theatres: ["turkey"], keywords: ["turkey", "türkiye", "ankara", "erdogan"] }
  ];
  const UNASSIGNED = { id: "unassigned", name: "Unassigned" };

  const lower = (s) => String(s || "").toLowerCase();
  const leadOf = (event) => event.lead || (event.items && event.items[0]) || {};

  function assign(event, storylines = STORYLINES) {
    const lead = leadOf(event);
    const theatre = (event.ranked && event.ranked.theatre) || lead.theatre;
    const text = lower((event.ranked && event.ranked.title) || lead.title);
    const named = (s) => s.keywords.some((k) => text.includes(k));
    for (const s of storylines) if (s.first && named(s)) return s;
    for (const s of storylines) if (theatre && s.theatres.includes(theatre)) return s;
    for (const s of storylines) if (named(s)) return s;
    return UNASSIGNED;
  }

  /* The event's severity: the ranked event's when the collector scored it, else the highest item score. */
  function severity(event) {
    const ranked = Number(event.ranked && event.ranked.severity);
    if (Number.isFinite(ranked) && ranked > 0) return ranked;
    return Math.max(0, ...(event.items || []).map((x) => Number(x.severity) || 0));
  }

  const isRelay = (x) => lower(x.label) === "aggregator";

  /* Signal keeps events at severity 3 and up, and severity 2 events only when two or more outlets carry them.
     An event carried only by aggregator relays needs severity 3. */
  const outlets = (event) => new Set((event.items || []).map((x) => lower(x.source || x.url))).size;
  function signal(events) {
    return events.filter((event) => {
      const sev = severity(event), items = event.items || [];
      if (sev >= 3) return true;
      if (sev < 2) return false;
      if (items.length && items.every(isRelay)) return false;
      return outlets(event) >= 2;
    });
  }

  const words = (s) => new Set(lower(s).replace(/[^\p{L}\p{N}\s]/gu, " ").split(/\s+/).filter((w) => w.length > 3));
  function overlap(a, b) {
    const A = words(a), B = words(b);
    if (!A.size || !B.size) return 0;
    let n = 0;
    for (const w of A) if (B.has(w)) n++;
    return n / Math.min(A.size, B.size);
  }
  const time = (event) => Math.max(0, ...(event.items || []).map((x) => Date.parse(x.t) || 0));

  /* Group events by storyline. Inside a storyline, events whose headlines share most of their words within 24 hours
     are folded into the stronger one, so the same development does not show twice. Storylines keep the order of the
     config (Gulf first), so readers find them in the same place every day; Unassigned always goes last. */
  function group(events, { storylines = STORYLINES, fold = 0.6 } = {}) {
    const by = new Map();
    for (const event of events) {
      const s = assign(event, storylines);
      if (!by.has(s.id)) by.set(s.id, { storyline: s, events: [] });
      const bucket = by.get(s.id).events;
      const title = leadOf(event).title;
      const twin = bucket.find((other) => Math.abs(time(other) - time(event)) < 24 * 3600e3 && overlap(leadOf(other).title, title) >= fold);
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
    const rank = (g) => { const i = storylines.findIndex((s) => s.id === g.storyline.id); return i < 0 ? storylines.length : i; };
    return groups.sort((a, b) => rank(a) - rank(b));
  }

  const api = { STORYLINES, UNASSIGNED, assign, severity, signal, group };
  if (typeof module === "object" && module.exports) module.exports = api;
  if (root) root.MenaStorylines = api;
})(typeof window !== "undefined" ? window : null);
