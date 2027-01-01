/* MENA Monitor change engine.
   Diffs the current desk, situation records, alert rules and wire against the stored baseline (menaSeen.v1)
   and renders a ranked change log into #todayChanges and watchlist hits into #todayWatchlist.
   "Mark all reviewed" stores the reviewed snapshot and advances the wire's separate visit timer.
   Emits mena:changes {count, items, reviewedAt, available}. Every mount is optional. */
(() => {
  "use strict";

  const SEEN_KEY = "menaSeen.v1";
  const VISIT_KEY = "menaLastVisit";
  const USER_ALERTS_KEY = "menaUserAlerts";
  const DIMS = ["political", "security", "macro", "fx", "energy", "credit"];
  const LADDER = ["open", "conditional", "restricted", "closed"];
  const REFRESH_MS = 5 * 60 * 1000;
  const STATE_NAMES = { AE: "UAE", SA: "Saudi Arabia", QA: "Qatar", KW: "Kuwait", BH: "Bahrain", OM: "Oman", YE: "Yemen" };
  const FIRST_VISIT_MS = 24 * 60 * 60 * 1000;
  const COLLAPSED_ROWS = 9, COLLAPSED_PHONE = 8;
  const MAX_WIRE_CHANGES = 5;
  const GCC = new Set(["AE", "SA", "QA", "KW", "OM", "BH"]);
  const collapsedRows = () => (window.matchMedia?.("(max-width: 839px)").matches ? COLLAPSED_PHONE : COLLAPSED_ROWS);

  const arr = v => (Array.isArray(v) ? v : []);
  const obj = v => (v && typeof v === "object" && !Array.isArray(v) ? v : {});
  const esc = v => String(v ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
  const MON = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"];
  const ts = v => {
    if (typeof v === "number") return v;
    const m = String(v ?? "").trim().match(/^(\d{1,2})\s+([A-Za-z]{3})[a-z]*\.?\s+(\d{4})$/);
    if (m && MON.includes(m[2].toLowerCase())) return Date.UTC(+m[3], MON.indexOf(m[2].toLowerCase()), +m[1]);
    return Date.parse(v) || 0;
  };
  const lsGet = key => { try { return JSON.parse(localStorage.getItem(key)); } catch { return null; } };
  const lsSet = (key, value) => { try { localStorage.setItem(key, JSON.stringify(value)); return true; } catch { return false; } };
  /* ICD 203 words of estimative probability, the same bands as index.html. A change of leader can occur within a band. */
  const WEP = [[95, "Almost certain"], [80, "Very likely"], [55, "Likely"], [45, "Roughly even chance"], [20, "Unlikely"], [5, "Very unlikely"], [1, "Almost no chance"]];
  const bandIdx = p => { const n = Math.max(1, Math.min(99, Number(p) || 0)); const i = WEP.findIndex(w => n >= w[0]); return i < 0 ? WEP.length - 1 : i; };
  const GRADE_R = { A: "completely reliable", B: "usually reliable", C: "fairly reliable", D: "not usually reliable", E: "unreliable", F: "reliability cannot be judged" };
  const gradeOf = v => (/^[A-F][1-6]$/.test(String(v || "").trim().toUpperCase()) ? String(v).trim().toUpperCase() : "");
  const gradeTitle = g => `Publisher grade ${g}: ${GRADE_R[g[0]]}. This report was not assessed separately.`;
  const dayFmt = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", timeZone: "Asia/Dubai" });
  const isoFmt = new Intl.DateTimeFormat("en-CA", { year: "numeric", month: "2-digit", day: "2-digit", timeZone: "Asia/Dubai" });
  const clockFmt = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", timeZone: "Asia/Dubai" });
  /* Data-supplied links: https only (or a same-origin relative path), no credentials. Anything else renders as no link. */
  const safeExt = u => {
    if (typeof u !== "string" || !u.trim()) return "";
    try {
      const x = new URL(u.trim(), location.href);
      if (x.username || x.password) return "";
      return x.protocol === "https:" || x.origin === location.origin ? x.href : "";
    } catch { return ""; }
  };
  const isExternalUrl = u => { try { return !!u && new URL(u).origin !== location.origin; } catch { return false; } };
  const dayText = v => (ts(v) ? dayFmt.format(ts(v)) : "");
  const clockText = v => (ts(v) ? clockFmt.format(ts(v)) + " Dubai" : "");
  const isoDay = v => { const t = ts(v); return t ? isoFmt.format(t) : ""; };
  const num = v => { const n = Number(v); return Number.isFinite(n) ? n : null; };
  const round1 = n => Math.round(n * 10) / 10;
  const fmtN = n => (Number.isInteger(n) ? String(n) : n.toFixed(1));
  const ago = at => {
    const m = Math.round((Date.now() - ts(at)) / 60000);
    if (!ts(at) || m < 0) return "";
    if (m < 60) return Math.max(1, m) + "m ago";
    if (m < 48 * 60) return Math.round(m / 60) + "h ago";
    return Math.round(m / 1440) + "d ago";
  };

  /* ---------- data access ---------- */
  const loadJson = (path, maxAgeMs) => {
    try {
      const p = typeof window.menaSiteJson === "function" ? window.menaSiteJson(path, { maxAgeMs })
        : fetch(path, { cache: "no-store" }).then(r => (r.ok ? r.json() : null));
      return Promise.resolve(p).catch(() => null);
    } catch { return Promise.resolve(null); }
  };
  const deskRows = (desk, name) => arr(obj(desk?.cols)[name]);
  const deskRow = (desk, name, id) => deskRows(desk, name).find(r => r?.[0] === id)?.[1];

  /* ---------- provenance ---------- */
  /* Visible "Automated · date" chips are retired; rows keep data-prov and the digest keeps plainProv(). */
  function chip() { return ""; }
  const plainProv = (kind, asOf) => (kind === "official" ? "Official record" : "Automated" + (isoDay(asOf) ? " · " + dayText(asOf) : ""));

  /* ---------- current state ---------- */
  // Market rules use the terminal's dated observations. Desk commentary may quote another instrument.
  let marketBreaches = [], pausedMarkets = [];
  function syncMarketAlerts(rules) {
    const next = rules.filter(a => a.observation && a.on);
    const paused = rules.filter(a => a.observation && a.v == null).map(a => a.id);
    if (JSON.stringify(next) === JSON.stringify(marketBreaches) && JSON.stringify(paused) === JSON.stringify(pausedMarkets)) return;
    pausedMarkets = paused;
    marketBreaches = next;
    if (!S.cur) return;
    S.cur.alerts = [...S.cur.alerts.filter(a => !a.observation), ...marketBreaches];
    rerender();
  }

  function buildCurrent(desk, situation, feed, alerts) {
    const cur = { scen: {}, scores: {}, theatres: {}, states: {}, choke: {}, regwire: [], records: [], wire: [], alerts: [], cal: [], meta: {}, desk: !!desk };
    cur.meta.deskAsOf = desk?.asOf || "";
    for (const [id, set] of deskRows(desk, "scenarios")) {
      const cases = {};
      const names = {};
      for (const c of arr(set?.cases)) {
        if (typeof c?.id !== "string" || !c.id.trim() || !Number.isFinite(c.prob) || c.prob < 0 || c.prob > 100) continue;
        cases[c.id] = c.prob;
        names[c.id] = c.name || c.id;
      }
      cur.scen[id] = cases;
      const condition = typeof window.scenarioCondition === "function" ? window.scenarioCondition(set) :
        set?.resolution?.condition?.set === "iran" && set.resolution.condition.outcome === "base" ? "Assumes the Iran base case." : "";
      cur.meta["scen:" + id] = {
        title: set?.title || id, asOf: set?.assessedAt ?? set?.asOf ?? "", names, condition,
        resolved: !!set?.resolution?.outcome, end: set?.resolution?.date,
        complete: Object.keys(cases).length === arr(set?.cases).length,
        history: typeof window.scenarioHistory === "function" ? window.scenarioHistory(set) : arr(set?.history).filter(Boolean),
        grade: gradeOf(set?.evidenceGrade)
      };
    }
    const sc = window.MenaCountryRisk?.validRelease?.(deskRow(desk, "scorecards", "latest"));
    if (sc) {
      cur.meta.scores = { asOf: sc.asOf || "", history: arr(sc.history), dims: arr(sc.dims).length ? sc.dims : DIMS };
      for (const c of arr(sc.countries)) {
        const row = { o: MenaCountryRisk.score(sc, c) };
        for (const d of cur.meta.scores.dims) { const v = num(c[d]); if (v != null) row[d] = v; }
        cur.scores[c.id] = row;
        cur.meta["country:" + c.id] = c.name || c.id;
        cur.meta["countryGrade:" + c.id] = gradeOf(c.evidenceGrade);
      }
    }
    const snap = deskRow(desk, "snapshot", "latest");
    cur.meta.snapAsOf = snap?.asOf || snap?.updated || "";
    cur.meta.levelsFrom = snap?.levelsMethodAt || "";
    for (const [id, t] of Object.entries(obj(snap?.theatres))) {
      if (Date.now() - ts(t.assessedAt || snap.levelsAssessedAt || snap.updated || snap.asOf) > 72 * 3600e3) { cur.meta.levelsEnded = true; continue; }   // LEVELS_END in index.html
      const level = num(t.level);
      if (level != null) cur.theatres[id] = { level, trend: t.trend || "", prev: num(t.prev), changedAt: t.changedAt || "" };
    }
    // The countries rated one by one; Iran and Iraq are theatres above.
    for (const [id, s] of Object.entries(obj(snap?.states))) {
      const level = num(s?.level);
      if (level != null && Date.now() - ts(s.assessedAt) <= 72 * 3600e3) cur.states[id] = { level, prev: num(s.prev), changedAt: s.changedAt || "" };
    }
    for (const [id, c] of Object.entries(obj(snap?.chokepoints))) {
      if (!MenaCountryRisk.routeReading(snap,id).value) continue;
      cur.choke[id] = { assessedAt: c.assessedAt, ladder: String(c.ladder || "").toLowerCase(), status: String(c.status || "").toLowerCase(), since: c.since || "", figure: c.figure || "" };
    }
    cur.regwire = arr(deskRows(desk, "regwire")).map(([id, r]) => ({ id, ...obj(r) }));
    cur.meta.regAsOf = desk?.asOf || "";
    /* One row per official notice. A notice reissued under the same number ("UKMTO #239") is one history, not two
       identical rows: the newest issue leads and says what the later notice added. */
    const notices = new Map();
    for (const e of arr(situation?.events).filter(e => e?.status === "official" && e.id)) {
      const revisions = arr(e.revisions);
      const record = { id: e.id, title: e.title || "", scope: e.scope || "", at: e.firstSeenAt || e.updatedAt || e.publishedAt || "",
        issuedAt: e.publishedAt || "", origins: arr(e.origins), revisions, eventAt: arr(e.reports).find(r => r?.eventAt)?.eventAt || "" };
      const number = (record.title.match(/^UKMTO #(\d+)\b/) || [])[1];
      const key = number ? "ukmto:" + number : "id:" + e.id;
      const held = notices.get(key);
      if (!held) { notices.set(key, record); continue; }
      const [older, newer] = ts(held.issuedAt) <= ts(record.issuedAt) ? [held, record] : [record, held];
      if (!newer.revisions.length) newer.revisions = [{ at: older.issuedAt, change: "First issued" },
        { at: newer.issuedAt, change: older.title === newer.title && (!older.eventAt || older.eventAt === newer.eventAt)
          ? "Reissued with no visible change to type, location or incident time" : "Revised" }];
      newer.mergedIds = [...arr(older.mergedIds), older.id];
      notices.set(key, newer);
    }
    cur.records = [...notices.values()];
    /* Material wire events, as ranked and classified by the headline refresh: attacks on GCC states, Gulf shipping
       and energy, regional and Fed rate decisions, and new sanctions designations. */
    cur.wire = arr(feed?.events).filter(e => e?.material?.kind && e.key).slice(0, MAX_WIRE_CHANGES).map(e => {
      const lead = arr(e.timeline).find(r => r.title === e.title) || arr(e.timeline)[0] || {};
      const url = safeExt(lead.url) || safeExt(arr(e.items)[0]);
      return {
        key: e.key, title: e.title || "", kind: e.material.kind, label: e.material.label || "", gulf: !!e.material.gulf,
        publisher: lead.title === e.title ? lead.source : "",
        first: e.first || "", at: e.last || e.first || "", theatre: e.theatre || "", countries: arr(e.countries),
        href: (url && window.MenaBriefings?.wireHref?.(url)) || url || "#wire", external: !window.MenaBriefings?.wireHref?.(url) && isExternalUrl(url),
        grade: gradeOf(lead.grade), severity: Math.min(5, Math.max(1, Number(e.severity) || 3)),
        evidence: e.evidence && typeof e.evidence === "object" ? e.evidence : null,
      };
    });
    /* data/alerts.json (scripts/build_atom.py): severity 4 or 5, developing or material events the material list above does
       not already carry, so the log also flags a serious story that has no material label. */
    const haveWire = new Set(cur.wire.map(w => w.key));
    const evidenceByKey = new Map(arr(feed?.events).map(e => [e.key, e.evidence]));
    const publisherByUrl = new Map(arr(feed?.items).filter(r=>r.url).map(r=>[r.url,r.source]));
    for (const a of arr(alerts?.alerts).filter(a => a?.key && !window.MenaEnglish?.sportsFeature?.(a.title) && !haveWire.has(a.key)).slice(0, MAX_WIRE_CHANGES)) {
      const url = safeExt(a.url);
      cur.wire.push({
        key: a.key, title: a.title || "", kind: "alert", label: a.label || a.tag || "", gulf: false, first: a.first || "", at: a.updated || a.first || "",
        theatre: a.theatre || "", countries: arr(a.countries),
        publisher: publisherByUrl.get(a.url),
        href: (url && window.MenaBriefings?.wireHref?.(url)) || url || "#wire", external: !window.MenaBriefings?.wireHref?.(url) && isExternalUrl(url),
        grade: "", severity: Math.min(5, Math.max(1, Number(a.severity) || 3)), evidence: evidenceByKey.get(a.key) || a.evidence || null,
      });
    }
    cur.meta.wireAsOf = feed?.latestPublishedAt || feed?.updated || "";
    const upcoming = deskRow(desk, "events", "upcoming");
    cur.meta.calAsOf = upcoming?.asOf || "";
    cur.cal = arr(upcoming?.items).map(i => ({ key: (i.date || "") + "|" + (i.title || ""), ...i }));
    const rules = evalAlerts(desk, sc, cur, feed);
    cur.meta.pausedAssessments = rules.filter(a => a.paused).map(a => a.id);
    cur.alerts = rules.filter(a => a.on).concat(marketBreaches);
    cur.meta.alertsAsOf = desk?.asOf || "";
    return cur;
  }

  /* Alert rules: shared desk rules plus this browser's local rules. Mirrors the metric grammar used by the Alerts view. */
  function evalAlerts(desk, sc, cur, feed) {
    const iran = deskRow(desk, "scenarios", "iran");
    const cfg = deskRow(desk, "alerts", "config");
    let local = lsGet(USER_ALERTS_KEY);
    local = arr(local).map(r => ({ ...r, local: true }));
    const rules = [...arr(cfg?.rules).map(r => ({ ...r, local: false })), ...local];
    const cmp = (v, op, x) => (op === ">" ? v > x : op === ">=" ? v >= x : op === "<" ? v < x : v <= x);
    const metric = (id, op = "", x = NaN) => {
      const p = String(id).split(":");
      // A different scenario set can reuse the same case IDs with different conditions.
      if (p[0] === "scen") return cur.scen.iran?.[p[1]] ?? null;
      if (p[0] === "score") {
        const row = cur.scores[p[1]];
        if (!row) return null;
        const v = p[2] === "overall" ? row.o : row[p[2]];
        return v == null ? null : Number(v);
      }
      if (p[0] === "theatre" && p[1] === "count5") {   // with some levels ended, only a minimum (metricVal in index.html)
        const n = Object.values(cur.theatres).filter(t => t.level >= 5).length;
        return cur.meta.levelsEnded && !(String(op)[0] === ">" && cmp(n, op, x)) ? null : n;
      }
      if (p[0] === "level") return (cur.states[p[1]] || cur.theatres[{ IR: "iran", IQ: "iraq" }[p[1]]])?.level ?? null;
      if (p[0] === "choke") { const c = cur.choke[p[1]]; const i = LADDER.indexOf(c?.ladder); return i < 0 ? null : i + 1; }
      if (p[0] === "kw") {
        const k = p.slice(1).join(":").toLowerCase(), t0 = Date.now() - 864e5;
        return arr(feed?.items).filter(x => ts(x.t) > t0 && (String(x.title || "") + " " + String(x.summary || "")).toLowerCase().includes(k)).length;
      }
      return null;
    };
    return rules.filter(r => r?.id && r.metric).map(r => {
      const route = String(r.metric).startsWith("choke:") ?
        MenaCountryRisk.routeReading(deskRow(desk,"snapshot","latest"),r.metric.slice(6),r.op,r.value) : null;
      const assessment = /^(score|scen):/.test(r.metric);
      const paused = !MenaObservations.validRule(r) || !!route?.reason || assessment && (!window.MenaCountryRisk?.pauseReason || !window.MenaProv?.stale ||
        !!MenaCountryRisk.pauseReason(r.metric, sc, iran, MenaProv.stale, r.op, r.value));
      const x = paused ? null : Number(r.value), v = paused ? null : metric(r.metric, r.op, x);
      const assessedAt = route ? route.stamp : assessment ? (String(r.metric).startsWith("score:") ? sc?.asOf : iran?.assessedAt || iran?.asOf) : null;
      return {
        id: String(r.id), label: r.label || r.id, metric: r.metric, v, paused, assessedAt,
        on: v != null && Number.isFinite(x) && cmp(v, r.op, x), local: r.local, meaning: r.meaning || "",
      };
    });
  }

  /* ---------- baseline snapshot ---------- */
  function snapshotOf(cur, at) {
    const scen = {};
    for (const [id, cases] of Object.entries(cur.scen)) {
      // Dropped or duplicate cases must not become a seemingly complete baseline after review.
      if (cur.meta["scen:" + id]?.complete) scen[id] = { ...cases };
    }
    return {
      at,
      rules: cur.meta.levelsFrom,
      scen,
      scores: Object.fromEntries(Object.entries(cur.scores).map(([id, r]) => [id, { ...r }])),
      theatres: Object.fromEntries(Object.entries(cur.theatres).map(([id, t]) => [id, { level: t.level, trend: t.trend }])),
      states: Object.fromEntries(Object.entries(cur.states).map(([id, s]) => [id, s.level])),
      choke: Object.fromEntries(Object.entries(cur.choke).map(([id, c]) => [id, c.ladder || c.status])),
      regwire: cur.regwire.map(r => r.id),
      records: cur.records.flatMap(r => [r.id, ...arr(r.mergedIds)]),
      wire: cur.wire.map(w => w.key),
      wireState: Object.fromEntries(cur.wire.map(w => [w.key, [w.severity, w.evidence?.status || ""]])),
      alerts: cur.alerts.map(a => a.id),
      // A paused reading was neither OK nor a recovery. It cannot establish a crossing.
      pausedAlerts: [...cur.meta.pausedAssessments, ...pausedMarkets],
      cal: cur.cal.map(c => c.key),
    };
  }

  function readSeen() {
    const v = lsGet(SEEN_KEY);
    const at = ts(v?.at);
    return at > 0 && at <= Date.now() ? v : null;
  }

  /* ---------- diff ---------- */
  const SCOPE_THEATRE = { hormuz: "hormuz", redsea: "redsea", sanctions: "iran" };
  const SCOPE_CHOKE = { hormuz: "hormuz", redsea: "babelmandeb" };

  function activeForecast(meta, now) {
    const stamp = meta.asOf, at = ts(stamp);
    if (meta.resolved || !at || at > now || (meta.end != null && !(ts(meta.end) > now))) return false;
    if (window.MenaProv?.stale) return ["fresh", "aging"].includes(window.MenaProv.stale("scenarios", stamp, now));
    return now - at <= 48 * 3600e3;
  }

  // A change of leader requires comparable forecasts and an outright lead on both dates.
  function leadChange(base, cases, meta) {
    const ids = Object.keys(cases);
    if (!meta.complete || ids.length < 2 || Object.keys(base).length !== ids.length) return null;
    const ranked = values => {
      if (!ids.every(id => Object.hasOwn(values, id) && Number.isFinite(values[id]) && values[id] >= 0 && values[id] <= 100) ||
          Math.abs(ids.reduce((sum, id) => sum + values[id], 0) - 100) > 1e-6) return null;
      const [first, second] = [...ids].sort((a, b) => values[b] - values[a]);
      return values[first] > values[second] ? { first, second } : null;
    };
    const previous = ranked(base), current = ranked(cases);
    if (!previous || !current || previous.first === current.first) return null;
    const { first, second } = current;
    const gap = Number((cases[first] - cases[second]).toFixed(6));
    if (!gap) return null;
    return { id: first, text: `Now leads ${meta.names[second]} by ${gap} percentage point${gap === 1 ? "" : "s"} (${cases[first]}% vs ${cases[second]}%).` };
  }

  function diff(cur, seen) {
    const items = [];
    const nowMs = Date.now();
    const reviewedAt = seen ? ts(seen.at) : null;
    const cutoff = reviewedAt || nowMs - FIRST_VISIT_MS;
    const priorSnapshot = history => arr(history).filter(h => ts(h.d) > 0 && ts(h.d) <= cutoff).sort((a, b) => ts(a.d) - ts(b.d)).at(-1);
    const add = item => {
      if (!reviewedAt && !(ts(item.at) > cutoff && ts(item.at) <= nowMs)) return;
      items.push({ at: "", href: "", before: "", after: "", dir: "neutral", ...item });
    };

    /* scenario odds */
    for (const [setId, cases] of Object.entries(cur.scen)) {
      const meta = cur.meta["scen:" + setId] || {};
      const base = seen ? obj(obj(seen.scen)[setId]) : obj(priorSnapshot(meta.history)?.p);
      const lead = activeForecast(meta, nowMs) ? leadChange(base, cases, meta) : null;
      const valid = id => Number.isFinite(base[id]) && base[id] >= 0 && base[id] <= 100;
      // The cases add up to 100, so once one of them has moved enough to list, the others that moved are listed with it.
      const listed = Object.entries(cases).some(([id, now]) => valid(id) && (bandIdx(now) !== bandIdx(base[id]) || Math.abs(now - base[id]) >= 5 || lead?.id === id));
      for (const [id, now] of listed ? Object.entries(cases) : []) {
        const before = base[id];
        if (!valid(id) || before === now && lead?.id !== id) continue;
        const delta = now - before, abs = Math.abs(delta);
        const moved = bandIdx(now) !== bandIdx(before);
        const worse = !delta ? null : /^esc/.test(id) ? delta > 0 : /^settle/.test(id) ? delta < 0 : null;
        const setName = (meta.title || setId).replace(/:.*$/, "");
        const context = [lead?.id === id ? lead.text : "", meta.condition].filter(Boolean).join(" ");
        const href = /^[a-z][a-z0-9-]{1,30}$/.test(setId)
          ? "#scenarios?set=" + setId + (/^[a-z][a-z0-9_-]{0,60}$/.test(id) ? "&case=" + id : "")
          : "#scenarios";
        add({
          type: "scen", key: `scen:${setId}:${id}`, severity: abs >= 5 ? 4 : moved ? 3 : 2,
          title: `${meta.names?.[id] || id} (${setName})${context ? " · " + context : ""}`, label: meta.names?.[id] || id,
          before: delta ? before + "%" : "",
          after: delta ? now + "%" : "Unchanged at " + now + "%",
          detail: moved ? `${WEP[bandIdx(before)][1]} to ${WEP[bandIdx(now)][1]}` : "",
          tag: setName, grade: meta.grade,
          dir: worse == null ? "neutral" : worse ? "worse" : "better", href, at: ts(meta.asOf) || cur.meta.deskAsOf,
          prov: { kind: "automated", asOf: meta.asOf }, scenario: setId, condition: lead?.id === id ? "" : meta.condition,
          from: seen ? reviewedAt : ts(priorSnapshot(meta.history)?.d),
        });
      }
    }

    /* country scores */
    for (const [id, row] of Object.entries(cur.scores)) {
      const name = cur.meta["country:" + id] || id;
      const prior = seen ? obj(obj(seen.scores)[id]) : null;
      let base = prior;
      if (!seen) {
        const last = priorSnapshot(cur.meta.scores?.history);
        base = last && obj(last.o)[id] != null ? { o: Number(obj(last.o)[id]) } : null;
        const points = last?.dimensions?.[id];
        if (base && points && cur.meta.scores.dims.every(k=>Number.isInteger(points[k]) && points[k]>=1 && points[k]<=10))
          for (const k of cur.meta.scores.dims) base[k] = points[k];
      }
      if (!base) continue;
      const asOf = cur.meta.scores?.asOf;
      const emit = (dim, label) => {
        const priorValue = num(base[dim]), now = num(row[dim]);
        const before = dim==="o" && priorValue!=null ? round1(priorValue) : priorValue;
        if (before == null || now == null || before === now) return;
        const delta = round1(now - before), abs = Math.abs(delta);
        if (dim === "o" ? abs < 0.3 : abs < 1) return;
        add({
          type: "score", key: `score:${id}:${dim}`, severity: dim === "o" ? (abs >= 1 ? 4 : 3) : abs >= 2 ? 4 : 3,
          title: `${name} ${label}`, label: `${name} ${label}`, before: fmtN(before), after: fmtN(now), dir: delta > 0 ? "worse" : "better",
          href: /^[A-Z]{2}$/.test(id) ? "#scorecards/" + id : "#scorecards", at: ts(asOf) || cur.meta.deskAsOf, prov: { kind: "automated", asOf }, country: id,
          tag: name, grade: cur.meta["countryGrade:" + id] || "",
        });
      };
      emit("o", "overall");
      for (const d of cur.meta.scores?.dims || DIMS) emit(d, d);
    }

    /* theatre levels */
    const sameRules = seen && !(ts(seen.at) < ts(cur.meta.levelsFrom)) && (seen.rules ?? cur.meta.levelsFrom) === cur.meta.levelsFrom;   // a level on older rules is no measure of a change
    for (const [id, t] of Object.entries(cur.theatres)) {
      let before = null;
      if (sameRules) before = num(obj(obj(seen.theatres)[id]).level);
      else if (t.prev != null && t.prev !== t.level && ts(t.changedAt) > cutoff) before = t.prev;
      if (before == null || before === t.level) continue;
      const name = window.MenaWatchlist?.names?.theatres?.[id] || id;
      add({
        type: "theatre", key: `theatre:${id}`, severity: t.level > before ? Math.max(3, Math.min(5, t.level)) : 2,
        title: `${name} risk level`, label: name, before: String(before), after: String(t.level), dir: t.level > before ? "worse" : "better",
        href: /^[a-z][a-z0-9-]{1,20}$/.test(id) ? "#theatres/" + id : "#theatres", at: ts(t.changedAt) || cur.meta.snapAsOf, prov: { kind: "automated", asOf: cur.meta.snapAsOf }, theatre: id,
        tag: name,
      });
    }

    /* country levels */
    for (const [id, s] of Object.entries(cur.states)) {
      const moved = s.prev != null && s.prev !== s.level;
      const before = (sameRules ? num(seen.states?.[id]) : null) ?? (moved && ts(s.changedAt) > (seen ? ts(seen.at) : cutoff) ? s.prev : null);
      if (before == null || before === s.level) continue;
      const name = STATE_NAMES[id] || id;
      add({
        type: "level", key: `level:${id}`, severity: s.level > before ? Math.max(3, Math.min(5, s.level)) : 2,
        title: `${name} risk level`, label: name, before: String(before), after: String(s.level), dir: s.level > before ? "worse" : "better",
        href: "#overview/" + name.toLowerCase().replace(/ /g, "-"), at: ts(s.changedAt) || cur.meta.snapAsOf, prov: { kind: "automated", asOf: cur.meta.snapAsOf }, tag: name,
      });
    }

    /* chokepoint ladder */
    for (const [id, c] of Object.entries(cur.choke)) {
      let before = null;
      if (seen) {
        const s = String(obj(seen.choke)[id] ?? "").toLowerCase();
        if (s && s !== c.ladder && s !== c.status) before = s;
      } else if (ts(c.since) >= cutoff && ts(c.since) > 0) before = "earlier";
      if (before == null) continue;
      const name = window.MenaWatchlist?.names?.chokepoints?.[id] || id;
      const bi = LADDER.indexOf(before), ci = LADDER.indexOf(c.ladder);
      const worse = bi >= 0 && ci >= 0 ? ci > bi : null;
      const word = s => (s ? s[0].toUpperCase() + s.slice(1) : "");
      add({
        type: "choke", key: `choke:${id}`, severity: worse === false ? 2 : ci >= 2 ? 5 : 4,
        title: `${name} status`, label: name, before: before === "earlier" ? "" : word(before), after: word(c.ladder),
        dir: worse == null ? "neutral" : worse ? "worse" : "better", href: "#exposure?route="+id,
        at: ts(c.since) || ts(c.assessedAt), prov: { kind: "automated", asOf: c.assessedAt }, choke: id, tag: name,
      });
    }

    /* primary records (UKMTO, OFAC and other official notices) */
    const seenRecords = seen ? new Set(arr(seen.records)) : null;
    for (const r of cur.records) {
      const known = seenRecords && [r.id, ...arr(r.mergedIds)].some(id => seenRecords.has(id));
      const latest = r.revisions.length > 1 ? r.revisions[r.revisions.length - 1] : null;
      const revisedSince = known && latest && ts(latest.at) > ts(seen?.at);
      const fresh = seenRecords ? !known || revisedSince : ts(r.at) > cutoff;
      if (!fresh) continue;
      const hard = /attack|strike|hit|seiz|explos|mine|incident|collision|fire|boarded/i.test(r.title);
      add({
        type: "record", typeLabel: latest ? "Revised notice" : "", key: "record:" + r.id, severity: hard ? 4 : 3,
        title: latest ? `${r.title}: ${latest.change.charAt(0).toLowerCase()}${latest.change.slice(1)}` : r.title, label: r.title,
        detail: latest ? r.revisions.map(v => `${clockText(v.at)}: ${v.change}`).join(" · ") : "",
        href: "#event/situation/" + r.id, at: latest ? latest.at : r.issuedAt || r.at, atWord: latest ? "Revised" : "Issued",
        prov: { kind: "official" }, scope: r.scope, origin: r.origins[0] || "", tag: WATCH_TOPICS[r.scope] || "",
      });
    }

    /* material wire events: new since the last review, or first reported in the last 24 hours */
    /* Each row says what changed: a new event, a higher severity, or newly confirmed reporting. Severity is the event's
       own rule-based level, not a fixed number per category. */
    const seenWire = Array.isArray(seen?.wire) ? new Set(seen.wire) : null;
    const seenState = obj(seen?.wireState);
    // A UKMTO notice is listed once, as the official record, not again as a wire report of the same number.
    const notice = title => (/^UKMTO #(\d+)\b/.exec(title) || [])[1], noticed = new Set(cur.records.map(r => notice(r.title)).filter(Boolean));
    for (const w of cur.wire) {
      if (noticed.has(notice(w.title))) continue;
      let change = "";
      if (seenWire ? !seenWire.has(w.key) : ts(w.first) > cutoff) change = "New";
      else if (Array.isArray(seenState[w.key])) {
        const [sev, status] = seenState[w.key];
        if (w.severity > Number(sev || 0)) change = "Escalated";
        else if (w.evidence?.status === "confirmed" && status && status !== "confirmed") change = "Confirmed";
      }
      if (!change) continue;
      add({
        type: "wire", typeLabel: change, key: "wire:" + w.key, severity: w.severity, title: w.title, label: w.title, evidence: w.evidence,
        publisher: w.publisher,
        href: w.href, external: w.external, at: w.at, atWord: ts(w.at) - ts(w.first) < 10 * 60e3 ? "First reported" : "Updated",
        prov: { kind: "automated", asOf: cur.meta.wireAsOf },
        theatre: w.theatre, country: w.countries.find(c => GCC.has(c)) || w.countries[0] || "", tag: w.label, grade: w.grade, eventId: w.key,
      });
    }

    /* regulatory wire */
    const seenReg = seen ? new Set(arr(seen.regwire)) : null;
    for (const r of cur.regwire) {
      const fresh = seenReg ? !seenReg.has(r.id) : ts(r.published) > cutoff;
      if (!fresh) continue;
      add({
        type: "reg", key: "reg:" + r.id, severity: /OFAC|UN|EU|HMT/i.test(r.regulator || "") ? 3 : 2,
        title: `${r.regulator || r.jur || "Regulator"}: ${r.title || "New publication"}`, label: r.title || "", href: safeExt(r.url) || "#brief", external: isExternalUrl(safeExt(r.url)),
        at: r.published, prov: { kind: "automated", asOf: cur.meta.regAsOf }, jur: r.jur || "", url: safeExt(r.url), tag: r.jur || "",
      });
    }

    /* alert breaches and dated additions only have a baseline once menaSeen.v1 exists */
    if (seen) {
      const seenAlerts = new Set([...arr(seen.alerts), ...arr(seen.pausedAlerts)]);
      for (const a of cur.alerts) {
        if (seenAlerts.has(a.id)) continue;
        add({
          type: "alert", key: "alert:" + a.id, severity: 4, title: a.label, label: a.label, before: "OK", after: "Breached" + (a.basis ? " · " + a.v + " · " + a.basis : a.v != null ? " · now " + fmtN(round1(a.v)) : ""),
          dir: "worse", href: "#alerts", at: Date.now(), prov: { kind: a.local ? "local" : "automated", asOf: a.observation?.observedAt || a.assessedAt || cur.meta.alertsAsOf },
        });
      }
      if (Array.isArray(seen.cal)) {
        const seenCal = new Set(seen.cal);
        for (const c of cur.cal) {
          if (seenCal.has(c.key)) continue;
          add({
            type: "cal", key: "cal:" + c.key, severity: c.relevance === "high" ? 3 : 2, title: `New date ${dayText(c.date)}: ${c.title}`, label: c.title,
            href: safeExt(c.url) || "#scenarios/calendar", external: isExternalUrl(safeExt(c.url)), at: ts(c.date), prov: { kind: "automated", asOf: cur.meta.calAsOf }, url: safeExt(c.url),
          });
        }
      }
    }

    /* watchlist boost */
    for (const item of items) item.watch = watchHit(item);
    const TYPE_RANK = { scen: 0, score: 1, choke: 2, theatre: 3, level: 3, alert: 4, record: 5, wire: 6, reg: 7, cal: 8 };
    /* A move in a level, a strait, a scenario or a score comes before single reports; then newest first. Severity and the
       watchlist break ties only. Routine reports are not changes. */
    const kept = items.filter(i => i.type !== "wire" || i.severity > 1 || i.watch); items.length = 0; items.push(...kept);
    items.sort((a, b) => MOVES.has(b.type) - MOVES.has(a.type) || Math.min(ts(b.at), nowMs) - Math.min(ts(a.at), nowMs) || String(a.scenario || "").localeCompare(String(b.scenario || "")) || b.severity - a.severity || (b.watch ? 1 : 0) - (a.watch ? 1 : 0) || (TYPE_RANK[a.type] ?? 9) - (TYPE_RANK[b.type] ?? 9));
    return { items, cutoff, reviewedAt };
  }

  function watchHit(item) {
    const W = window.MenaWatchlist;
    if (!W || W.isEmpty()) return false;
    const has = (g, v) => W.has(g, v);
    if (item.theatre && has("theatres", item.theatre)) return true;
    if (item.choke && has("chokepoints", item.choke)) return true;
    if (item.country && has("countries", item.country)) return true;
    if (item.scope && (has("theatres", SCOPE_THEATRE[item.scope] || "") || has("chokepoints", SCOPE_CHOKE[item.scope] || ""))) return true;
    if (item.jur && has("countries", item.jur)) return true;
    return W.match(item.label || item.title || "", {}).length > 0;
  }

  /* ---------- state ---------- */
  const S = { cur: null, diff: null, feed: null, expanded: false, seen: null, loaded: false, announce: "" };
  const reviewedAt = () => S.seen ? ts(S.seen.at) : null;
  const painted = new WeakMap();

  async function load() {
    const [desk, situation, feed] = await Promise.all([
      loadJson("data/desk.json", 90000), loadJson("data/situation.json", 30000), loadJson("data/feed.json", 90000),
    ]);
    S.feed = feed;
    S.alerts = await loadJson("data/alerts.json", 90000);
    S.seen = readSeen();
    if (!desk?.cols) {
      S.cur = null; S.diff = null; S.loaded = true;
    } else {
      S.cur = buildCurrent(desk, situation, feed, S.alerts);
      S.diff = diff(S.cur, S.seen);
      S.cur.meta.situationLoaded = !!situation;
    }
    S.loaded = true;
    emit();
    render();
  }

  function emit() {
    const items = (S.diff?.items || []).map(i => ({
      type: i.type, severity: i.severity, title: i.title, before: i.before, after: i.after, at: i.at, href: i.href, prov: i.prov || null,
    }));
    const detail = { count: items.length, items, reviewedAt: reviewedAt(), available: !!S.cur };
    const fingerprint = JSON.stringify(detail);
    if (S.emitted === fingerprint) return;
    S.emitted = fingerprint;
    document.dispatchEvent(new CustomEvent("mena:changes", { detail }));
  }

  function markReviewed() {
    if (!S.cur) return false;
    const at = Date.now();
    const snap = snapshotOf(S.cur, at);
    lsSet(SEEN_KEY, snap);
    lsSet(VISIT_KEY, at);
    S.seen = snap;
    S.diff = diff(S.cur, snap);
    S.announce = "All changes marked reviewed. Baseline is now " + clockText(at) + ".";
    emit();
    render();
    return true;
  }

  /* Review baseline snapshot and restore, so a shortcut press can be undone. */
  const baseline = () => ({ seen: lsGet(SEEN_KEY), visit: lsGet(VISIT_KEY) });
  function restoreBaseline(b) {
    if (!b || !S.cur) return false;
    const put = (key, value) => { if (value == null) { try { localStorage.removeItem(key); } catch {} } else lsSet(key, value); };
    put(SEEN_KEY, b.seen);
    put(VISIT_KEY, b.visit);
    S.seen = readSeen();
    S.diff = diff(S.cur, S.seen);
    S.announce = "Review undone. The earlier baseline is restored.";
    emit();
    render();
    return true;
  }

  /* ---------- change log render ---------- */
  const MOVES = new Set(["theatre", "level", "choke", "scen", "score"]);
  const TYPE_LABEL = { scen: "Scenario", score: "Score", theatre: "Level change", level: "Level change", choke: "Chokepoint", record: "Official", wire: "New", reg: "Regulator", alert: "Alert", cal: "Date" };
  // News severity is a word everywhere: 1 to 5 is the risk level, and one number must not mean two things.
  const SEV_WORD = { 1: "Routine", 2: "Notable", 3: "Significant", 4: "Serious", 5: "Critical" };
  const DIR_WORD = { worse: "risk up", better: "risk down", neutral: "" };
  const ARROW = { worse: "▲", better: "▼", neutral: "→" };

  function provHtml(item) {
    const p = item.prov;
    if (!p) return "";
    if (p.kind === "official") return `<span class="chg-prov chg-prov-official" data-prov-chip="official">Official record</span>`;
    if (p.kind === "local") return `<span class="chg-prov chg-prov-local">Your rule</span>`;
    return chip("automated", p.asOf);
  }

  function rowHtml(item) {
    const hasVals = item.before !== "" || item.after !== "";
    // The arrow points the way the number moved; its colour says whether risk rose or fell.
    const from = parseFloat(item.before), to = parseFloat(item.after), way = from < to ? "▲" : from > to ? "▼" : "";
    const change = hasVals
      ? `<span class="chg-delta" data-dir="${item.dir}"${item.detail ? ` title="${esc(item.detail)}"` : ""}><span class="chg-vals">${item.before !== "" ? `${esc(item.before)}<span aria-hidden="true">→</span><span class="sr">to</span>` : ""}${esc(item.after)}</span>${item.dir !== "neutral" ? `<span class="chg-arrow" aria-hidden="true">${way || ARROW[item.dir]}</span><span class="sr">${DIR_WORD[item.dir]}</span>` : way ? `<span class="chg-arrow" aria-hidden="true">${way}</span>` : ""}</span>`
      : "";
    const prov = item.prov?.kind === "official" ? "official" : item.prov?.kind === "local" ? "local" : "automated";
    const link = item.external ? ` target="_blank" rel="noopener noreferrer"` : "";
    const when = item.at ? (item.atWord ? item.atWord + " " : "") + ago(item.at) : "";
    return `<li class="chg-row" data-type="${item.type}" data-key="${esc(item.key)}" data-sev="${item.severity}" data-prov="${prov}"${item.watch ? ' data-watch="1"' : ""}>
      <span class="chg-sev">${item.type === "wire" || item.type === "record" ? SEV_WORD[item.severity] || "" : ""}</span>
      <span class="chg-type">${esc(item.typeLabel || TYPE_LABEL[item.type] || item.type)}</span>
      <a class="chg-title" href="${esc(item.href || "#")}"${link}${item.detail && !hasVals ? ` title="${esc(item.detail)}"` : ""}>${esc(item.title)}</a>
      ${item.at ? `<time class="chg-when" datetime="${esc(new Date(item.at).toISOString())}">${esc(item.from ? "since " + dayText(item.from) : ago(item.at))}</time>` : ""}
      ${change}
      <span class="chg-meta">${item.watch ? '<span class="chg-watch">Watching</span>' : ""}${item.tag && !item.title.includes(item.tag) ? `<span class="chg-tag">${esc(item.tag)}</span>` : ""}${item.evidence && window.MenaEvidenceChip ? window.MenaEvidenceChip(item.evidence) : item.grade ? `<span class="chg-grade" title="${esc(gradeTitle(item.grade))}">${esc(item.grade)}</span>` : ""}${when ? `<span class="chg-age">${esc(when)}</span>` : ""}${provHtml(item)}</span>
    </li>`;
  }

  /** With no move to list, the last change of a risk level, which the headline above may still name. */
  function lastMove(d) {
    const from = d?.reviewedAt ? ts(d.reviewedAt) : Date.now() - 864e5;   // one that went and came back since then would contradict the sentence before
    const [id, t] = Object.entries(S.cur?.theatres || {}).filter(([, t]) => t.prev != null && t.prev !== t.level && ts(t.changedAt) && ts(t.changedAt) <= from).sort(([, a], [, b]) => ts(b.changedAt) - ts(a.changedAt))[0] || [];
    return t ? ` The last level to move was ${window.MenaTaxonomy?.short?.(id) || id}, from ${t.prev} to ${t.level} on ${new Date(ts(t.changedAt)).toLocaleDateString("en-GB", { day: "numeric", month: "short", timeZone: "Asia/Dubai" })}.` : "";
  }
  function baselineText(d) {
    if (!d) return "";
    return d.reviewedAt ? "since your last review on " + clockText(d.reviewedAt) : "in the last 24 hours";
  }

  /* Give each wire incident one slot across the briefing and change preview.
     Show all keeps the full chronological log, including repeated reports. */
  let above = [];
  const asEvent = item => ({ key: String(item.key || "").replace(/^wire:/, ""), title: item.title, theatre: item.theatre, at: item.at });
  function previewChanges(items, limit) {
    const seen = above.slice(), preview = [];
    const ranked = window.MenaEvents?.latest?.() || [];
    for (const item of items) {
      if (item.type === "wire") {
        const event = ranked.find(row => row.key === item.eventId) || asEvent(item);
        if (seen.some(row => window.MenaEvents?.sameIncident?.(event, row))) continue;
        seen.push(event);
      }
      // Reports and notices are in the news list and the attack count above. Here: what has a value before and after.
      if (!(MOVES.has(item.type) || item.type === "alert")) continue;
      preview.push(item);
      if (preview.length >= limit) break;
    }
    return preview;
  }
  function setAbove(rows) {
    const next = arr(rows).map(row => ({ key: row.key, title: row.title, theatre: row.theatre, last: row.last, items: arr(row.items) }));
    if (JSON.stringify(next) === JSON.stringify(above)) return;
    above = next;
    render();
  }
  function renderChanges() {
    const mount = document.getElementById("todayChanges");
    if (!mount) return false;
    const slot = document.getElementById("todayChangesActions");
    const focused = mount.contains(document.activeElement) || slot?.contains(document.activeElement) ? document.activeElement.getAttribute("data-chg-action") : null;
    let html;
    if (!S.loaded) {
      html = headerHtml(null) + '<p class="chg-empty">Loading changes…</p>';
    } else if (!S.cur) {
      html = headerHtml(null) + '<p class="chg-empty">The change log is unavailable because the latest snapshot did not load. It will retry automatically.</p>';
    } else {
      const d = S.diff, items = d.items, rows = collapsedRows();
      const preview = previewChanges(items, rows);
      // A set's condition is said once, on its first row.
      const said = new Set(), once = i => { if (!i.condition) return i; const again = said.has(i.scenario); said.add(i.scenario); return again ? { ...i, title: i.title.replace(" · " + i.condition, "") } : i; };
      const shown = (S.expanded ? items : preview).map(once);
      const baseline = baselineText(d);
      let body;
      if (!items.length) {
        body = `<p class="chg-empty">No material change ${esc(baseline)}.</p>`;
      } else {
        body = `${shown.length ? `<ul class="chg-list">${shown.map(rowHtml).join("")}</ul>` : `<p class="chg-note chg-above">No level, strait, scenario or score has moved ${esc(baseline)}.${esc(lastMove(d))}</p>`}${preview.length < items.length
          ? `<button type="button" class="btn sm chg-more" data-chg-action="more" aria-expanded="${S.expanded}">${S.expanded ? "Show fewer" : "Show full log, " + items.length}</button>` : ""}`;
      }
      const note = items.length && baseline !== "in the last 24 hours" ? `<p class="chg-note">Changes ${esc(baseline)}.</p>` : "";
      const gaps = S.cur.meta.situationLoaded ? "" : '<p class="chg-note chg-warn">Primary records (UKMTO, OFAC) did not load, so they are not in this comparison.</p>';
      html = headerHtml(items.length) + note + gaps + body;
    }
    html += `<p class="sr" role="status" aria-live="polite" id="chgLive">${esc(S.announce)}</p>`;
    if (painted.get(mount) === html) return true;
    painted.set(mount, html);
    mount.innerHTML = html;
    mount.classList.add("chg-panel");
    mount.setAttribute("data-changes-count", S.diff ? String(S.diff.items.length) : "");
    mount.setAttribute("data-moves", S.diff ? String(S.diff.items.filter(i => MOVES.has(i.type)).length) : "");
    rememberHeight(mount);
    if (focused) (mount.querySelector(`[data-chg-action="${focused}"]`) || slot?.querySelector(`[data-chg-action="${focused}"]`))?.focus({ preventScroll: true });
    return true;
  }

  function actionsHtml() {
    const disabled = S.cur ? "" : " disabled";
    return `<span class="chg-actions">
        <button type="button" class="btn sm" data-chg-action="digest-copy" title="Copy digest" aria-label="Copy digest"${disabled}><svg width="15" height="15" viewBox="0 0 20 20" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round"><path d="M6 6h10v11H6z M3 13V3h9"/></svg></button>
        <button type="button" class="btn sm" data-chg-action="digest-print" title="Print digest" aria-label="Print digest"${disabled}><svg width="15" height="15" viewBox="0 0 20 20" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round"><path d="M5 7V2h10v5 M5 14H2V7h16v7h-3 M5 11h10v7H5z M14 9h2"/></svg></button>
        <button type="button" class="btn sm" data-chg-action="reviewed"${disabled}>Mark all reviewed</button>
      </span>`;
  }

  /* On Today the actions sit in the section heading (#todayChangesActions) so an empty log is one quiet line. */
  function headerHtml(count) {
    const outer = !!document.getElementById("todayChangesTitle");
    const countEl = document.getElementById("todayChangesCount");
    if (countEl) countEl.textContent = count ? String(count) : "";
    const slot = document.getElementById("todayChangesActions");
    if (slot) {
      const html = actionsHtml();
      if (painted.get(slot) !== html) { painted.set(slot, html); slot.innerHTML = html; }
      return "";
    }
    return `<header class="chg-head${outer ? " chg-toolbar" : ""}">${outer ? "" : '<h2 class="chg-h">Change log</h2>'}
      ${count != null && !outer ? `<span class="chg-count" aria-label="${count} changes">${count}</span>` : ""}
      ${actionsHtml()}</header>`;
  }

  /* ---------- watchlist hits ---------- */
  const WATCH_TOPICS = { hormuz: "Hormuz", redsea: "Red Sea", sanctions: "Gulf sanctions" };

  function watchlistHits() {
    const W = window.MenaWatchlist;
    const out = { wire: [], reg: [], moves: [], alerts: S.cur?.alerts || [] };
    if (!W || W.isEmpty()) return out;
    const horizon = Date.now() - 72 * 3600e3;
    for (const x of arr(S.feed?.items)) {
      if (ts(x.t || x.publishedAt) < horizon) continue;
      const hits = W.match(String(x.title || "") + " " + String(x.summary || ""), { theatre: x.theatre, countries: x.countries, tag: x.tag, label: x.label });
      if (hits.length) out.wire.push({ x, hits });
    }
    out.wire.sort((a, b) => ts(b.x.t || b.x.publishedAt) - ts(a.x.t || a.x.publishedAt));
    // Keep the latest matching report per event, including matches from other outlets.
    const grouped = new Map();
    for (const item of out.wire) {
      if (!wireHref(item.x.url)) continue;
      const key = item.x.eventKey || item.x.url;
      if (!grouped.has(key)) grouped.set(key, item);
      else grouped.get(key).hits.push(...item.hits);
    }
    out.wire = [...grouped.values()];
    for (const r of S.cur?.regwire || []) {
      const hits = W.match(`${r.regulator || ""} ${r.title || ""} ${r.summary || ""}`, { countries: r.jur ? [r.jur] : [] });
      if (hits.length) out.reg.push({ r, hits });
    }
    out.moves = (S.diff?.items || []).filter(i => i.watch && i.type !== "reg" && i.type !== "record");
    return out;
  }

  const wireHref = url => { try { return window.MenaBriefings?.wireHref?.(url) || ""; } catch { return ""; } };

  const MATCH_ROWS = 12;
  document.addEventListener("click", e => {
    if (!e.target.closest?.("[data-wl-all]")) return;
    S.allMatches = !S.allMatches; renderWatchlist(); document.querySelector("[data-wl-all]")?.focus({ preventScroll: true });
  });
  function renderWatchlist() {
    const mount = document.getElementById("todayWatchlist");
    if (!mount) return false;
    const W = window.MenaWatchlist;
    const following = window.MenaFollowing;
    const outerWatch = !!document.getElementById("todayWatchTitle");
    const focusedTopic = mount.contains(document.activeElement) ? document.activeElement.dataset.followTopic : null;
    let html;
    if (!W) {
      html = '<p class="chg-empty">Watchlist is unavailable.</p>';
    } else {
      const g = W.get(), hits = watchlistHits();
      const chips = W.groups.flatMap(k => g[k].map(v => `<li class="wl-chip wl-chip-sm" data-wl-type="${k}">${esc(W.label(k, v))}</li>`)).join("")
        + g.searches.filter(x => x.alert).map(x => `<li class="wl-chip wl-chip-sm" data-wl-type="searches">${esc(x.name)}</li>`).join("");
      const selectedTopics = following?.selectedTopics() || [];
      const initial = !chips && !selectedTopics.length;
      const horizon = Date.now() - 72 * 3600e3;
      const topicRows = selectedTopics.flatMap(id => following.topicEvents(id)
        .filter(event => ts(event.updatedAt || event.firstSeenAt) >= horizon).slice(0, 1));
      const total = hits.wire.length + hits.reg.length + hits.moves.length + topicRows.length;
      const rows = topicRows.map(event => `<li class="wl-hit" data-kind="topic"><span class="chg-type">Topic</span>
        <a href="${esc(window.MenaBriefings?.situationHref(event.id) || "#following")}">${esc(window.MenaAnswers?.notice(event.title, event.summary)?.title || event.title)}</a>
        ${event.evidence ? `<span class="chg-meta">${esc(event.evidence)}</span>` : ""}</li>`);
      for (const i of hits.moves) rows.push(`<li class="wl-hit" data-kind="${i.type}"><span class="chg-type">${TYPE_LABEL[i.type]}</span><a href="${esc(i.href)}">${esc(i.title)}</a>
        ${i.before !== "" || i.after !== "" ? `<span class="chg-delta" data-dir="${i.dir}">${esc(i.before)}${i.before !== "" ? "→" : ""}${esc(i.after)}</span>` : ""}<span class="chg-meta">${provHtml(i)}</span></li>`);
      for (const { r } of hits.reg.slice(0, 4)) rows.push(`<li class="wl-hit" data-kind="reg"><span class="chg-type">Regwire</span><a href="${esc(safeExt(r.url) || "#brief")}"${safeExt(r.url) ? ' target="_blank" rel="noopener noreferrer"' : ""}>${esc((r.regulator || "") + ": " + (r.title || ""))}</a><span class="chg-meta"><span class="chg-age">${esc(dayText(r.published))}</span>${chip("automated", S.cur?.meta.regAsOf)}</span></li>`);
      const wireRow = ({x, hits: h}) => `<li class="wl-hit" data-kind="wire"><a href="${esc(wireHref(x.url))}">${esc(window.MenaAnswers?.notice(x.title, x.summary)?.title || x.title)}</a>
        <span class="chg-meta"><span class="chg-why">${esc([...new Set(h.map(y => y.label))].slice(0, 3).join(", "))}</span><span class="chg-age">${esc(x.source || "")} · ${esc(ago(x.t || x.publishedAt))}</span></span></li>`;
      const panel = document.getElementById("watchMatches");
      if (panel) panel.hidden = !chips || location.hash.split("/")[0] !== "#following" || location.hash.split("/")[1] === "saved";
      if (panel && !panel.hidden) {
        // Each story once, the newest first in its group; the rest opens on request.
        const seen = new Set(), results = [...hits.wire.map(w => [w.x.title, wireRow(w)]), ...hits.moves.map((m, i) => [m.title, rows[topicRows.length + i]]), ...hits.reg.slice(0, 4).map(({ r }, i) => [r.title || "", rows[topicRows.length + hits.moves.length + i]])]
          .filter(([title]) => !seen.has(title) && seen.add(title)).map(([, row]) => row), most = S.allMatches ? results.length : MATCH_ROWS;
        const content = `<div class="ch"><h2>Matching updates</h2><small>Past 72 hours</small><a class="more" href="#wires">All news</a></div>
          ${!S.loaded ? '<p class="empty">Loading matches…</p>' : results.length ? `<ul class="wl-hits">${results.slice(0, most).join("")}</ul>${results.length > MATCH_ROWS ? `<p class="wl-more"><button class="btn sm" type="button" data-wl-all aria-expanded="${!!S.allMatches}">${S.allMatches ? "Show fewer" : `Show all ${results.length}`}</button></p>` : ""}` : '<p class="empty">No recent matches.</p>'}`;
        if (painted.get(panel) !== content) {
          panel.innerHTML = content;
          painted.set(panel, content);
        }
      }
      const title = document.getElementById("followingTitle");
      if (title && location.hash.split("/")[0] === "#following" && location.hash.split("/")[1] !== "saved") {
        // The panel under it lists the same stories; followed timelines are counted in it only when nothing else is followed.
        const seen = new Set(chips ? [...hits.wire.map(({ x }) => x.title), ...hits.reg.slice(0, 4).map(({ r }) => r.title), ...hits.moves.map(i => i.title)]
          : selectedTopics.flatMap(id => following.topicEvents(id).filter(event => ts(event.updatedAt || event.firstSeenAt) >= horizon).map(event => event.title)));
        title.textContent = initial ? window.MenaAnswers.watching(0, false) : S.loaded ? window.MenaAnswers.watching(seen.size, true) : "Watchlist";
      }
      // Today shows five at most, each notice or story once; the rest is under Manage.
      const told = new Set(), short = title => (/^UKMTO #\d+/.exec(title) || [title])[0], fresh = [], WATCH_ROWS = 5;
      for (const [title, row] of [...topicRows.map((e, i) => [e.title, rows[i]]), ...hits.moves.map((m, i) => [m.title, rows[topicRows.length + i]]), ...hits.reg.slice(0, 4).map(({ r }, i) => [r.title || "", rows[topicRows.length + hits.moves.length + i]]), ...hits.wire.map(w => [w.x.title, wireRow(w)])])
        if (!told.has(short(title))) { told.add(short(title)); fresh.push(row); }
      rows.splice(0, rows.length, ...fresh.slice(0, WATCH_ROWS));
      const rest = fresh.length - rows.length, watchKey = document.getElementById("lwWatchKey"), keyText = !S.loaded ? "" : fresh.length ? fresh.length + " in 72 hours" : "Nothing in 72 hours";
      if (watchKey && watchKey.textContent !== keyText) watchKey.textContent = keyText;
      html = `${outerWatch ? "" : `<header class="chg-head"><h2 class="chg-h">My watchlist</h2>${S.loaded ? `<span class="chg-count" aria-label="${total} hits">${total}</span>` : ""}
        <span class="chg-actions"><a class="btn sm" href="#following">Edit</a></span></header>`}
        ${following ? `<div class="wl-starters">${initial ? '<p class="chg-note">Follow a topic:</p>' : ""}
          <ul class="wl-list wl-list-inline" aria-label="Topics to follow">${Object.entries(WATCH_TOPICS).map(([id, label]) =>
          `<li>${following.topicButton(id, label)}</li>`).join("")}</ul></div>` : ""}
        ${chips ? `<ul class="wl-list wl-list-inline" aria-label="Watching">${chips}</ul>` : ""}
        ${initial ? "" : !S.loaded ? '<p class="chg-empty">Loading…</p>' : rows.length ? `<ul class="wl-hits">${rows.join("")}</ul>${rest ? `<p class="chg-note"><a href="#following">${rest} more in the last 72 hours</a></p>` : ""}` :
          '<p class="chg-empty">No matching updates in the last 72 hours.</p>'}
        ${alertBlock(S.cur?.alerts || [])}`;
    }
    if (painted.get(mount) === html) return true;
    painted.set(mount, html);
    mount.innerHTML = html;
    mount.classList.add("chg-panel");
    if (focusedTopic) mount.querySelector(`[data-follow-topic="${CSS.escape(focusedTopic)}"]`)?.focus({ preventScroll: true });
    return true;
  }

  function alertVal(a) {
    if (a.v == null) return "Breached";
    if (a.observation) return esc(a.v);
    const num = esc(fmtN(round1(a.v)));
    if (String(a.metric || "").startsWith("scen:") || /%/.test(a.label || "")) return "now " + num + "%";
    return "now " + num;
  }
  function pausedSummary() {
    const n = S.cur.meta.pausedAssessments.length + pausedMarkets.length;
    return n ? n + (n === 1 ? " rule paused" : " rules paused") : "";
  }
  function alertBlock(alerts) {
    if (!S.cur) return "";
    const paused = pausedSummary();
    if (!alerts.length) return `<p class="chg-note">${paused || "No alert thresholds breached"}. <a href="#alerts">Manage alerts</a></p>`;
    return `<div class="wl-alerts"><h3 class="chg-sub">Alerts breached${paused ? " · " + paused : ""}</h3><ul class="wl-hits">${alerts.slice(0, 5).map(a => `<li class="wl-hit" data-kind="alert"><span class="chg-type">Alert</span><a href="#alerts">${esc(a.label)}</a>
      <span class="chg-delta" data-dir="worse">${alertVal(a)}</span><span class="chg-meta">${a.basis ? esc(a.basis) : a.local ? '<span class="chg-prov chg-prov-local">Your rule</span>' : chip("automated", S.cur.meta.alertsAsOf)}</span></li>`).join("")}</ul></div>`;
  }

  /* ---------- digest ---------- */
  const siteUrl = href => (/^https?:/.test(href) ? href : location.href.split("#")[0] + (href.startsWith("#") ? href : "#" + href));

  const digestProv = item => item.type === "scen" && /T\d{2}:/.test(item.prov?.asOf) && ts(item.prov.asOf)
    ? "Automated · " + clockText(item.prov.asOf) : plainProv("automated", item.prov?.asOf);

  function digestModel() {
    const d = S.diff, cur = S.cur;
    const now = Date.now();
    const lines = { changes: [], events: [], next: [], watch: [] };
    for (const i of d.items) {
      const tag = i.prov?.kind === "official" ? " (Official record)" : i.prov?.kind === "local" ? "" : ` (${digestProv(i)})`;
      const vals = i.before !== "" || i.after !== "" ? ` ${i.before !== "" ? i.before + "→" : ""}${i.after}` : "";
      lines.changes.push({ text: `[S${i.severity}] ${i.title}${vals}${tag}`, url: siteUrl(i.url || i.href) });
    }
    const sinceCut = d.cutoff;
    const serverEvents = arr(S.feed?.events).slice(0, 5);
    if (serverEvents.length) {
      for (const e of serverEvents) lines.events.push({ text: `${e.title}${e.sources?.length ? ` (${arr(e.sources).slice(0, 3).join(", ")})` : ""}`, url: safeExt(arr(e.items)[0]) });
    } else {
      const gradeRank = g => ({ A: 3, B: 2, C: 1 })[String(g || "C")[0]] || 0;
      const pool = arr(S.feed?.items).filter(x => ts(x.t) > Math.max(sinceCut, now - 72 * 3600e3));
      pool.sort((a, b) => (Number(b.weight) || 1) - (Number(a.weight) || 1) || gradeRank(b.grade) - gradeRank(a.grade) || ts(b.t) - ts(a.t));
      for (const x of pool.slice(0, 5)) lines.events.push({ text: `${x.title} (${x.source || "source"}${x.grade ? ", " + x.grade : ""})`, url: safeExt(x.url) });
    }
    const horizon = now + 7 * 864e5;
    for (const c of cur.cal.filter(c => ts(c.date) + 864e5 > now && ts(c.date) <= horizon)) {
      lines.next.push({ text: `${dayText(c.date)}: ${c.title} (${plainProv("automated", cur.meta.calAsOf)})`, url: safeExt(c.url) });
    }
    const hits = watchlistHits();
    for (const i of hits.moves) lines.watch.push({ text: `${i.title}${i.before !== "" || i.after !== "" ? " " + (i.before !== "" ? i.before + "→" : "") + i.after : ""} (${digestProv(i)})`, url: siteUrl(i.href) });
    for (const { r } of hits.reg) lines.watch.push({ text: `${r.regulator}: ${r.title} (${plainProv("automated", cur.meta.regAsOf)})`, url: safeExt(r.url) });
    for (const { x } of hits.wire.slice(0, 8)) lines.watch.push({ text: `${x.title} (${x.source || "source"})`, url: safeExt(x.url) });
    for (const a of hits.alerts) lines.watch.push({ text: `Alert breached: ${a.label}${a.basis ? " (" + a.v + ") · " + a.basis : a.v != null ? " (now " + fmtN(round1(a.v)) + ")" : ""}`, url: siteUrl("#alerts") });
    if (pausedSummary()) lines.watch.push({ text: pausedSummary(), url: siteUrl("#alerts") });
    const title = `MENA Monitor digest, ${baselineText(d)}`;
    return { title, generated: clockText(now), lines };
  }

  function digestText() {
    const m = digestModel();
    const block = (head, rows, empty) => [head, ...(rows.length ? rows.map(r => `- ${r.text}${r.url ? "\n  " + r.url : ""}`) : [`- ${empty}`]), ""];
    return [
      m.title, "Generated " + m.generated + ". Desk-derived lines are marked Automated with the date of the underlying run.", "",
      ...block("CHANGES", m.lines.changes, "No material change."),
      ...block("TOP 5 EVENTS", m.lines.events, "No events in the period."),
      ...block("NEXT 7 DAYS", m.lines.next, "No dated items in the next 7 days."),
      ...block("MY WATCHLIST", m.lines.watch, window.MenaWatchlist?.isEmpty?.() ? "Watchlist is empty." : "No hits."),
    ].join("\n");
  }

  function digestHtml() {
    const m = digestModel();
    const sec = (head, rows, empty) => `<h2>${esc(head)}</h2>${rows.length ? `<ul>${rows.map(r => `<li>${esc(r.text)}${r.url ? `<br><a href="${esc(r.url)}">${esc(r.url)}</a>` : ""}</li>`).join("")}</ul>` : `<p>${esc(empty)}</p>`}`;
    return `<!doctype html><html lang="en"><head><meta charset="utf-8"><title>MENA Monitor digest</title>
      <style>body{font:14px/1.35 system-ui,sans-serif;margin:24px;color:#111}h1{font-size:20px}h2{font-size:14px;letter-spacing:.06em;margin:16px 0 6px;border-bottom:1px solid #999}ul{padding-left:16px}li{margin:4px 0}a{color:#111;word-break:break-all;font-size:11px}p{margin:4px 0}</style></head>
      <body><h1>${esc(m.title)}</h1><p>Generated ${esc(m.generated)}. Desk-derived lines are marked Automated with the date of the underlying run.</p>
      ${sec("Changes", m.lines.changes, "No material change.")}${sec("Top 5 events", m.lines.events, "No events in the period.")}${sec("Next 7 days", m.lines.next, "No dated items in the next 7 days.")}${sec("My watchlist", m.lines.watch, "No hits or watchlist is empty.")}</body></html>`;
  }

  async function copyDigest() {
    const text = digestText();
    try { await navigator.clipboard.writeText(text); return true; } catch { /* fall back */ }
    const ta = document.createElement("textarea");
    ta.value = text; ta.setAttribute("readonly", ""); ta.style.cssText = "position:fixed;left:-9999px;top:0";
    document.body.append(ta); ta.select();
    let ok = false;
    try { ok = document.execCommand("copy"); } catch { ok = false; }
    ta.remove();
    return ok;
  }

  function printDigest() {
    const frame = document.createElement("iframe");
    frame.setAttribute("aria-hidden", "true");
    frame.style.cssText = "position:fixed;right:0;bottom:0;width:0;height:0;border:0";
    frame.srcdoc = digestHtml();
    frame.onload = () => {
      try { frame.contentWindow.focus(); frame.contentWindow.print(); } catch { /* ignore */ }
      setTimeout(() => frame.remove(), 2000);
    };
    document.body.append(frame);
  }

  /* ---------- wiring ---------- */
  function render() {
    const a = renderChanges(), b = renderWatchlist();
    if (!a || !b) scheduleMountRetry();
    scanHighlights();
    focusChange();
  }

  /* #overview/changes?event=<id>: a story's "Changes log" link marks its entry (opening the full log if it is folded away). */
  let focusedChange = "";
  function focusChange() {
    const [path, query = ""] = location.hash.slice(1).split("?");
    const id = new URLSearchParams(query).get("event");
    if (path !== "overview/changes" || !/^[A-Za-z0-9_-]{1,40}$/.test(id || "") || !S.cur || focusedChange === location.hash) return;
    const find = () => document.querySelector(`.chg-row[data-key="wire:${CSS.escape(id)}"]`);
    let row = find();
    if (!row && !S.expanded) { S.expanded = true; renderChanges(); row = find(); }
    if (!row) return;
    focusedChange = location.hash;
    document.querySelectorAll(".chg-row.chg-focus").forEach(r => r.classList.remove("chg-focus"));
    row.classList.add("chg-focus");
    setTimeout(() => row.scrollIntoView({ block: "center" }), 60);
  }
  window.addEventListener("hashchange", () => setTimeout(focusChange, 0));

  let retries = 0;
  function scheduleMountRetry() {
    if (retries++ > 20) return;
    setTimeout(() => { if (!document.getElementById("todayChanges") && !document.getElementById("todayWatchlist")) { scheduleMountRetry(); return; } render(); }, 500);
  }

  document.addEventListener("click", async event => {
    const button = event.target.closest("[data-chg-action]");
    if (!button) return;
    const action = button.dataset.chgAction;
    if (action === "reviewed") markReviewed();
    else if (action === "more") { S.expanded = !S.expanded; renderChanges(); }
    else if (action === "digest-copy" && S.cur) {
      const ok = await copyDigest();
      S.announce = ok ? "Digest copied to the clipboard." : "Could not copy the digest. Use Print instead.";
      const live = document.getElementById("chgLive"); if (live) live.textContent = S.announce;
      button.dataset.feedback = ok ? "✓" : "!";
      setTimeout(() => { delete button.dataset.feedback; }, 1800);
    } else if (action === "digest-print" && S.cur) printDigest();
  });

  /* Watchlist highlights: tag wire and event rows whose text matches the watchlist. Styling lives in changes.css. */
  const SCAN_ROOTS = ["feed", "topNews", "todayEvents"];
  let scanQueued = false;
  function scanHighlights() {
    if (scanQueued) return;
    scanQueued = true;
    requestAnimationFrame(() => {
      scanQueued = false;
      const W = window.MenaWatchlist;
      for (const id of SCAN_ROOTS) {
        const root = document.getElementById(id);
        if (!root) continue;
        for (const row of root.querySelectorAll(":scope > li, :scope > * > li, :scope tbody > tr")) {
          const hits = W && !W.isEmpty() ? W.match(row.textContent || "", {}) : [];
          if (hits.length) {
            row.setAttribute("data-watch-hit", [...new Set(hits.map(h => h.label))].join(", "));
          } else if (row.hasAttribute("data-watch-hit")) row.removeAttribute("data-watch-hit");
        }
      }
    });
  }
  const observer = new MutationObserver(scanHighlights);
  function observeRoots() {
    for (const id of SCAN_ROOTS) { const el = document.getElementById(id); if (el && !el.dataset.chgObserved) { el.dataset.chgObserved = "1"; observer.observe(el, { childList: true }); } }
  }

  let timer = 0;
  const refresh = () => { clearTimeout(timer); timer = setTimeout(() => { observeRoots(); load(); }, 250); };
  const rerender = () => { if (S.cur) { S.diff = diff(S.cur, S.seen); emit(); } render(); };

  function start() {
    if (!document.querySelector('link[href^="changes.css"],link[href^="site.css"]')) {
      const link = document.createElement("link");
      link.rel = "stylesheet"; link.href = "changes.css?v=20261211a"; link.onerror = () => link.remove();
      document.head.append(link);
    }
    for (const name of ["mena:desk-updated", "mena:situation-updated", "mena:feed-updated"]) document.addEventListener(name, refresh);
    document.addEventListener("mena:watchlist", rerender);
    document.addEventListener("mena:following-changed", renderWatchlist);
    document.addEventListener("mena:view", () => { observeRoots(); render(); });
    window.addEventListener("storage", event => { if (event.key === SEEN_KEY || event.key === USER_ALERTS_KEY || event.key === null) refresh(); });
    setInterval(() => { if (!document.hidden) refresh(); }, REFRESH_MS);
    document.addEventListener("visibilitychange", () => { if (!document.hidden) refresh(); });
    observeRoots();
    reserveHeight();
    render();
    load();
  }

  /* The change log leads Today and fills in after the page has painted. Reserve the height it took last time on this device, so the
     lead story and map below it do not jump when it arrives. The reservation is released after the first paint with real content. */
  const heightKey = () => "menaChgH." + (collapsedRows() === COLLAPSED_ROWS ? "d" : "m");
  function reserveHeight() {
    const mount = document.getElementById("todayChanges");
    if (!mount) return;
    /* A first visit has no baseline, so the block stays one short line and nothing is reserved. */
    const fallback = lsGet(SEEN_KEY) ? (collapsedRows() === COLLAPSED_ROWS ? 240 : 220) : 0;
    const stored = Number(lsGet(heightKey())) || fallback;
    if (stored) mount.style.minBlockSize = Math.min(Math.max(stored, 64), 480) + "px";
  }
  function rememberHeight(mount) {
    if (!S.loaded || !S.cur) return;
    mount.style.minBlockSize = "";
    const h = Math.round(mount.getBoundingClientRect().height);
    if (h > 0) lsSet(heightKey(), h);
  }

  window.MenaChanges = {
    items: () => structuredClone(S.diff?.items || []), count: () => S.diff?.items.length || 0,
    syncMarketAlerts, markReviewed, baseline, restoreBaseline, reviewedAt, refresh: load, digestText, isReady: () => S.loaded, setAbove,
  };

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start, { once: true });
  else start();
})();
