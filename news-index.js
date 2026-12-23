/* The slim story index (data/news.json, written by scripts/news_index.py) as the News tab reads it.
 *
 * news.json holds the listed events with their impact block, milestone timeline, evidence label, one summary and
 * primary records, and the reports they cite. feed.json stays the full wire (Status, Method, Today). When news.json is
 * missing or older than the first publish of this format, every accessor returns what feed.json already carries, so the
 * page works unchanged.
 * Outputs: window.MenaNewsIndex = {load, peek, decorate, summaryDoc}; fires "mena:news-index" when a new index arrives.
 * Also exported for Node tests. */
(function (root) {
  "use strict";
  let doc = null, pending = null, lookup = new Map(), decorated = new WeakMap();

  const valid = (data) => (data && data.version === 1 && Array.isArray(data.events) && Array.isArray(data.items) ? data : null);

  /* A timeline entry points at its report by position (i); give it back as a full row. */
  function resolveTimeline(event, data) {
    return (event.timeline || []).map((entry) => {
      const row = Number.isInteger(entry.i) ? data.items[entry.i] : null;
      const out = { ...entry };
      delete out.i;
      if (row) Object.assign(out, { t: entry.t ?? row.t, source: row.source, title: row.title, url: row.url, grade: row.grade || "C3" });
      return out;
    });
  }

  function adopt(data) {
    const next = valid(data);
    if (!next) return doc;
    const changed = !doc || next.generatedAt !== doc.generatedAt;
    doc = next;
    if (changed) {
      lookup = new Map(next.events.map((event) => [event.key, event]));
      decorated = new WeakMap();
      if (typeof document !== "undefined") document.dispatchEvent(new Event("mena:news-index"));
    }
    return doc;
  }

  function load() {
    if (pending) return pending;
    const read = root && root.menaSiteJson ? root.menaSiteJson("data/news.json", { maxAgeMs: 15e3 }) : Promise.resolve(null);
    pending = Promise.resolve(read).then(adopt, () => doc).finally(() => { pending = null; });
    return pending;
  }

  /* A feed.json event with whatever the index adds: impact, summary, primary records, Arabic count, evidence label and the
     milestone timeline. Fields the feed event already has win, so a newer feed.json is never overwritten by an older index. */
  function decorate(feedEvent) {
    if (!feedEvent || !doc) return feedEvent;
    const hit = decorated.get(feedEvent);
    if (hit) return hit;
    const news = lookup.get(feedEvent.key);
    // A recycled cluster key alone cannot bind a cached index to a newer story.
    if (!news || (news.title && news.title !== feedEvent.title) ||
        (news.last && news.last !== feedEvent.last) || (news.eventId && news.eventId !== feedEvent.eventId)) return feedEvent;
    const out = { ...feedEvent };
    for (const key of ["impact", "summary", "primaryRecords", "arabicCount", "regionalLinks",
      "severity", "theatre", "tag", "phase", "exposure", "score"]) if (out[key] == null && news[key] != null) out[key] = news[key];
    if (news.evidence && news.evidence.label && !(feedEvent.evidence && feedEvent.evidence.label)) out.evidence = { ...feedEvent.evidence, label: news.evidence.label };
    if (!(feedEvent.timeline || []).some((entry) => entry.kind) && news.timeline && news.timeline.length) out.timeline = resolveTimeline(news, doc);
    decorated.set(feedEvent, out);
    return out;
  }

  /* The shape story-summary.js reads (data/summaries.json): eventKey -> summary. */
  function summaryDoc() {
    if (!doc) return null;
    const stories = {};
    for (const event of doc.events) if (event.summary && event.summary.text) stories[event.key] = event.summary;
    return Object.keys(stories).length ? { version: 1, updated: doc.generatedAt, stories, pages: {}, fromNewsIndex: true } : null;
  }

  const api = { load, peek: () => doc, decorate, summaryDoc, adopt, resolveTimeline };
  if (typeof module === "object" && module.exports) module.exports = api;
  if (root) root.MenaNewsIndex = api;
})(typeof window !== "undefined" ? window : null);
