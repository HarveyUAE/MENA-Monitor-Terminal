/* News triage storage: which stories you have read or saved, with no DOM so node can test it.
   Read (menaRead): up to 2000 hashed keys. A key is the story's eventId when it has one, else the report URL, passed through a
   53-bit hash so the list stays small however long the URLs are. Entries written by older versions (plain URLs, up to 400)
   are hashed on load, so nothing already read is forgotten. A story is read if either its eventId or its report URL is known.
   Saved (menaSaved): the story's eventId, else the report URL (up to 500), with a copy of each story in menaSavedCopies.
   Both stores take {load, save, idOf}: load() returns the stored array, save(array) writes it, idOf(report) the eventId. */
(function (root, factory) {
  const api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  else root.MenaNewsTriage = api;
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";

  const READ_CAP = 2000;
  const SAVED_CAP = 500;
  const COPY_REPORTS = 8; // reports kept per saved story: its lead, then the newest
  const COPY_FIELDS = ["title", "source", "url", "t", "theatre", "tag", "label", "grade", "severity", "storySeverity", "countries", "reportingOrigin"];
  const HASHED = "~";

  /* cyrb53: a small, fast, well-spread 53-bit string hash. Not for security; it only keeps stored keys short. */
  function hash(text) {
    let h1 = 0xdeadbeef, h2 = 0x41c6ce57;
    const s = String(text);
    for (let i = 0; i < s.length; i++) {
      const c = s.charCodeAt(i);
      h1 = Math.imul(h1 ^ c, 2654435761);
      h2 = Math.imul(h2 ^ c, 1597334677);
    }
    h1 = Math.imul(h1 ^ (h1 >>> 16), 2246822507) ^ Math.imul(h2 ^ (h2 >>> 13), 3266489909);
    h2 = Math.imul(h2 ^ (h2 >>> 16), 2246822507) ^ Math.imul(h1 ^ (h1 >>> 13), 3266489909);
    return HASHED + (4294967296 * (2097151 & h2) + (h1 >>> 0)).toString(36);
  }
  const itemKey = x => (x && (x.url || ((x.t || "") + "|" + (x.title || "")))) || "";
  const strings = list => (Array.isArray(list) ? list : []).filter(v => typeof v === "string" && v);

  function createRead({ load, save, idOf = () => "", eventOf = () => null, edition = () => 0, cap = READ_CAP } = {}) {
    let order = null; // oldest first
    let set = null;
    // Store the edition actually read alongside its hashed event key. Legacy
    // entries have no baseline and must not reopen on the upgrade alone.
    const seenAt = new Map();
    const ensure = () => {
      if (order) return;
      const seen = new Set();
      order = [];
      for (const raw of strings(load())) {
        const [key, stamp] = raw.startsWith(HASHED) ? raw.split(":") : [hash(raw)];
        if (/^[0-9]{1,15}$/.test(stamp)) seenAt.set(key, Number(stamp));
        if (!seen.has(key)) { seen.add(key); order.push(key); }
      }
      order = order.slice(-cap);
      set = new Set(order);
    };
    const keysOf = x => {
      const id = idOf(x);
      return [id && hash(id), hash(itemKey(x))].filter(Boolean);
    };
    function persist() {
      order = order.slice(-cap);
      set = new Set(order);
      for (const key of seenAt.keys()) if (!set.has(key)) seenAt.delete(key);
      save(order.map(k => seenAt.has(k) ? k + ":" + seenAt.get(k) : k));
    }
    function changes(event) {
      ensure();
      if (!event?.eventId || !Array.isArray(event.changeLog)) return [];
      const key = hash(event.eventId), at = seenAt.get(key);
      if (!set.has(key) || !at) return [];
      return event.changeLog.filter(c => c?.sourceId && Date.parse(c.at) > at);
    }
    const has = x => {
      ensure();
      return !!x && keysOf(x).some(k => set.has(k)) && !changes(eventOf(x)).length;
    };
    function add(items, observed = edition()) {
      ensure();
      let changed = false;
      for (const x of [].concat(items)) {
        if (!x || !itemKey(x)) continue;
        const id = idOf(x), key = hash(id || itemKey(x));
        const newer = id && Number.isFinite(observed) && observed > (seenAt.get(key) || 0);
        if (!newer && keysOf(x).some(k => set.has(k))) continue;
        if (newer) seenAt.set(key, observed);
        if (set.has(key)) order.splice(order.indexOf(key), 1);
        order.push(key); set.add(key); changed = true;
      }
      if (changed) persist();
      return changed;
    }
    function remove(items) {
      ensure();
      const drop = new Set([].concat(items).flatMap(x => (x ? keysOf(x) : [])));
      const next = order.filter(k => !drop.has(k));
      if (next.length === order.length) return false;
      order = next; persist();
      return true;
    }
    return { has, add, remove, changes, size: () => (ensure(), order.length), keys: () => (ensure(), order.slice()) };
  }

  /* Saved stories. keys (menaSaved): the story's eventId, else its report URL, oldest first.
     copies (menaSavedCopies): {key: {at, items, total, summary}}, so a story outlives the wire. A copy holds each report's
     headline, publisher, link, time and filter fields, and the publisher's own summary. Assessments, reviewed updates and
     AI notes are left out: they can be corrected later, and a copy would not hear of it. */
  function createSaved({ load, save, loadCopies = () => ({}), saveCopies = () => true, idOf = () => "", cap = SAVED_CAP } = {}) {
    let order = null, copies = null, live = new Set(), stored = true;
    const dropped = new Map(); // copies removed in this visit, so Undo and a second press of Save still have them
    const ensure = () => {
      if (order) return;
      order = [...new Set(strings(load()))].slice(-cap);
      copies = new Map(Object.entries(loadCopies() || {}).flatMap(([key, copy]) => {
        const items = (Array.isArray(copy?.items) ? copy.items : []).filter(x => x && typeof x.title === "string" && typeof x.url === "string");
        return order.includes(key) && items.length ? [[key, { ...copy, items }]] : [];
      }));
    };
    const persist = () => {
      for (const key of [...copies.keys()]) if (!order.includes(key)) copies.delete(key);
      save(order);
      stored = saveCopies(Object.fromEntries(copies)) !== false;
    };
    const keysOf = x => x.savedKey ? [x.savedKey] : [idOf(x), x.url].filter(Boolean);
    const has = x => { ensure(); return !!x && keysOf(x).some(k => order.includes(k)); };

    function copyOf(story, id, at, before) {
      const rows = [story.lead, ...story.items.filter(x => x !== story.lead).sort((a, b) => Date.parse(b.t) - Date.parse(a.t))].filter(x => x && x.url);
      if (!rows.length) return null;
      const items = rows.slice(0, COPY_REPORTS).map(x => {
        const row = Object.fromEntries(COPY_FIELDS.filter(k => x[k] != null && x[k] !== "").map(k => [k, x[k]]));
        return id ? { ...row, eventId: id } : row;
      });
      const s = story.summary;
      const previous = before?.summary, original = rows.find(row=>row.url===previous?.url);
      const unchanged = before?.items[0].url===items[0].url && original &&
        !original.correction && !original.updateRemovedAt && before.items.some(row=>row.url===original.url && row.title===original.title);
      const summary = s ? { text: s.text, publisher: s.publisher, url: s.url, ...(s.t ? { t: s.t } : {}) }
        : unchanged ? previous : null;
      return { ...(at ? { at } : {}), total: rows.length, items, ...(summary ? { summary } : {}) };
    }

    /* story: {lead, items, summary}, the cluster x belongs to. Returns true when x is now saved. */
    function toggle(x, story, now = Date.now()) {
      ensure();
      if (!x || !itemKey(x)) return false;
      if (has(x)) { take(x); return false; }
      const again = keysOf(x).map(k => dropped.get(k)).find(Boolean);
      if (again && !story) { putBack(again); return true; }
      const id = idOf(x), key = id || itemKey(x), copy = story && copyOf(story, id, now);
      order.push(key);
      if (copy) copies.set(key, copy);
      live.add(key);
      order = order.slice(-cap);
      persist();
      return true;
    }
    /* Remove x and return what putBack() needs to restore it, in place. */
    function take(x) {
      ensure();
      const gone = new Set(keysOf(x)), entry = order.flatMap((key, at) => gone.has(key) ? [{ key, at, copy: copies.get(key), live: live.has(key) }] : []);
      for (const row of entry) dropped.set(row.key, entry);
      order = order.filter(k => !gone.has(k));
      persist();
      return entry;
    }
    function putBack(entry) {
      ensure();
      for (const { key, at, copy, live: on } of entry) {
        if (!order.includes(key)) order.splice(at, 0, key);
        if (copy) copies.set(key, copy);
        if (on) live.add(key);
        dropped.delete(key);
      }
      persist();
    }

    /* Match saved stories to the wire: note which are on it, refresh their copies, and rewrite a key when the wire now
       files the story under another eventId. stories: clusters {lead, items}. resolve(key): the eventId an alias points to.
       write:false only matches, for a change another tab has already stored. */
    function sync(stories, { resolve = () => "", summaryOf = () => null, write = true } = {}) {
      ensure();
      live = new Set();
      if (!order.length) return false;
      const byId = new Map(), byUrl = new Map();
      for (const story of stories) {
        const id = idOf(story.lead);
        if (id && !byId.has(id)) byId.set(id, story);
        for (const x of story.items) if (x.url && !byUrl.has(x.url)) byUrl.set(x.url, story);
      }
      const before = JSON.stringify([order, [...copies]]), next = [], kept = new Map();
      for (const key of order) {
        const copy = copies.get(key), leadUrl = copy?.items[0].url;
        const sameLead = byUrl.get(leadUrl), alias = resolve(key);
        // Two places can share one eventId; the copy's own lead says which of them was saved.
        // A split follows the exact saved report even when the old ID
        // stayed on another child. A recycled URL alone cannot move a save.
        const exact = sameLead?.items.some(x=>x.url===leadUrl && x.title===copy.items[0].title);
        const story = (exact && sameLead) || byId.get(key) || (!copy && byUrl.get(key)) || (alias && byId.get(alias));
        const id = story ? idOf(story.lead) : "";
        // Without an eventId a story is matched by URL, so the key has to be one of its URLs.
        // Keep detached copies addressable even when the publisher reuses
        // the original URL. Local keys must never resolve against live reports.
        const detached = !story && sameLead && copy && !exact;
        const local = detached ? "copy-" + hash(leadUrl + "|" + copy.items[0].title).slice(1) : key;
        const now = !story ? local : id || (story.items.some(x => x.url === key) ? key : story.lead.url || key);
        if (story) live.add(now);
        if (next.includes(now)) continue;
        next.push(now);
        const fresh = story && copyOf({ ...story, summary: summaryOf(story) }, id, copy?.at, copy);
        if (fresh || copy) kept.set(now, fresh || copy);
      }
      if (!write) return false;
      order = next; copies = kept;
      if (JSON.stringify([order, [...copies]]) === before) return false;
      persist();
      return true;
    }
    /* Saved stories the wire no longer carries, and the keys of those saved before copies were kept. */
    const offWire = () => { ensure(); return order.filter(k => !live.has(k) && copies.has(k)).map(key => ({ key, copy: copies.get(key) })); };
    const lost = () => { ensure(); return order.filter(k => !live.has(k) && !copies.has(k)); };
    function forget(keys) { ensure(); order = order.filter(k => !keys.includes(k)); persist(); }
    /* A stored copy by key or by the URL of one of its reports, including one removed in this visit. */
    function find(ref, norm = url => url) {
      ensure();
      const all = [...copies, ...[...dropped.values()].flat().map(row => [row.key, row.copy])];
      const hit = all.find(([key, copy]) => copy && (key === ref || copy.items.some(x => norm(x.url) === norm(ref))));
      return hit ? { key: hit[0], copy: hit[1] } : null;
    }
    return { has, toggle, take, putBack, sync, offWire, lost, forget, find, stored: () => stored,
      reload: () => { order = null; }, size: () => (ensure(), order.length), keys: () => (ensure(), order.slice()) };
  }

  return { hash, itemKey, createRead, createSaved, READ_CAP, SAVED_CAP };
});
