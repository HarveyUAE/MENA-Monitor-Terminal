/* Top events: a dense table of clustered wire events, rendered into #todayEvents.
 *
 * Data: top-level events[] in data/feed.json (written by scripts/fetch_feeds.py). Each event is a cluster of reports of
 *   the same development: {key,title,theatre,tag,countries,entities,severity,first,last,size,grades,gradeMix,sources,
 *   items,timeline,score}. When events[] is absent (older feed.json) the table degrades to the latest graded items.
 * Inputs: window.menaSiteJson (shared cached fetch, falls back to fetch), "mena:feed-updated" {items,events},
 *   "mena:watchlist", localStorage menaWatchlist.v1 (read only), window.MenaBriefings.wireHref (optional deep link).
 * Outputs: window.MenaEvents supplies ranked events and briefing links. "mena:event-select" carries an expanded event.
 * Severity comes from rules and two AI readers (docs/SETTLING.md). It is not an analyst judgement. */
(() => {
  "use strict";
  const MOUNT_ID = "todayEvents";
  const VISIBLE = 12;
  const MAX_ROWS = 30;
  const REFRESH_MS = 180000; // Match the shared wire refresh cadence.

  let events = [];
  let degraded = false;
  let asOf = "";
  let expandedKey = "";
  let showAll = false;
  let loaded = false;
  let failed = false;
  let lastWirePush = -Infinity;

  const mount = () => document.getElementById(MOUNT_ID);
  const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const safeUrl = (u) => (/^https:\/\//i.test(String(u || "")) ? String(u) : "");
  const ms = (iso) => { const t = Date.parse(iso || ""); return Number.isFinite(t) ? t : 0; };

  function ago(iso) {
    const t = ms(iso);
    if (!t) return "";
    const m = Math.max(0, Math.round((Date.now() - t) / 60000));
    if (m < 1) return "now";
    if (m < 60) return m + "m";
    if (m < 2880) return Math.round(m / 60) + "h";
    return Math.round(m / 1440) + "d";
  }
  function clock(iso) {
    const t = ms(iso);
    if (!t) return "";
    try { return new Date(t).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", hour12: false, timeZone: "UTC" }) + " UTC"; }
    catch { return iso; }
  }

  function watchlist() {
    try {
      const w = JSON.parse(localStorage.getItem("menaWatchlist.v1") || "null");
      if (w && typeof w === "object") {
        return {
          countries: Array.isArray(w.countries) ? w.countries.map(String) : [],
          theatres: Array.isArray(w.theatres) ? w.theatres.map(String) : [],
          keywords: Array.isArray(w.keywords) ? w.keywords.map((k) => String(k).toLowerCase()).filter(Boolean) : []
        };
      }
    } catch {}
    return { countries: [], theatres: [], keywords: [] };
  }
  function watchHit(ev, w) {
    const title = (ev.title || "").toLowerCase();
    if ((ev.countries || []).some((c) => w.countries.includes(c))) return true;
    if (w.theatres.includes(ev.theatre)) return true;
    return w.keywords.some((k) => title.includes(k));
  }

  /* Rows from events[]; or, for a feed without events[], one row per story from the latest graded items. */
  function rowsFrom(feed, eligible = () => true, now = Date.now()) {
    const relevant = row => !window.MenaEnglish?.sportsFeature?.(row.title);
    const items = Array.isArray(feed?.items) ? feed.items.filter(relevant) : [];
    if (Array.isArray(feed?.events) && feed.events.length) {
      const leads = new Map(items.map(item => [JSON.stringify([item.eventKey, item.title]), item]));
      const byUrl = new Map(items.map(item => [item.url, item]));
      const titles = new Map();
      for (const item of items) {
        if (!item.eventKey || !item.title) continue;
        if (!titles.has(item.eventKey)) titles.set(item.eventKey, []);
        titles.get(item.eventKey).push(item.title);
      }
      const ranked = feed.events.filter(row => relevant(row) && eligible(row));
      const selected = window.MenaStoryModel?.distinct(ranked,MAX_ROWS) || ranked.slice(0,MAX_ROWS);
      const rows = selected.map(ev => ({
        ...ev,
        // A secondary headline can supply the missing location on the lead.
        incidentTitles: titles.get(ev.key) || (Array.isArray(ev.items) ? ev.items : []).map(url => byUrl.get(url)?.title).filter(Boolean),
        lead: leads.get(JSON.stringify([ev.key, ev.title])) || ev.items?.map(url => byUrl.get(url)).find(item => item?.title === ev.title)
      }));
      return { rows, degraded: false };
    }
    const rank = (x) => ("ABCDEF".indexOf((x.grade || "C")[0]) + 1 || 9);
    const cutoff = now - 36 * 3600 * 1000;
    const fresh = items.filter((x) => ms(x.t) > cutoff && ms(x.t) <= now && x.digestEligible !== false && x.url && x.title);
    const byStory = new Map();
    for (const x of [...fresh].sort((a, b) => rank(a) - rank(b) || ms(b.t) - ms(a.t))) {
      const k = x.eventKey || x.story || x.url;
      const g = byStory.get(k);
      if (g) g.members.push(x); else byStory.set(k, { lead: x, members: [x] });
    }
    const rows = [...byStory.values()]
      .sort((a, b) => ((b.lead.severity || 0) - (a.lead.severity || 0)) || b.members.length - a.members.length || ms(b.lead.t) - ms(a.lead.t))
      .map(({ lead, members }) => {
        const grades = {};
        for (const m of members) grades[m.grade || "C3"] = (grades[m.grade || "C3"] || 0) + 1;
        const sorted = [...members].sort((a, b) => ms(a.t) - ms(b.t));
        return {
          key: lead.eventKey || lead.story || lead.url, title: lead.title, theatre: lead.theatre, tag: lead.tag, lead,
          countries: lead.countries || [], entities: lead.entities || [], severity: lead.severity || 0,
          first: sorted[0].t, last: sorted[sorted.length - 1].t, size: members.length, grades,
          gradeMix: Object.keys(grades).sort().map((g) => grades[g] + "\u00d7" + g).join(" \u00b7 "),
          sources: [...new Set(members.map((m) => String(m.source || "").replace(" (via Google News)", "")))].slice(0, 12),
          items: members.map((m) => m.url),
          timeline: sorted.slice(0, 6).map((m) => ({ t: m.t, source: String(m.source || "").replace(" (via Google News)", ""), grade: m.grade || "C3", title: m.title, url: m.url }))
        };
      }).filter(eligible).slice(0, MAX_ROWS);
    return { rows, degraded: true };
  }

  function leadReport(ev) {
    const tl = Array.isArray(ev.timeline) ? ev.timeline : [];
    return ev.lead || tl.find(report => report.title === ev.title && safeUrl(report.url));
  }
  function leadUrl(ev) {
    const tl = Array.isArray(ev.timeline) ? ev.timeline : [];
    return safeUrl(leadReport(ev)?.url) || safeUrl(tl[0]?.url) || safeUrl(ev.items?.[0]);
  }
  function coverageHref(ev) {
    return window.MenaBriefings?.wireHref(leadUrl(ev)) || "";
  }

  const rankingStopWords = new Set(["after", "amid", "and", "before", "from", "into", "mideast", "news", "other", "reports", "said", "says", "that", "the", "with"]);
  function headlineWords(title) {
    const words = String(title).toLowerCase()
      .replace(/\b(?:one|two|three|four|five|six|seven|eight|nine|ten)\b/g, "")
      .replace(/\b(?:hit|hits|struck|strikes?)\b/g, "strike")
      .match(/[\p{L}]{3,}/gu) || [];
    return new Set(words.filter(word => !rankingStopWords.has(word)).map(word => word.replace(/s$/, "")));
  }
  /* Today leads with the highest-ranked material event on the Gulf itself (an attack on a GCC state, Gulf shipping
     or energy, a Gulf or Fed rate decision), when one is in the window. The rest keep their rank order. */
  /* A material Gulf event moves to the top, unless the top event is itself material and more severe: a Libyan
     force majeure or an Egyptian devaluation can still lead a day when the Gulf news is smaller. */
  function gulfFirst(ranked) {
    const i = ranked.findIndex(event => event?.material?.gulf);
    if (i <= 0) return ranked.slice();
    const top = ranked[0], sev = event => Number(event?.severity) || 0;
    if (top?.material?.kind && sev(top) > sev(ranked[i])) return ranked.slice();
    return [ranked[i], ...ranked.slice(0, i), ...ranked.slice(i + 1)];
  }

  // Only legacy feeds without a fact clock may fall back to publication time.
  function currentDevelopment(row, now = Date.now()) {
    const at = Date.parse("newFactAt" in row ? row.newFactAt : row.last);
    return at <= now && now - at < 36 * 3600e3;
  }
  function todayRows(feed, limit, now = Date.now()) {
    const eligible = row => row.digestEligible !== false && (Number(row.severity) >= 3 || row.prominent === true) && currentDevelopment(row, now);
    const recent = rowsFrom(feed, eligible, now).rows;
    const distinct = distinctRows(freshLead(gulfFirst(recent), now), limit * 2, { incidents: true });
    return balanceLeads(distinct, limit, now);
  }

  // Consider the next page only when a third story from one theatre crowds
  // out a comparably serious, recently corroborated outcome elsewhere.
  function balanceLeads(rows, limit, now = Date.now()) {
    const chosen = rows.slice(0, limit), reserve = rows.slice(limit, limit * 2);
    const event = row => row.ranked || row;
    const count = theatre => chosen.filter(row => event(row).theatre === theatre).length;
    const age = row => (now - Date.parse("newFactAt" in row ? row.newFactAt : row.last)) / 36e5;
    for (let i = chosen.length - 1; i >= 2 && reserve.length; i--) {
      const current = event(chosen[i]), ev = current.evidence;
      if (!current.theatre || count(current.theatre) <= 2 || !(current.score > 0) ||
          current.severity >= 5 || !ev?.status || ev.status === "confirmed" || (ev.official && ev.status !== "disputed") || age(current) < 2) continue;
      const j = reserve.findIndex(item => {
        const row = event(item), proof = row.evidence;
        return row.theatre && count(row.theatre) < 2 && row.digestEligible !== false &&
          row.score >= .85 * current.score && row.severity >= Math.max(4, current.severity) &&
          age(row) >= 0 && age(row) <= LEAD_HOURS && proof?.status === "confirmed" &&
          !proof.partisanOnly && proof.independentCount >= 2 && !ROUND_UP.test(row.title || "") &&
          !(STOPPED.test(row.title || "") && !HARMED.test(row.title || ""));
      });
      if (j >= 0) {
        chosen.splice(i, 1);
        chosen.push(reserve.splice(j, 1)[0]);
      }
    }
    return chosen;
  }

  /* Who takes the top. A story leads for twelve hours after its last new fact (new_fact_at in fetch_feeds.py). Then the first serious
     story with something new takes over, a Gulf one before others, and the old leader stays right below it. A story that is not
     confirmed (one side's word, a single newsroom) gives way at any time, but only to a confirmed one of nearly the same rank. With no such story
     the leader keeps its place. */
  const LEAD_HOURS = 12;
  const ROUND_UP = /^UKMTO #\d+|\b(?:latest|live(?: updates?)?|round-?up|briefing)\s*[:|–-]|^(?:middle east|iran|gulf|yemen)(?: \w+)? (?:war|crisis|conflict)\s*:/i;
  const STOPPED = /\b(?:intercept\w*|sh(?:ot|oots) down|down(?:s|ed)|destroy(?:s|ed))\b.{0,30}\b(?:drones?|missiles?|rockets?)\b|\b(?:drones?|missiles?|rockets?)\b.{0,30}\b(?:intercepted|shot down|downed|destroyed)\b/i;
  const HARMED = /\b(?:kill\w*|dead|die[sd]?|wound\w*|injur\w*|hit|hits|struck|fire|ablaze|alight|burn\w*|damag\w*|debris|evacuat\w*)\b/i;
  function freshLead(ranked, now = Date.now()) {
    const fresh = row => {
      if (!("newFactAt" in row) && !row.last) return true;
      const at = Date.parse("newFactAt" in row ? row.newFactAt : row.last);
      return at <= now && now - at <= LEAD_HOURS * 3600e3;
    };
    const confirmed = row => row?.evidence?.status === "confirmed" && !row.evidence.partisanOnly;
    if (!ranked.length) return [];
    const current = fresh(ranked[0]);
    if (current && (!ranked[0].evidence?.status || confirmed(ranked[0]))) return ranked.slice();
    // What does not take the top: a story with one independent newsroom, a claim, a round-up, a drone that was stopped, or one well below the leader in the ranking.
    const serious = row => row !== ranked[0] && (!current || confirmed(row)) && fresh(row) && Number(row.severity || 0) >= 4 && Number(row.evidence?.independentCount || 0) >= 2 &&
      !["claimed", "disputed"].includes(row.evidence.status) && !row.evidence.withheld && !row.evidence.partisanOnly && row.digestEligible !== false &&
      !ROUND_UP.test(row.title || "") && !(STOPPED.test(row.title || "") && !HARMED.test(row.title || "")) && Number(row.score || 0) >= .8 * Number(ranked[0].score || 0);
    let i = ranked.findIndex(row => serious(row) && row.material?.gulf);
    if (i < 0) i = ranked.findIndex(serious);
    return i < 0 ? ranked.slice() : [ranked[i], ...ranked.slice(0, i), ...ranked.slice(i + 1)];
  }

  /* One incident, several headlines: "UAE condemns drone attack on Kuwait", "IRGC claims Kuwait strike" and "Kuwait's
     air defences repel drones" are the same event to a reader. Two rows are one incident when they share a theatre,
     fall within 24 hours of each other, and their headlines name the same specific place and the same kind of
     incident. Broad country names such as Yemen or Iran are left out of the places, because they would join every
     story in a theatre. Saudi and UAE are left out too, because headlines use them for the actor ("Saudi-backed",
     "UAE condemns") as often as for the place; their cities stay in. */
  const INCIDENT_PLACES = new Set(("kuwait qatar bahrain oman riyadh jeddah dhahran dubai dhabi fujairah " +
    "ruwai tanura jubail yanbu rasisa hormuz mandeb hodeidah taiz aden sanaa marib khartoum darfur fasher beirut gaza rafah baghdad erbil basra " +
    "tehran isfahan natanz bandar haifa eilat suez sinai tripoli benghazi damascu aleppo golan").split(" "));
  const INCIDENT_KINDS = { drone: "drone", missile: "missile", rocket: "missile", mine: "mine", tanker: "ship",
    ship: "ship", vessel: "ship", freighter: "ship", seafarer: "ship", strike: "strike", airstrike: "strike",
    bombing: "strike", explosion: "blast", blast: "blast", seized: "seizure", seizure: "seizure", hijack: "seizure" };
  function rowTime(row) {
    const value = row.last || row.at || row.t;
    return Number.isFinite(value) ? value : ms(value);
  }
  // A repeated headline can have different feed keys and no named incident.
  // Preserve numbers and punctuation so e.g. +2% and -2% stay distinct.
  const headline = title => String(title || "").trim().replace(/\s+/g, " ").toLowerCase();
  function incidentMarks(title) {
    // LNG carriers are vessels. A bare "carrier" can also mean an airline.
    const words = headlineWords(String(title).replace(/\b(?:lng|gas|oil) carriers?\b/gi, "tanker").replace(/\bras[ -]?isa\b/gi, "rasisa"));
    return { places: new Set([...words].filter(word => INCIDENT_PLACES.has(word))),
      kinds: new Set([...words].map(word => INCIDENT_KINDS[word]).filter(Boolean)) };
  }
  // A UKMTO attribution can put a Red Sea sinking under Hormuz. Require
  // both the same vessel class and explicit offshore location to cross theatres.
  function offshoreSinking(title) {
    const sinking = /\b(tanker|freighter|vessel|ship)\s+(?:sinks|sunk|sank)\b.{0,48}?\boff\s+(djibouti|aden|hodeidah|fujairah|oman)\b/i;
    const ship = sinking.exec(title);
    return ship && (ship[1] + " " + ship[2]).toLowerCase();
  }
  // Presentation only. A matching conversation is a navigation shortcut, never
  // additional evidence. Keep each report's own event, source and timestamp.
  const contactWords = /\b(?:discuss(?:es|ed)?|congratulat(?:es|ed)|phone|calls?|called|spoke|speaks?)\b/i;
  // Resolve spelling variants only against names tagged by the collector.
  // Restrict this vocabulary to the current batch of reports.
  const spelling = name => name.toLowerCase().replace(/ss/g, "s").replace(/z/g, "s");
  function participants(rows) {
    const names = new Set();
    for (const row of rows) {
      if (!contactWords.test(row.title)) continue;
      for (const entity of Array.isArray(row.entities) ? row.entities : []) {
        if (typeof entity !== "string" || !entity.includes(" ")) continue;
        const surname = entity.split(/[ -]/).pop();
        if (/^[A-Z][a-z]{3,}$/.test(surname)) names.add(spelling(surname));
      }
    }
    return names;
  }
  function conversation(row, names) {
    if (!contactWords.test(row.title) ||
        /\b(?:will|expected|plans?|scheduled|visit|meeting|met|denies|denied)\b/i.test(row.title)) return "";
    const pair = new Set(spelling(row.title).split(/[^a-z]+/).filter(word => names.has(word)));
    return pair.size === 2 ? [...pair].sort().join("/") : "";
  }

  function relatedGroups(rows, reports = row => [row]) {
    const names = participants(rows.flatMap(reports));
    const groups = [], byEvent = new Map(), contacts = new Map(), byHeadline = new Map();
    const wire = window.MenaWireClusters;
    for (const row of rows) {
      const items = reports(row);
      const stamp = Math.max(...items.map(rowTime));
      const lead = row.lead || items[0];
      const event = row.splitEvent ? null : row.ranked?.incidentKey || lead?.incidentKey || row.ranked?.eventId || lead?.eventId || lead?.eventKey;
      const title = wire?.headlineKey?.(lead);
      const repeats = title && byHeadline.get(title);
      const pair = items.map(item => conversation(item, names)).find(Boolean);
      let group = event && byEvent.get(event);
      if (!group && repeats) group = repeats.find(g => wire.sameHeadline(lead, g.first.lead || reports(g.first)[0]));
      const prior = pair && contacts.get(pair);
      if (!group && prior && stamp && Math.abs(prior.stamp - stamp) <= 6 * 3600e3) group = prior;
      // A generic first headline must not bridge contradictory incident sites.
      if (group && [group.first,...group.related].some(other =>
        items.some(a => reports(other).some(b => wire?.reportConflict?.(a.title,b.title))))) group = null;
      if (!group) {
        group = { first: row, stamp, related: [] };
        groups.push(group);
        if (title) {
          if (repeats) repeats.push(group);
          else byHeadline.set(title, [group]);
        }
      } else group.related.push(row);
      if (event) byEvent.set(event, group);
      if (pair && stamp) contacts.set(pair, group);
    }
    return groups;
  }

  function targetedLocations(row) {
    const places = new Set();
    for (const title of [row.title, ...(row.incidentTitles || [])]) {
      if (/\bassassinat(?:ion|ed|es?)\b/i.test(title)) {
        for (const place of incidentMarks(title).places) places.add(place);
      }
    }
    return places;
  }
  // A death and its later confirmation can occupy two lead slots. Require
  // the same organisation and senior role, plus a shared named person in
  // the source headlines. Never pool the stories or their confirmations.
  function commanderNames(row) {
    const reports = [row.title, ...(row.incidentTitles || [])];
    const death = text => /\b(?:killed|kills?|death|dead|assassinated)\b/i.test(text) &&
      /\b(?:military (?:chief|commander)|chief of staff)\b/i.test(text) &&
      !/\b(?:denies|denied|denial|not|unconfirmed|reportedly|may|might|possibly|former|deputy|kataib|iraqi)\b|\?/i.test(text);
    const group = text => window.MenaWireClusters?.leaderGroup?.(text) ||
      /\b(hezbollah|hamas|houthis?)\b/i.exec(text)?.[1].toLowerCase();
    const actor = group(row.title);
    if (!actor || !death(row.title)) return new Set();
    const names = new Set();
    for (const title of reports) {
      if (group(title) !== actor || !death(title)) continue;
      for (const name of title.matchAll(/\b([A-Z][a-z]{2,}) (?:Abu|Abou|al)[ -]([A-Z][a-z]{2,})\b/g)) {
        names.add(actor + ":" + name[0].toLowerCase().replace(" abou ", " abu ").replace(" al-", " al "));
      }
    }
    return names;
  }
  function conflictingLeads(a,b) {
    if (window.MenaWireClusters?.reportConflict?.(a.title,b.title)) return true;
    const role = /\b(?:military (?:chief|commander)|chief of staff)\b/i;
    if (!role.test(a.title) || !role.test(b.title)) return false;
    // Similarity is especially high for a denial quoting the original headline.
    const uncertainty = /\b(?:denies|denied|denial|not|alive|survives?|survived|false|unconfirmed|disputes?|refutes?|reportedly|may|might|possibly)\b|\?/i;
    if (uncertainty.test(a.title) || uncertainty.test(b.title)) return true;
    const x = commanderNames(a), y = commanderNames(b);
    return x.size && y.size && ![...x].some(name => y.has(name));
  }
  function sameIncident(a, b) {
    if (!a || !b) return false;
    if (conflictingLeads(a,b)) return false;
    if (a.incidentKey && a.incidentKey === b.incidentKey) return true;
    if ((a.key && a.key === b.key) || a.items?.some(url => b.items?.includes(url))) return true;
    const start = rowTime(a), end = rowTime(b);
    if (!start || !end || Math.abs(start - end) > 24 * 3600e3) return false;
    const sinking = offshoreSinking(a.title);
    if (sinking && sinking === offshoreSinking(b.title)) return true;
    if (window.MenaWireClusters?.sameHeadline?.(a,b)) return true;
    if (!a.theatre || a.theatre !== b.theatre) return false;
    const title = headline(a.title);
    if (title && title === headline(b.title)) return true;
    const commanders = commanderNames(a);
    if (commanders.size && [...commanderNames(b)].some(name => commanders.has(name))) return true;
    const names = participants([a, b]);
    const pair = conversation(a, names);
    if (pair && pair === conversation(b, names) && Math.abs(start - end) <= 6 * 3600e3) return true;
    if (/assassinat/i.test(a.title) && /assassinat/i.test(b.title)) {
      const places = targetedLocations(b);
      if ([...targetedLocations(a)].some(name => places.has(name))) return true;
    }
    const x = incidentMarks(a.title), y = incidentMarks(b.title);
    return [...x.places].some(place => y.places.has(place)) && [...x.kinds].some(kind => y.kinds.has(kind));
  }

  function distinctRows(ranked, limit = ranked.length, options = {}) {
    const selected = [];
    for (const event of ranked) {
      if (selected.length >= limit) break;
      const words = headlineWords(event.title);
      const same = selected.some(({event: prior, words: previous}) => {
        if (conflictingLeads(event,prior)) return false;
        if (event.incidentKey && event.incidentKey === prior.incidentKey) return true;
        if ((event.key && event.key === prior.key) || event.items?.some(url => prior.items?.includes(url))) return true;
        if (options.incidents && sameIncident(event, prior)) return true;
        if (event.theatre !== prior.theatre || Math.abs(ms(event.last) - ms(prior.last)) > 24 * 3600e3) return false;
        const shared = [...words].filter(word => previous.has(word)).length;
        return shared >= 4 && shared / Math.min(words.size, previous.size) >= .75;
      });
      if (!same) selected.push({event, words});
    }
    return selected.map(({event}) => event);
  }

  /** Two headlines in nearly the same words; linked stories may differ a little more. */
  function alike(a, b, linked = false) {
    const x = headlineWords(a), y = headlineWords(b), shared = [...x].filter(word => y.has(word)).length, part = shared / Math.min(x.size, y.size);
    return shared >= 4 && part >= .75 || linked && shared >= 3 && part >= .6;
  }
  /** The main developments on Today. The map counts the shipping notices, so only the newest attack is listed, for six hours or until a
      newspaper reports it. A repeat is dropped only when it is plainly the same story: seeing one twice costs a line, and hiding a
      second attack would mislead. */
  const SHIP_HIT = /^(?=.*\b(?:tankers?|ships?|vessels?|carriers?|freighters?)\b)(?=.*\b(?:struck|strikes?|hits?|attack(?:s|ed)?|targeted|damage[sd]?|projectiles?|explosion|explodes?|ablaze|on fire|sinks?|sank|sunk)\b)/i;
  /* A market report, a strike on warships or a piece on "tanker attacks" at large is not a report of an attack on a merchant ship. "Oil tanker struck" is. */
  const NOT_A_SHIP_HIT = /^(?:(?:asian?|european?|gulf|us|global|world) )?(?:oil|crude|brent|wti|gas|lng|gold|stocks?|shares?|futures)\b(?! (?:products? |and gas )?(?:tankers?|carriers?|ships?|vessels?|cargo)\b)|\b(?:prices?|stocks|shares|markets?|freight rates?|insur\w+|irgc|nav(?:y|al)|warships?|frigates?|destroyers?|gunboats?|aircraft carriers?)\b|^(?!.*\b(?:struck|strikes?|hits?|attacked|targeted|damage[sd]?|explosion|explodes?|ablaze|on fire|sinks?|sank|sunk)\b).*\b(?:tanker|ship|shipping|vessel) attacks\b|\battacks on (?:\w+ )?(?:tankers|ships|shipping|vessels)\b|\b(?:us|american|israeli|saudi) (?:air ?)?strikes\b/i;
  /* The same event in other words. Each rule needs a detail that two events of one day do not share by chance. */
  const COUNT = {two:2, three:3, four:4, five:5, six:6, seven:7, eight:8, nine:9, ten:10};
  const VICTIM = /\b(scientist|physicist|chemist|general|commander|minister|cleric|journalist|judge|diplomat|ambassador)\b/i;
  function retold(a, b) {
    if (!a.theatre || a.theatre !== b.theatre || Math.abs(rowTime(a) - rowTime(b)) > 24 * 3600e3) return false;
    const x = a.title || "", y = b.title || "";
    if (/assassinat/i.test(x) && /assassinat/i.test(y)) {
      const victim = title => { const word = VICTIM.exec(title)?.[1].toLowerCase(); return /physicist|chemist/.test(word) ? "scientist" : word; };
      if (victim(x) && victim(x) === victim(y) && !/\b(?:another|second|two|three)\b/i.test(x + " " + y)) return true;
    }
    // Their own attacks on Saudi Arabia, counted: "claim four attacks on Saudi…", "say they attacked four sites across Saudi Arabia".
    const claim = title => /\bSaudi\b/.test(title) && (m => m && (COUNT[(m[1] || m[2]).toLowerCase()] || Number(m[1] || m[2])))(
      /\bhouthis?\b.{0,12}\b(?:claims? (\w+) (?:attacks|strikes|operations) (?:on|against)|(?:say|claim) they (?:attacked|struck|hit|targeted) (\w+) (?:sites|targets|facilities))\b/i.exec(title));
    if (claim(x) && claim(x) === claim(y)) return true;
    // Car carriers are few, so two hit within four hours are one ship. Tankers are many: two of those stay two.
    const car = title => /\b(?:vehicle|car)[ -]carrier\b/i.test(title) && SHIP_HIT.test(title);
    const began = row => Date.parse(row.first || row.last);   // a story goes on being updated for hours
    return car(x) && car(y) && Math.abs(began(a) - began(b)) <= 4 * 3600e3;
  }
  const GUIDE = /\b(?:what|everything) (?:\w+ ){0,4}(?:needs?|have|has) to know\b|\bresidents[\u2019'] update\b/i;   // a list of the day's news, not a development
  /** The one story an escalation names, as a Today row, while it is still in the wire and not held. */
  function pinned(id, feed = wire, now = Date.now()) {
    return id ? rowsFrom(feed, row => row.eventId === id && row.digestEligible !== false && currentDevelopment(row, now), now).rows.find(row => row.eventId === id) || null : null;
  }
  /** `lead`: a row to list first, once; retellings of it drop out like any other repeat. */
  function mainRows(rows, limit, now = Date.now(), lead = null) {
    if (lead) rows = [lead, ...rows.filter(row => row.eventId !== lead.eventId)];
    rows = rows.filter(row => !GUIDE.test(row.title || ""));
    const linked = (a, b) => (a.relatedEvents || []).includes(b.eventId) || (b.relatedEvents || []).includes(a.eventId);
    const apart = (a, b) => { const x = incidentMarks(a.title).places, y = incidentMarks(b.title).places; return x.size && y.size && ![...x].some(place => y.has(place)); };
    const NOTICE = /^UKMTO #/, at = row => Date.parse(row.last || row.first), newest = rows.filter(row => /^UKMTO #\d+ · Attack\b/.test(row.title || "")).sort((a, b) => at(b) - at(a))[0];
    const spot = newest && window.MenaAnswers?.notice?.(newest.title, newest.summary?.text || "")?.title || newest?.title || "";
    const names = (spot.replace(/^Attack on a ship reported/, "").match(/\b[A-Z][a-z]{2,}\b/g) || []).filter(word => !/^(?:The|UKMTO|Attack|Strait|Gulf|Sea|Arabian|Northern|Southern|Central)$/.test(word));
    // Only a story first seen around the notice or later can be about it. An older one that is published again is another attack.
    const began = row => Date.parse(row.first || row.last);
    const told = row => !NOTICE.test(row.title || "") && began(row) >= began(newest) - 36e5 && SHIP_HIT.test(row.title || "") && !NOT_A_SHIP_HIT.test(row.title) && (linked(row, newest) || row.theatre === newest.theatre && names.some(name => row.title.includes(name)));
    const list = alone => {
      const kept = [];
      for (const row of rows) {
        if (kept.length >= limit) break;
        if (NOTICE.test(row.title || "") && row !== alone || kept.some(old => !apart(old, row) && !conflictingLeads(old, row) && (alike(old.title, row.title, linked(old, row)) || sameIncident(old, row) || retold(old, row)))) continue;
        kept.push(row);
      }
      return kept;
    };
    const without = list(null);   // a story below the last line listed tells the reader nothing
    if (!newest || now - at(newest) >= 6 * 36e5 || without.some(told)) return without;
    const own = list(newest);   // ranked below the last line, it takes that line
    return own.includes(newest) ? own : [...without.slice(0, limit - 1), newest];
  }

  /* One row of the Today table is the compact story card (story-card.js) plus the timeline toggle and its detail. */
  function rowHtml(ev, w) {
    const open = ev.key === expandedKey;
    const sev = Math.min(5, Math.max(0, Number(ev.severity) || 0));
    const n = Number(ev.size) || 1;
    const reportCount = n + (n === 1 ? " report" : " reports");
    const tax = window.MenaTaxonomy;
    const status = ev.evidence && ev.evidence.status;
    const model = {
      key: ev.key, eventId: ev.eventId || ev.key, idx: -1, title: ev.title, url: leadUrl(ev), href: coverageHref(ev),
      theatre: ev.theatre ? { id: ev.theatre, name: tax ? tax.name(ev.theatre, "") : "", short: tax ? tax.short(ev.theatre, "") : "" } : null,
      sev, evidence: status ? { ...ev.evidence, tip: window.MenaEvidenceTip ? window.MenaEvidenceTip(ev.evidence) : "" } : null,
      reports: n, time: ev.last, first: ev.first, updated: n > 1, watch: watchHit(ev, w),
    };
    const toggle = `<button type="button" class="ev-tg" aria-expanded="${open}" aria-label="${esc((open ? "Hide " : "Show ") + reportCount + " for " + ev.title)}" title="Reporting timeline">${n}<span aria-hidden="true">${open ? "\u2212" : "\u2304"}</span></button>`;
    if (!window.MenaStoryCard) return `<li class="ev" data-key="${esc(ev.key)}" data-sev="${sev}">${esc(ev.title)}</li>`;
    return window.MenaStoryCard.render(model, {
      variant: "compact", cls: "ev sc-oneline" + (open ? " open" : ""), attrs: `data-key="${esc(ev.key)}"`,
      titleClass: "ev-title", tail: toggle, detail: open ? detailHtml(ev) : "",
    });
  }

  function detailHtml(ev) {
    const tl = (Array.isArray(ev.timeline) ? ev.timeline : []).map((t) => {
      const u = safeUrl(t.url);
      const head = u ? `<a href="${esc(u)}" target="_blank" rel="noopener noreferrer">${esc(t.title)}</a>` : esc(t.title);
      return `<li><time datetime="${esc(t.t)}">${esc(clock(t.t))}</time> <b>${esc(t.source)}</b> ${head}</li>`;
    }).join("");
    const more = (Number(ev.size) || 0) > (ev.timeline || []).length ? `<p class="ev-more">${(Number(ev.size) || 0) - (ev.timeline || []).length} more reports in this event.</p>` : "";
    const ents = (ev.entities || []).length ? `<p class="ev-ents"><b>Named:</b> ${(ev.entities || []).map(esc).join(", ")}</p>` : "";
    const src = (ev.sources || []).length ? `<p class="ev-srcs"><b>${ev.sources.length} ${ev.sources.length === 1 ? "source" : "sources"}:</b> ${ev.sources.map(esc).join(", ")}</p>` : "";
    const cov = coverageHref(ev);
    const covLink = cov ? `<a class="btn sm" href="${esc(cov)}">Full coverage</a>` : "";
    return `<div class="ev-detail"><ol class="ev-tl">${tl}</ol>${more}${src}${ents}` +
      `<div class="ev-acts">${covLink}<span class="ev-note">Severity is rule-based on the headline, not an analyst judgement.</span></div>` +
      `<div class="ev-impl" data-event="${esc(ev.key)}"></div></div>`;
  }

  const CSS = `
  #${MOUNT_ID} .ev-list{list-style:none;margin:0;padding:0}
  #${MOUNT_ID} .ev.sc-oneline{display:grid;grid-template-columns:minmax(0,1fr) auto auto;align-items:center;gap:0 12px;min-block-size:32px;padding:2px 8px 2px 12px}
  #${MOUNT_ID} .ev.sc-oneline .sc-h{display:block;flex:none;min-width:0}
  #${MOUNT_ID} .ev.sc-oneline .sc-title{display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;-webkit-line-clamp:1;font-size:14px;font-weight:600}
  #${MOUNT_ID} .ev.sc-oneline .sc-meta{flex-wrap:nowrap;white-space:nowrap}
  #${MOUNT_ID} .ev.open .sc-title{white-space:normal}
  #${MOUNT_ID} .ev-detail{grid-column:1/-1;padding:2px 8px 8px 0;color:var(--ink,#222)}
  #${MOUNT_ID} .ev-tg{all:unset;box-sizing:border-box;display:inline-flex;align-items:center;justify-content:center;gap:4px;min-width:28px;min-height:28px;cursor:pointer;border:1px solid transparent;border-radius:4px;font-size:14px;color:var(--mute,#555)}
  #${MOUNT_ID} .ev-tg:hover{border-color:var(--line,#ccc);color:var(--ink,#222)}
  #${MOUNT_ID} .ev-tg:focus-visible,#${MOUNT_ID} .ev-title:focus-visible{outline:2px solid var(--ink,#222);outline-offset:1px}
  #${MOUNT_ID} .ev-tl{list-style:none;margin:0;padding:0}
  #${MOUNT_ID} .ev-tl li{padding:2px 0;border-top:1px dotted var(--line,#ddd);line-height:1.35;font-size:14px}
  #${MOUNT_ID} .ev-tl li:first-child{border-top:0}
  #${MOUNT_ID} .ev-tl time{font:14px ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;color:var(--mute,#555)}
  #${MOUNT_ID} .ev-tl a{color:var(--ink,#222)}
  #${MOUNT_ID} .ev-detail p{margin:4px 0 0;font-size:14px;color:var(--mute,#555)}
  #${MOUNT_ID} .ev-acts{display:flex;align-items:center;flex-wrap:wrap;gap:6px 8px;margin-top:6px}
  #${MOUNT_ID} .ev-note{font-size:14px;color:var(--mute,#555)}
  #${MOUNT_ID} .ev-impl:empty{display:none}
  #${MOUNT_ID} .ev-foot{display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:4px 8px;padding:4px 6px;border-top:1px solid var(--line,#ddd);font-size:14px;color:var(--mute,#555)}
  #${MOUNT_ID} .ev-foot button{all:unset;cursor:pointer;color:var(--ink,#222);text-decoration:underline}
  #${MOUNT_ID} .ev-foot button:focus-visible{outline:2px solid var(--ink,#222);outline-offset:2px}
  #${MOUNT_ID} .ev-empty{padding:8px;color:var(--mute,#555)}
  @media (max-width:599px){
    #${MOUNT_ID} .ev.sc-oneline{grid-template-columns:minmax(0,1fr) auto;padding-block:4px}
    #${MOUNT_ID} .ev.sc-oneline .sc-title{white-space:normal;display:-webkit-box;-webkit-line-clamp:2}
    #${MOUNT_ID} .ev.sc-oneline .sc-meta{grid-column:1;grid-row:2;flex-wrap:wrap;white-space:normal}
    #${MOUNT_ID} .ev-tg{grid-column:2;grid-row:1/3}
    #${MOUNT_ID} .ev-detail{padding-left:0}
  }
  @media (pointer:coarse){
    #${MOUNT_ID} .ev-tg{min-width:44px;min-height:44px}
  }`;

  function ensureStyle() {
    if (document.getElementById("eventsStyle")) return;
    const s = document.createElement("style");
    s.id = "eventsStyle";
    s.textContent = CSS;
    document.head.appendChild(s);
  }

  function render() {
    const el = mount();
    if (!el) return;
    ensureStyle();
    if (!loaded) {
      if (failed) el.innerHTML = `<p class="empty ev-empty">Events are unavailable: the wire could not be loaded.</p>`;
      return;
    }
    if (!events.length) {
      el.innerHTML = `<p class="empty ev-empty">No events in the current wire.</p>`;
      return;
    }
    const w = watchlist();
    const rows = showAll ? events : events.slice(0, VISIBLE);
    const foot = [];
    if (degraded) foot.push("Showing latest reports.");
    const toggle = events.length > VISIBLE ? `<button type="button" data-ev-more>${showAll ? "Show fewer" : "Show " + (events.length - VISIBLE) + " more"}</button>` : "";
    const html = `<ul class="ev-list" aria-label="Top events">${rows.map((ev) => rowHtml(ev, w)).join("")}</ul>` +
      `<div class="ev-foot"><span>${esc(foot.join(" \u00b7 "))}</span>${toggle}</div>`;
    if (window.MenaTerminalFlow) window.MenaTerminalFlow.updateList(el, html);
    else el.innerHTML = html;
    el.dataset.events = String(events.length);
  }

  function ingest(feed) {
    if (!feed || typeof feed !== "object") return;
    const r = rowsFrom(feed);
    wire = feed; theatreRows.clear();
    events = r.rows;
    degraded = r.degraded;
    asOf = feed.latestPublishedAt || feed.updated || feed.checkedAt || "";
    loaded = true;
    failed = false;
    render();
    document.dispatchEvent(new Event("mena:events-updated"));
  }

  const THEATRE_ROWS = 3;
  /* The highest-ranked events of one theatre, from the whole wire. The list above keeps MAX_ROWS for all theatres
     together, so a quieter theatre can be missing from it while the wire does hold reports. */
  let wire = null;
  const theatreRows = new Map();
  function inTheatre(id) {
    if (theatreRows.has(id)) return theatreRows.get(id);
    const here = row => !row.offTheatre && (row.origin === id || row.theatre === id);
    const of = list => (Array.isArray(list) ? list : []).filter(here);
    // Without events the rows are built from single reports, again from this theatre's own.
    const own = degraded ? { ...wire, items: of(wire?.items) } : { ...wire, events: of(wire?.events) };
    const rows = degraded || own.events.length ? distinctRows(rowsFrom(own).rows, THEATRE_ROWS, { incidents: true }) : [];
    theatreRows.set(id, rows);
    return rows;
  }

  async function load() {
    const get = window.menaSiteJson
      ? () => window.menaSiteJson("data/feed.json", { maxAgeMs: 90000 })
      : () => fetch("data/feed.json", { cache: "no-cache" }).then((r) => { if (!r.ok) throw new Error(String(r.status)); return r.json(); });
    try { const feed = await get(); if (!feed || typeof feed !== "object") throw new Error("feed unavailable"); ingest(feed); }
    catch {
      if (!loaded && !failed) {
        failed = true;
        render();
        document.dispatchEvent(new Event("mena:events-updated"));
      }
    }
  }

  function onClick(e) {
    const el = mount();
    if (!el || !el.contains(e.target)) return;
    if (e.target.closest("[data-ev-more]")) {
      showAll = !showAll;
      render();
      el.querySelector("[data-ev-more]")?.focus({preventScroll:true});
      return;
    }
    const tg = e.target.closest(".ev-tg");
    if (!tg) return;
    const li = tg.closest(".ev");
    const key = li?.dataset.key || "";
    expandedKey = expandedKey === key ? "" : key;
    render();
    el.querySelector(`.ev[data-key="${CSS_escape(key)}"] .ev-tg`)?.focus({ preventScroll: true });
    if (expandedKey) {
      const ev = events.find((x) => x.key === expandedKey);
      if (ev) document.dispatchEvent(new CustomEvent("mena:event-select", { detail: { event: ev } }));
    }
  }
  const CSS_escape = (s) => (window.CSS && CSS.escape ? CSS.escape(s) : String(s).replace(/["\\]/g, "\\$&"));

  function start() {
    if (!mount()) return;
    ensureStyle();
    mount().addEventListener("click", onClick);
    document.addEventListener("mena:feed-updated", (e) => {
      const d = e.detail || {};
      // An empty snapshot from another source must not read as "no developments" when the ranked feed has failed or is
      // still on its way: load() says which.
      const hasRows = (Array.isArray(d.events) && d.events.length) || (Array.isArray(d.items) && d.items.length);
      if (!loaded && !hasRows) return;
      if (hasRows) lastWirePush = Date.now();
      if (Array.isArray(d.events) || Array.isArray(d.items)) ingest({ events: d.events, items: d.items, updated: d.updated, latestPublishedAt: d.latestPublishedAt });
      else load();
    });
    document.addEventListener("mena:watchlist", render);
    document.addEventListener("visibilitychange", () => { if (!document.hidden) { render(); } });
    load();
    // Fall back to polling when the workspace stops sending feed updates.
    setInterval(() => {
      if (!document.hidden && Date.now() - lastWirePush >= REFRESH_MS) load();
    }, REFRESH_MS);
  }

  window.MenaEvents = { render, rowsFrom, todayRows, currentDevelopment, balanceLeads, today: limit => todayRows(wire, limit), main: mainRows, pinned, alike, distinctRows, sameIncident, relatedGroups, gulfFirst, freshLead, coverageHref, leadReport, leadUrl,
    latest: () => events.slice(), inTheatre: id => inTheatre(id).slice(), ready: () => loaded || failed, failed: () => failed, version: 1 };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start, { once: true });
  else start();
})();
