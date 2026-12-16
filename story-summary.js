// One attributed summary per story, from data/summaries.json (written by scripts/story_summaries.py).
// The text is the publisher's own description of its report: from its feed, or from its article page.
// A summary is shown only when the report it came from is one of the reports on screen.
(() => {
  "use strict";
  let pending = null, loadedAt = 0, doc = null;
  const https = value => {
    try {
      const url = new URL(value);
      return url.protocol==="https:" && !url.username && !url.password ? url.href : "";
    } catch { return ""; }
  };
  const valid = data => data && data.version===1 && data.stories && typeof data.stories==="object" ? data : null;
  function load(force=false) {
    if (pending && !force && Date.now()-loadedAt<3*60e3) return pending;
    loadedAt = Date.now();
    pending = fetch("data/summaries.json", {cache:"no-cache"})
      .then(response => response.ok ? response.json() : null)
      .then(data => {
        const next = valid(data) || doc, changed = next !== doc && next?.updated !== doc?.updated;
        doc = next;
        // Lists that show summaries (the news cards) redraw once when new summaries arrive.
        if (changed) document.dispatchEvent(new Event("mena:summaries"));
        return doc;
      })
      .catch(() => doc);
    return pending;
  }
  const usable = story => story && typeof story.text==="string" && story.text.trim().length>=40 &&
    story.text.length<=600 && https(story.url) && typeof story.publisher==="string";
  // Each refresh replaces the snapshot. Index it once for all visible cards.
  const indexes=new WeakMap();
  function byUrl(data,url){
    if(!indexes.has(data)){
      const index=new Map();
      for(const story of Object.values(data.stories)){
        if(!story?.url)continue;
        if(!index.has(story.url))index.set(story.url,[]);
        index.get(story.url).push(story);
      }
      indexes.set(data,index);
    }
    return indexes.get(data).get(url)||[];
  }
  // rows: the reports on screen (feed items). lead: the report the reader opened, preferred when it has a summary.
  function forRows(rows, lead, data=doc) {
    if (!valid(data) || !Array.isArray(rows)) return null;
    const reports = [lead, ...rows].filter(row=>row?.url);
    const keys = new Set(reports.map(row=>row.eventKey).filter(Boolean));
    const headline = value => String(value||"").trim().toLowerCase().replace(/\s+/g," ");
    const matches = (story,row) => story?.url===row.url && usable(story) &&
      (!story.title || !row.title || headline(story.title)===headline(row.title)) &&
      !/^follow\b[^.!?]{0,90}\blive[ -]?blog\b/i.test(story.text.trim());
    // Prefer the selected report even when another outlet supplied the event summary.
    const preferred = [...keys].map(key=>data.stories[key]);
    if (lead?.url) {
      const direct=preferred.find(story=>matches(story,lead)) ||
        byUrl(data,lead.url).find(story=>matches(story,lead));
      if(direct)return direct;
    }
    const included=story=>reports.some(row=>matches(story,row));
    const eventMatch=preferred.find(included);
    if(eventMatch)return eventMatch;
    for(const row of reports){
      const match=byUrl(data,row.url).find(story=>matches(story,row));
      if(match)return match;
    }
    return null;
  }
  const peek = () => doc;
  window.MenaStorySummary = {load, forRows, peek};
  // A refreshed wire may bring new summaries; the first feed update at start-up reuses the load already under way.
  document.addEventListener("mena:feed-updated", () => load(Date.now()-loadedAt > 60e3));
  // Start early so the news cards have their summaries when the News view first draws.
  load();
})();

// AI story cards (data/ai-stories.json, version 3): what happened / why it matters / what to watch, cited.
// One reader for the Quick read pane and the Full coverage page, plus the one report counter both use.
(() => {
  "use strict";
  let doc = null;
  const esc = value => String(value ?? "").replace(/[&<>"']/g, ch => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"})[ch]);
  const https = value => {
    try {
      const url = new URL(value);
      return url.protocol==="https:" && !url.username && !url.password ? url.href : "";
    } catch { return ""; }
  };
  const FIELDS = [["what","What happened"],["why","Why it matters"],["watch","What to watch"]];
  const set = data => {
    if (data && data.version===3 && data.entries && typeof data.entries==="object" &&
        (!doc || Date.parse(data.generatedAt)>=Date.parse(doc.generatedAt) || !Number.isFinite(Date.parse(doc.generatedAt)))) doc = data;
    return doc;
  };
  const usable = entry => entry && typeof entry==="object" && Array.isArray(entry.sources) &&
    FIELDS.every(([key]) => typeof entry[key]?.text==="string" && entry[key].text.trim() && Array.isArray(entry[key].refs));
  // The site feed (for held-story and evidence checks) is supplied by the page; without it only the age check applies.
  let feedOf = () => null;
  const AI_MAX_AGE = 12 * 36e5;
  const sameUrl = (a, b) => String(a || "").replace(/[?#].*$/, "").replace(/\/+$/, "").toLowerCase() === String(b || "").replace(/[?#].*$/, "").replace(/\/+$/, "").toLowerCase();
  // A card is current only if it is under 12 hours old, cites only reports still in the feed event, and matches the event's evidence version.
  const current = (entry, keys) => {
    const made = Date.parse(entry.generatedAt || doc?.generatedAt);
    if (Number.isFinite(made) && Date.now() - made > AI_MAX_AGE) return false;
    const feed = feedOf();
    const events = Array.isArray(feed?.events) ? feed.events : [];
    if (!events.length || !Array.isArray(feed?.items)) return true;
    const event = events.find(row => keys.some(key => key && (row.key === key || row.eventId === key || (Array.isArray(row.aliases) && row.aliases.includes(key)))));
    if (!event) return false;
    if (event.evidenceVersion && entry.evidenceVersion && event.evidenceVersion !== entry.evidenceVersion) return false;
    if (event.evidenceVersion && !entry.evidenceVersion) return false;
    const urls = feed.items.filter(row => row.eventKey === event.key || (event.eventId && row.eventId === event.eventId)).map(row => row.url);
    return entry.sources.every(source => urls.some(url => sameUrl(url, source.url)));
  };
  // keys: any identifiers of the story (event key, event id); the first with a usable, current card wins.
  const forKey = (...keys) => {
    const list = keys.flat();
    for (const key of list) {
      const entry = key && doc?.entries?.[key];
      if (usable(entry) && current(entry, list)) return entry;
    }
    return null;
  };
  const publisherName = value => String(value || "").replace(/\s*\(via Google News\)\s*$/i, "");
  function block(entry, {heading="AI brief"}={}) {
    if (!usable(entry)) return "";
    const byId = new Map(entry.sources.filter(row => row && https(row.url)).map(row => [row.id, row]));
    const order = [];
    const cites = refs => [...new Set(refs)].filter(id => byId.has(id)).map(id => {
      if (!order.includes(id)) order.push(id);
      const row = byId.get(id), n = order.indexOf(id) + 1;
      return `<sup><a href="${esc(https(row.url))}" target="_blank" rel="noopener" aria-label="${esc("Source "+n+": "+publisherName(row.publisher))}" title="${esc(publisherName(row.publisher))}">${n}</a></sup>`;
    }).join("");
    const lines = FIELDS.map(([key,label]) =>
      `<p><strong class="ai-story-label">${label}</strong> ${esc(entry[key].text)}${cites(entry[key].refs)}</p>`).join("");
    const when = Number.isFinite(Date.parse(entry.generatedAt)) ? ` <time datetime="${esc(entry.generatedAt)}">${esc(new Date(entry.generatedAt).toISOString().slice(0,10))}</time>` : "";
    return `<section class="ai-story" aria-label="${esc(heading)}"><h3 class="ai-story-head">${esc(heading)}<span class="mute"> · AI-assisted${when}</span></h3>${lines}</section>`;
  }
  // The shared report count: distinct report URLs that are not primary records, and their distinct outlets.
  const urlKey = value => String(value || "").replace(/[?#].*$/, "").replace(/\/+$/, "").toLowerCase();
  function reportCount(rows) {
    const urls = new Set(), outlets = new Set();
    for (const row of Array.isArray(rows) ? rows : []) {
      if (!row || row.label==="official" || row.kind==="official") continue;
      const key = urlKey(row.url) || row.title;
      if (!key || urls.has(key)) continue;
      urls.add(key);
      const outlet = publisherName(row.source || row.publisher);
      if (outlet) outlets.add(outlet);
    }
    return {reports: urls.size, outlets: outlets.size};
  }
  const countText = ({reports, outlets}) => reports ? `${reports} ${reports===1?"report":"reports"}${outlets>1?` from ${outlets} outlets`:""}` : "";
  window.MenaAiStory = {set, forKey, setFeed: fn => { feedOf = typeof fn === "function" ? fn : () => null; }, block, reportCount, countText, peek: () => doc};
})();
