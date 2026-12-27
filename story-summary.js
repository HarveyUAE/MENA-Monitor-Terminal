// One attributed summary per story, from data/news.json (the story index, via news-index.js) and otherwise from
// data/summaries.json (both written by the headline job; scripts/story_summaries.py chooses the text).
// The text is the publisher's own description of its report: from its feed, or from its article page.
// A summary is shown only when the report it came from is one of the reports on screen. The collector marks a report that only
// reacts to the story's headline, or tells another part of it (claimRole): its text never stands under another report's headline.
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
  // The index already applied the precedence reviewed > publisher > article > preview. A reviewed claim is shown by the
  // card's own update line, so only the other kinds fill the summary slot.
  function fromIndex() {
    const index = window.MenaNewsIndex && window.MenaNewsIndex.summaryDoc && window.MenaNewsIndex.summaryDoc();
    if (!index) return null;
    const stories = Object.fromEntries(Object.entries(index.stories).filter(([, story]) => story.kind !== "reviewed"));
    return {...index, stories};
  }
  function read() {
    const first = window.MenaNewsIndex && window.MenaNewsIndex.load ? Promise.resolve(window.MenaNewsIndex.load()).catch(() => null) : Promise.resolve(null);
    return first.then(() => fromIndex() || fetch("data/summaries.json", {cache:"no-cache"})
      .then(response => response.ok ? response.json() : null));
  }
  function load(force=false) {
    if (pending && !force && Date.now()-loadedAt<3*60e3) return pending;
    loadedAt = Date.now();
    pending = read()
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
  // Some feeds remove an opening bracket and leave the live-blog invitation attached
  // to otherwise useful reporting. Only cut at an explicit closing delimiter.
  function publisherText(value) {
    if (typeof value !== "string") return "";
    const text=value.trim();
    if (/\bSubmitted by MEE staff on\b/i.test(text)) return "";
    if (!/^(?:\[\s*)?(?:editor['’]s\s+note\s*:\s*)?follow\b[^.!?]{0,90}\blive[ -]?blog\b/i.test(text)) return text;
    const end=text.indexOf("]");
    const body=end>=0 && end<220 ? text.slice(end+1).trim() : "";
    return body.length>=40 ? body : "";
  }
  function cleanStory(story) {
    if (!story || story.kind==="reviewed") return story;
    const text=publisherText(story.text);
    return !text ? null : text===story.text ? story : {...story,text};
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
    const aligned = (title, text, reportTitle=title) =>
      window.MenaWireClusters?.summaryMatches(title, text, reportTitle) ?? true;
    const matches = (story,row) => story?.url===row.url && usable(story) &&
      (story.sourceVersion ? story.sourceVersion===row.sourceVersion : !row.correction && !row.updateRemovedAt) &&
      (!story.title || !row.title || headline(story.title)===headline(row.title)) &&
      aligned(row.title,story.text) && aligned(lead?.title,story.text,row.title || "");
    const shares = row => row.url===lead?.url || !lead?.claimRole && !row.claimRole;
    // Prefer the selected report even when another outlet supplied the event summary.
    const preferred = [...keys].map(key=>cleanStory(data.stories[key]));
    if (lead?.url) {
      const direct=preferred.find(story=>matches(story,lead)) ||
        byUrl(data,lead.url).map(cleanStory).find(story=>matches(story,lead));
      if(direct)return direct;
    }
    // The event's own summary was checked against the event's headline, so it fits only a report that carries that headline's claim.
    const included=story=>reports.some(row=>shares(row) && matches(story,row));
    const eventMatch=lead?.claimRole ? null : preferred.find(included);
    if(eventMatch)return eventMatch;
    for(const row of reports.filter(shares)){
      const match=byUrl(data,row.url).map(cleanStory).find(story=>matches(story,row));
      if(match)return match;
    }
    return null;
  }
  const peek = () => doc;
  window.MenaStorySummary = {load, forRows, peek, publisherText, cleanStory};
  // A refreshed wire may bring new summaries; the first feed update at start-up reuses the load already under way.
  document.addEventListener("mena:feed-updated", () => load(Date.now()-loadedAt > 60e3));
  // Start early so the news cards have their summaries when the News view first draws.
  load();
})();
