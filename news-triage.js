/* News triage storage: which stories you have read or saved, with no DOM so node can test it.
   Read (menaRead): up to 2000 hashed keys. A key is the story's eventId when it has one, else the report URL, passed through a
   53-bit hash so the list stays small however long the URLs are. Entries written by older versions (plain URLs, up to 400)
   are hashed on load, so nothing already read is forgotten. A story is read if either its eventId or its report URL is known.
   Saved (menaSaved): the story's eventId, else the report URL (up to 200). Old URL entries are rewritten to eventIds by
   migrate() as soon as the wire shows which story they belong to; until then they still match by URL.
   Both stores take {load, save, idOf}: load() returns the stored array, save(array) writes it, idOf(report) the eventId. */
(function (root, factory) {
  const api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  else root.MenaNewsTriage = api;
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";

  const READ_CAP = 2000;
  const SAVED_CAP = 200;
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

  function createRead({ load, save, idOf = () => "", cap = READ_CAP } = {}) {
    let order = null; // oldest first
    let set = null;
    const ensure = () => {
      if (order) return;
      const seen = new Set();
      order = [];
      for (const raw of strings(load())) {
        const key = raw.startsWith(HASHED) ? raw : hash(raw);
        if (!seen.has(key)) { seen.add(key); order.push(key); }
      }
      order = order.slice(-cap);
      set = new Set(order);
    };
    const keysOf = x => {
      const id = idOf(x);
      return [id && hash(id), hash(itemKey(x))].filter(Boolean);
    };
    const persist = () => { order = order.slice(-cap); set = new Set(order); save(order); };
    const has = x => { ensure(); return !!x && keysOf(x).some(k => set.has(k)); };
    function add(items) {
      ensure();
      let changed = false;
      for (const x of [].concat(items)) {
        if (!x || !itemKey(x) || keysOf(x).some(k => set.has(k))) continue;
        const key = hash(idOf(x) || itemKey(x));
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
    return { has, add, remove, size: () => (ensure(), order.length), keys: () => (ensure(), order.slice()) };
  }

  function createSaved({ load, save, idOf = () => "", cap = SAVED_CAP } = {}) {
    let order = null;
    const ensure = () => { if (!order) order = [...new Set(strings(load()))].slice(-cap); };
    const keysOf = x => [idOf(x), x && x.url].filter(Boolean);
    const has = x => { ensure(); return !!x && keysOf(x).some(k => order.includes(k)); };
    function toggle(x) {
      ensure();
      if (!x || !itemKey(x)) return false;
      if (has(x)) {
        const drop = new Set(keysOf(x));
        order = order.filter(k => !drop.has(k));
        save(order);
        return false;
      }
      order.push(idOf(x) || itemKey(x));
      order = order.slice(-cap);
      save(order);
      return true;
    }
    /* Rewrite URL entries to eventIds where the wire now says which story they are. rows: reports. Returns true when changed. */
    function migrate(rows) {
      ensure();
      const byUrl = new Map();
      for (const x of rows || []) { const id = idOf(x); if (id && x.url) byUrl.set(x.url, id); }
      let changed = false;
      const next = [];
      for (const key of order) {
        const id = byUrl.get(key);
        const out = id || key;
        if (id) changed = true;
        if (!next.includes(out)) next.push(out);
      }
      if (changed) { order = next; save(order); }
      return changed;
    }
    return { has, toggle, migrate, size: () => (ensure(), order.length), keys: () => (ensure(), order.slice()) };
  }

  return { hash, itemKey, createRead, createSaved, READ_CAP, SAVED_CAP };
});
