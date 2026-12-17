/* Saved News searches: the pure rules, so node can test them. A saved search is {name, query, alert}. `query` is the
   URL-backed News filter (what follows "?" in "#wires?theatre=hormuz&topic=Energy&q=tanker"), so opening it reproduces the
   list. following.js stores the searches in menaWatchlist.v1 beside the other rules; with alert on, a story that matches the
   search's theatre, country, topic, source type and text is a watchlist hit wherever the other rules show hits.
   NS is MenaNewsState (parseNewsRoute, serialiseNewsRoute, defaultState). */
(function (root, factory) {
  const api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  else root.MenaSavedSearches = api;
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";

  const MAX = 20;
  const NAME_MAX = 40;
  const QUERY = /^[A-Za-z0-9_%=&.,~+*!()'-]{0,400}$/;
  const tidyName = v => String(v == null ? "" : v).replace(/\s+/g, " ").trim().slice(0, NAME_MAX);
  const same = (a, b) => String(a).toLowerCase() === String(b).toLowerCase();

  /* Stored rows to valid rows: names trimmed and unique, queries safe, at most MAX. */
  function clean(list) {
    const out = [];
    for (const row of Array.isArray(list) ? list : []) {
      const name = tidyName(row && row.name), query = String((row && row.query) == null ? "" : row.query).replace(/^[#?]/, "");
      if (!name || !QUERY.test(query) || out.some(x => same(x.name, name))) continue;
      out.push({ name, query, alert: !!row && row.alert === true });
      if (out.length >= MAX) break;
    }
    return out;
  }

  /* The News filter as a query string. Mode and story are not part of a search. */
  function queryOf(NS, state) {
    const hash = NS.serialiseNewsRoute({ ...state, triage: state.triage === "saved" ? "signal" : state.triage });
    const cut = hash.indexOf("?");
    return cut < 0 ? "" : hash.slice(cut + 1);
  }
  const hrefOf = row => "#wires" + (row.query ? "?" + row.query : "");

  /* True when the filter has anything to say about content (a bare triage or evidence switch is not an alert). */
  const hasContentFilter = f => f.theatre !== "all" || f.country !== "all" || f.tag !== "All" || f.label !== "all" || !!f.q.trim();

  /* A readable default name from the filter: "Hormuz, Energy, 'tanker'". names: {theatre(id), country(iso), topic(tag)} optional. */
  function suggestName(state, names = {}) {
    const parts = [];
    if (state.theatre !== "all") parts.push((names.theatre && names.theatre(state.theatre)) || state.theatre);
    if (state.country !== "all") parts.push((names.country && names.country(state.country)) || state.country);
    if (state.tag !== "All") parts.push((names.topic && names.topic(state.tag)) || state.tag);
    if (state.label !== "all") parts.push(state.label + " sources");
    if (state.q.trim()) parts.push("\u201c" + state.q.trim() + "\u201d");
    if (state.triage === "unread") parts.push("unread");
    return tidyName(parts.join(", ")) || "My search";
  }

  /* Rows with alert on, compiled to rules. Searches with no content filter never alert (they would match everything). */
  function compile(NS, rows) {
    const rules = [];
    for (const row of rows) {
      if (!row.alert) continue;
      const parsed = NS.parseNewsRoute("#wires" + (row.query ? "?" + row.query : ""));
      if (!parsed || !hasContentFilter(parsed.state)) continue;
      rules.push({ name: row.name, f: parsed.state, q: parsed.state.q.trim().toLowerCase() });
    }
    return rules;
  }
  const topicOfTag = tag => (tag === "Diplomacy" ? "Politics" : tag);

  /* One story against a compiled rule. meta: {theatre, countries:[ISO], topic or tag, label}; text: title and summary. */
  function hit(rule, text, meta = {}) {
    const f = rule.f;
    if (f.theatre !== "all" && meta.theatre !== f.theatre) return false;
    if (f.country !== "all" && !(Array.isArray(meta.countries) && meta.countries.includes(f.country))) return false;
    if (f.tag !== "All" && topicOfTag(meta.topic || meta.tag) !== f.tag) return false;
    if (f.label !== "all" && (meta.label || "") !== f.label) return false;
    if (f.hideAgg && (meta.label || "") === "aggregator") return false;
    if (rule.q && !String(text || "").toLowerCase().includes(rule.q)) return false;
    return true;
  }

  return { MAX, NAME_MAX, QUERY, clean, queryOf, hrefOf, hasContentFilter, suggestName, compile, hit, same, tidyName };
});
