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
  // rows: the reports on screen (feed items). lead: the report the reader opened, preferred when it has a summary.
  function forRows(rows, lead, data=doc) {
    if (!valid(data) || !Array.isArray(rows)) return null;
    const urls = new Set(rows.map(row => row?.url).filter(Boolean));
    if (lead?.url) urls.add(lead.url);
    const keys = [lead?.eventKey, ...rows.map(row => row?.eventKey)].filter(Boolean);
    for (const key of new Set(keys)) {
      const story = data.stories[key];
      if (usable(story) && urls.has(story.url)) return story;
    }
    // Live rows may not carry an event key yet: match on the report itself.
    for (const story of Object.values(data.stories)) {
      if (usable(story) && urls.has(story.url)) return story;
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
