/* So what: a deterministic join from one event to the theatre, the scenario indicators it touches,
   the countries and markets exposed, and the next dated trigger. Everything here is computed in the
   browser from data/desk.json (scenarios, profiles) and the calendars; nothing is invented. An optional
   model-drafted note (ai_drafts.py `implications`) is shown only after its picks check out against the desk. */
(() => {
  "use strict";
  if (window.MenaImplications) return;

  const esc = v => String(v ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
  const validUrl = raw => {
    try {
      const u = new URL(raw);
      return u.protocol === "https:" && !u.username && !u.password ? u.href : "";
    } catch { return ""; }
  };
  const link = (label, url) => validUrl(url) ?
    `<a href="${esc(validUrl(url))}" target="_blank" rel="noopener">${esc(label)}</a>` : esc(label);

  // Voice handling at render time: desk text says "Desk assessment by Claude", which reads as a human desk.
  const baseVoice = text => String(text ?? "")
    .replace(/\bDesk assessment by Claude from the cited sources\b/gi, "Automated assessment from cited sources")
    .replace(/\bdesk assessment\b/gi, m => (m[0] === "D" ? "Automated assessment" : "automated assessment"))
    .replace(/\bDesk \(Claude\)/g, "Automated analysis")
    .replace(/\bdesk judg(e)?ment\b/gi, m => (m[0] === "D" ? "Automated judgment" : "automated judgment"));

  // Delegates to the shared window.MenaVoice (index.html) when present, so desk wording is rewritten once.
  const voice = text => {
    const out = baseVoice(text);
    try { if (typeof window.MenaVoice === "function") return String(window.MenaVoice(out) ?? out); } catch {}
    return out;
  };

  /* All day maths uses the Asia/Dubai calendar day, not the UTC date. */
  const dayFmt = new Intl.DateTimeFormat("en-GB", {day:"numeric", month:"short", timeZone:"Asia/Dubai"});
  const isoFmt = new Intl.DateTimeFormat("en-CA", {year:"numeric", month:"2-digit", day:"2-digit", timeZone:"Asia/Dubai"});
  const isoDay = value => {
    const t = Date.parse(value);
    return Number.isFinite(t) ? isoFmt.format(t) : "";
  };
  const shortDay = value => { const t = Date.parse(value); return Number.isFinite(t) ? dayFmt.format(t) : ""; };

  // Visible provenance chips are retired (see Methodology, Provenance); the section keeps data-prov.
  const chip = () => "";

  /* ---------- data ---------- */
  const loadJson = async path => {
    try {
      if (window.menaSiteJson) return await window.menaSiteJson(path, {maxAgeMs:300000});
      const r = await fetch(path, {signal:AbortSignal.timeout(9000)});
      return r.ok ? await r.json() : null;
    } catch { return null; }
  };
  let deskPromise, deskAt = 0;
  const loadContext = () => {
    if (deskPromise && Date.now() - deskAt < 300000) return deskPromise;
    deskAt = Date.now();
    deskPromise = (async () => {
      const [desk, cal, regional, impactRules] = await Promise.all([
        loadJson("data/desk.json"), loadJson("data/calendar.json"), loadJson("data/calendar-regional.json"),
        loadJson("data/impact-rules.json")]);
      applyRules(impactRules);
      const cols = desk?.cols || {};
      const pairs = key => Object.fromEntries((Array.isArray(cols[key]) ? cols[key] : []).filter(r => Array.isArray(r) && r[1]));
      // The live page may already hold a fresher scenario set than the file.
      const scen = {...pairs("scenarios"), ...(window.menaScenarioSnapshot?.() || {})};
      const calendar = [...(Array.isArray(cal?.items) ? cal.items : []), ...(Array.isArray(regional) ? regional : regional?.items || [])];
      const profiles = window.MenaCountryRisk?.profileViews?.(cols.profiles) ??
        Object.fromEntries(Object.entries(pairs("profiles")).filter(([,p]) =>
          p.review?.status !== "Evidence withdrawn pending review" && fresh(p.assessedAt ?? p.asOf, 30 * 24)));
      return {ok:Boolean(desk) || Object.keys(scen).length > 0, scen, profiles, calendar, asOf:desk?.asOf};
    })();
    return deskPromise;
  };

  /* ---------- the join ---------- */
  /* The keyword rules live in data/impact-rules.json, shared with the collector (scripts/news_index.py), so the
     page and the published story index agree. Until the file loads there are no indicator rules and no oil test. */
  let RE_OIL = /(?!)/;
  let IND_RULES = [];
  let CAL_FAMILY = {};
  const rx = source => { try { return new RegExp(source, "i"); } catch { return null; } };
  function applyRules(doc) {
    if (!doc || doc.version !== 1) return;
    RE_OIL = rx(doc.oil) || RE_OIL;
    IND_RULES = (Array.isArray(doc.indicators) ? doc.indicators : [])
      .map(r => ({scn:r.set, name:rx(r.name), text:rx(r.text)})).filter(r => r.name && r.text);
    CAL_FAMILY = doc.calendarFamily && typeof doc.calendarFamily === "object" ? doc.calendarFamily : {};
  }
  const SCOPE_THEATRE = {hormuz:"hormuz", redsea:"redsea", sanctions:"sanctions"};
  const STATUS_RANK = {red:0, amber:1, green:2};
  const STOP = new Set("the and for with that this from have has had into over after before about will would could their there which while were been being than then also more most some such only other under again against between through during without within".split(" "));
  const tokens = text => new Set(String(text || "").toLowerCase().match(/[a-z]{5,}/g)?.filter(w => !STOP.has(w)) || []);

  const todayStr = () => isoFmt.format(new Date());
  const daysUntil = day => Math.round((Date.parse(day) - Date.parse(todayStr())) / 864e5);
  const when = day => {
    const n = daysUntil(day);
    return n === 0 ? "today" : n === 1 ? "tomorrow" : n > 1 ? `in ${n} days` : `${-n} days ago`;
  };
  const mid = range => Array.isArray(range) && range.length === 2 && range.every(Number.isFinite) && range[0] <= range[1] ? range[0]/2 + range[1]/2 : null;
  const num = n => !Number.isFinite(n) ? "n/a" : Number.isInteger(n) ? String(n) : Math.abs(n) >= 100 ? String(Math.round(n)) : Math.abs(n) >= 10 ? n.toFixed(1).replace(/\.0$/, "") : n.toFixed(1);

  /* Prices keep two decimals, so a figure here reads the same as it does in Markets. */
  const price = v => {
    const n = window.MenaObservations?.price ? window.MenaObservations.price(v) : typeof v === "string" && v.trim() ? Number(v) : v;
    return Number.isFinite(n) ? (Number.isInteger(n) ? String(n) : n.toFixed(2)) : "";
  };

  function theatreOf(input) {
    const scope = input.scope && SCOPE_THEATRE[input.scope] || input.theatre || "";
    return scope;
  }
  function scenarioFor(theatre, text) {
    if (theatre === "sanctions") return /\b(?:iran|iranian|irgc|hormuz|tehran)\b/i.test(text) ? "iran" : "";
    return window.MenaTaxonomy?.theatre(theatre)?.scenario || "";
  }

  function pickIndicators(set, scn, text) {
    // Automated rewrites wrote seen, watch and absent before 23 Dec 2026; read them as the red, amber, green scale.
    const scale = {seen:"red", watch:"amber", absent:"green"};
    const all = Array.isArray(set?.indicators) ? set.indicators.filter(i => i && typeof i.name === "string")
      .map(i => scale[i.status] ? {...i, status:scale[i.status]} : i) : [];
    const hit = all.filter(ind => {
      const rule = IND_RULES.find(r => r.scn === scn && r.name.test(ind.name));
      return rule && rule.text.test(text);
    });
    const order = rows => rows.sort((a, b) => (STATUS_RANK[a.status] ?? 3) - (STATUS_RANK[b.status] ?? 3));
    if (hit.length) return {rows:order(hit).slice(0, 3), specific:true};
    // Nothing matched: say so, and show only what is nearest its threshold in this set.
    return {rows:order(all.filter(i => i.status === "red" || i.status === "amber")).slice(0, 2), specific:false};
  }

  function pickSignposts(set, text) {
    const t = tokens(text), out = [];
    for (const c of Array.isArray(set?.cases) ? set.cases : []) {
      for (const dir of ["raise", "lower"]) {
        for (const line of Array.isArray(c[dir]) ? c[dir] : []) {
          const shared = [...tokens(line)].filter(w => t.has(w));
          if (shared.length >= 3) out.push({dir, line, case:c.name, prob:c.prob, score:shared.length});
        }
      }
    }
    return out.sort((a, b) => b.score - a.score).slice(0, 2);
  }

  function fresh(stamp, hours) {
    const age = Date.now() - Date.parse(stamp);
    return age >= 0 && age <= hours * 3600000;
  }

  const levelOf = value => String(value || "").split(/\s*[:—–-]\s*|\s{2,}/)[0].trim().toLowerCase();
  function pickExposure(profiles, input, theatre, text) {
    const keys = [];
    if (theatre === "hormuz") keys.push("hormuz");
    if (theatre === "redsea") keys.push("redsea");
    if (RE_OIL.test(text)) keys.push("oilPrice");
    const rank = {high:0, medium:1, moderate:1, low:2};
    const groups = keys.map(key => {
      const wanted = [];
      for (const [iso, p] of Object.entries(profiles)) {
        const ev = p.exposureEvidence?.[key], detail = p.exposure?.[key], level = levelOf(detail);
        if (!fresh(ev ? ev.basisAt : p.assessedAt || p.asOf, 30 * 24) || ["withdrawn", "unavailable"].includes(ev?.status)) continue;
        if (!(key === "oilPrice" ? ["hurt","benefits","mixed"] : ["high","medium","moderate"]).includes(level)) continue;
        const qualifier = ev?.status === "carried" ? "carried forward" :
          ev?.status === "cited" && Array.isArray(ev.refs) && ev.refs.some(ref => validUrl(ref?.url)) ? "" : "uncited";
        wanted.push({iso, name:p.name, level, detail, qualifier});
      }
      wanted.sort((a, b) => (rank[a.level] ?? 3) - (rank[b.level] ?? 3) || a.iso.localeCompare(b.iso));
      return {key, rows:wanted};
    }).filter(g => g.rows.length);
    // Countries the event itself names: collected tags when the feed has them, else the profile keywords.
    const named = new Set((Array.isArray(input.countries) ? input.countries : []).map(c => String(c).toUpperCase()).filter(c => Object.hasOwn(profiles,c)));
    if (!Array.isArray(input.countries)) for (const [iso, p] of Object.entries(profiles)) {
      for (const kw of (p.keywords || []).concat(p.name || [])) {
        if (kw.length < 4) continue;
        try { if (new RegExp("(?<![\\p{L}])" + kw.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + "(?![\\p{L}])", "iu").test(text)) { named.add(iso); break; } } catch {}
      }
    }
    return {groups, named:[...named].slice(0, 8)};
  }

  // Only a complete, current distribution can support a weighted midpoint.
  function checkedSet(set) {
    if (!set) return null;
    const cases = Array.isArray(set.cases) ? set.cases : [];
    const valid = cases.length === 3 && ["base","esc","settle"].every(id => cases.some(c => c?.id === id))
      && cases.every(c => c.name && Number.isFinite(c.prob) && c.prob >= 0 && c.prob <= 100)
      && Math.abs(cases.reduce((sum,c) => sum + c.prob, 0) - 100) < 1e-6;
    const oddsOk = valid && fresh(set.assessedAt || set.asOf, 48);
    const impactOk = oddsOk && fresh(set.textAssessedAt, 7 * 24);
    return {...set, oddsOk, impactOk, cases:cases.filter(Boolean).map(c => ({...c,
      prob:oddsOk ? c.prob : null, impact:impactOk ? c.impact : null}))};
  }

  function pickMarkets(set, theatre, text) {
    if (!Array.isArray(set?.ranges?.rows)) return null;
    const asset = theatre === "redsea" ? /./ : theatre === "sanctions" ? /brent|pound/i : /brent|jkm|lng|war-risk|premium/i;
    const extra = /egypt|pound/i.test(text) ? /pound/i : null;
    const ranges = set.ranges.rows.filter(r => typeof r?.asset === "string");
    let rows = ranges.filter(r => !/gdp/i.test(r.asset) && (asset.test(r.asset) || extra?.test(r.asset)));
    if (RE_OIL.test(text) || /\bbrent\b/i.test(text)) rows = ranges.filter(r => /brent/i.test(r.asset)).concat(rows.filter(r => !/brent/i.test(r.asset)));
    rows = [...new Map(rows.map(r => [r.asset, r])).values()].slice(0, 4);
    const cases = Array.isArray(set.cases) ? set.cases : [];
    const prob = id => cases.find(c => c.id === id)?.prob;
    const out = rows.map(r => {
      let sum = 0;
      for (const id of ["base", "esc", "settle"]) {
        const m = mid(r[id]), p = prob(id);
        if (m == null || !Number.isFinite(p)) { sum = null; break; }
        sum += m * (p / 100);
      }
      /* Brent shows the one site-wide figure (front-month futures) once it has loaded, not the desk's own mark. */
      const ref = /^brent/i.test(r.asset) ? window.MenaBrentRef?.() : null;
      return {asset:r.asset, unit:r.unit, now:ref ? ref.value : r.now, nowNote:ref ? ref.note : r.nowNote, esc:set.oddsOk && mid(r.esc) != null ? r.esc : null, escProb:prob("esc"),
        weighted:Number.isFinite(sum) ? sum : null, base:r.base, settle:r.settle};
    });
    const esc = cases.find(c => c.id === "esc");
    return out.length ? {rows:out, note:set.ranges.note, escName:esc?.name, escProb:esc?.prob, impact:esc?.impact || null} : null;
  }

  function pickTriggers(ctx, set, scn, theatre, text = "") {
    const today = todayStr(), out = [];
    for (const d of Array.isArray(set?.keyDates) ? set.keyDates : []) {
      if (/^\d{4}-\d{2}-\d{2}$/.test(d?.date) && d.date >= today && d.label)
        out.push({date:d.date, label:voice(d.label), source:"scenario", scenario:set.title, asOf:set.asOf});
    }
    const family = CAL_FAMILY[theatre] || [theatre], about = tokens(text);
    for (const c of ctx.calendar) {
      const end = c.endDate || c.date;
      if (!c?.title || !/^\d{4}-\d{2}-\d{2}$/.test(c.date || "") || end < today) continue;
      if (!family.includes(c.theatre) || /cancel|postpon/i.test(c.status || "")) continue;
      // A neighbouring theatre's date counts only when it is about the same thing: a UAE tax rule is no trigger for the war in Iran.
      const shared = [...tokens(c.title)].filter(w => about.has(w)).length;
      if (c.theatre !== theatre && shared < 2) continue;
      out.push({date:c.date < today ? today : c.date, label:c.title + (c.endDate && c.endDate !== c.date ? ` (to ${shortDay(c.endDate)})` : ""),
        source:"calendar", url:c.url, publisher:c.source, status:c.status, shared});
    }
    const seen = new Set();
    // Scenario key dates are the substantive triggers; calendar entries follow, each listed once.
    const unique = out.filter(t => { const k = t.date + "|" + t.label.toLowerCase(); return seen.has(k) ? false : (seen.add(k), true); });
    const order = (a, b) => a.date.localeCompare(b.date);
    const keyDates = unique.filter(t => t.source === "scenario").sort(order);
    const cal = unique.filter(t => t.source === "calendar" && daysUntil(t.date) <= 14).sort(order);
    return keyDates.length ? [...keyDates.slice(0, 2), ...cal.slice(0, 1)] : cal.slice(0, 3);
  }

  // The model's optional picks are accepted only when they resolve to real desk items.
  function adoptModel(assessment, set, profiles, triggers) {
    const m = assessment?.implications;
    if (!m || typeof m !== "object") return null;
    const res = {note:null, indicator:null, countries:[], trigger:null};
    const note = m.note;
    if (note && typeof note.text === "string" && note.text.trim() && note.text.length <= 450 && Array.isArray(note.refs) && note.refs.length)
      res.note = {text:note.text.trim(), refs:note.refs.map(String)};
    if (!res.note) return null;
    const ind = (set?.indicators || []).find(i => i.name === m.indicator);
    if (ind) res.indicator = ind;
    res.countries = (Array.isArray(m.countries) ? m.countries : []).filter(c => profiles[c]).slice(0, 6);
    const tr = triggers.find(t => t.date === m.trigger?.date && t.label.startsWith(String(m.trigger?.label || "").slice(0, 20)));
    if (tr) res.trigger = tr;
    return res;
  }

  async function compute(input = {}) {
    /* Wait briefly for the daily price feeds, so a story does not print the desk's older mark first. */
    if (window.MenaPricesReady) await Promise.race([Promise.resolve(window.MenaPricesReady).catch(() => {}), new Promise(done => setTimeout(done, 1500))]);
    const ctx = await loadContext();
    const theatre = theatreOf(input);
    const text = [input.title, input.text].filter(Boolean).join(" ");
    const model = {theatre, input, ok:ctx.ok, asOf:null, empty:true};
    if (!ctx.ok) return model;
    const scn = scenarioFor(theatre, text), set = scn ? checkedSet(ctx.scen[scn]) : null;
    model.scn = scn;
    model.set = set;
    model.asOf = set?.asOf || ctx.asOf;
    if (set) {
      const ind = pickIndicators(set, scn, text);
      model.indicators = ind.rows;
      model.indicatorsSpecific = ind.specific;
      model.signposts = pickSignposts(set, text);
      model.markets = pickMarkets(set, theatre, text);
    }
    const exp = pickExposure(ctx.profiles, input, theatre, text);
    model.exposure = exp.groups;
    model.named = exp.named.map(iso => ({iso, name:ctx.profiles[iso]?.name || iso}));
    model.profilesAsOf = Object.values(ctx.profiles)[0]?.asOf;
    model.triggers = pickTriggers(ctx, set, scn, theatre, text).slice(0, 3);
    model.model = adoptModel(input.assessment, set, ctx.profiles, model.triggers);
    if (model.model?.indicator && !model.indicators?.includes(model.model.indicator)) model.indicators = [...(model.indicators || []), model.model.indicator].slice(0, 4);
    model.empty = !(model.indicators?.length || model.exposure.length || model.named.length || model.markets || model.triggers.length || model.model);
    return model;
  }

  /* ---------- render ---------- */
  /* Theatre names come from taxonomy.js (data/taxonomy.json) so they match the card, rail, map and TV. Sanctions is a topic, not a theatre. */
  const THEATRE_LABEL = new Proxy({sanctions:"Gulf sanctions"}, {get:(own, id) => own[id] || window.MenaTaxonomy?.theatre(id)?.name || undefined});
  /* The scenario set (and indicator) a line names, as the Analysis route that opens it. */
  const scnHref = (set, indicator) => (/^[a-z][a-z0-9-]{1,30}$/.test(String(set || "")) ? "#scenarios?set=" + set + (indicator ? "&indicator=" + encodeURIComponent(indicator) : "") : "#scenarios");
  const row = (label, body, key) => `<div class="impl-row" data-impl="${key}"><dt>${label}</dt><dd>${body}</dd></div>`;

  const METHOD = "Linked by fixed keyword rules from the automated scenario sets, country profiles and calendars. Not reviewed by a person.";
  // Model notes cite report ids in square brackets; they mean nothing to a reader.
  const stripIds = text => String(text ?? "").replace(/\s*\[[0-9a-f]{16,}\]/gi, "").trim();

  // fold: event page. Touches, next trigger and the note stay visible; exposure and markets sit in a nested details.
  function html(m, {fold = false} = {}) {
    // In the story reader the section already has its heading.
    const heading = fold ? "" : `<h2 class="impl-h">So what ${m?.ok ? chip(m.asOf, {method:METHOD}) : ""}</h2>`;
    const touched = m?.indicatorsSpecific !== false && m?.indicators?.length || m?.signposts?.length;
    // A story that meets no indicator says so by saying nothing: the nearest thresholds and exposures belong to Scenarios and Exposure.
    if (fold && m?.ok && !touched && !m.model?.note) {
      const own = (m.triggers || []).filter(t => t.shared >= 2);
      if (!own.length) return "";
      m = {...m, triggers:own, indicators:[], signposts:[], set:null, exposure:[], named:[], markets:null};
    }
    if (fold && m?.ok && m.indicatorsSpecific === false) m = {...m, indicators:[]};
    if (!m?.ok) return `<section class="impl" data-implications="unavailable">${heading}<p class="mute">Implications unavailable: the automated scenario data did not load.</p></section>`;
    const rows = [];
    const th = m.theatre && THEATRE_LABEL[m.theatre];
    const touches = [];
    if (m.indicators?.length) {
      touches.push(...m.indicators.map(i => {
        const status = ["red", "amber", "green"].includes(i.status) ? i.status : "none";
        return `<span class="impl-ind"><span class="impl-dot" data-status="${status}" aria-hidden="true"></span>${esc(m.scn === "iran" ? "Iran war" : m.scn === "redsea" ? "Red Sea" : "Scenario")} › <a href="${esc(scnHref(m.scn, i.name))}"><strong>${esc(i.name)}</strong></a> `
          + `(${esc(status === "none" ? "status n/a" : status)}${i.threshold && !fold ? ", threshold " + esc(voice(i.threshold)) : ""}) ${validUrl(i.source) ? `<span class="impl-src">${link("source", i.source)}</span>` : ""}</span>`;
      }));
      if (m.indicatorsSpecific === false) touches.unshift('<span class="mute">No indicator matches this report; nearest to threshold in the set:</span>');
    }
    if (m.signposts?.length) touches.push(...m.signposts.map(s =>
      `<span class="impl-sign">${s.dir === "raise" ? "Would raise" : "Would lower"} <strong>${esc(s.case)}</strong>${Number.isFinite(s.prob) ? ` (${esc(s.prob)}%)` : ""}: ${esc(s.line)}</span>`));
    if (m.set && !fold) touches.push(`<span class="impl-src"><a href="${esc(scnHref(m.scn))}">${esc(voice(m.set.title || "Scenario set"))}</a>${th && m.theatre !== "sanctions" ? ` · <a href="#theatres/${esc(m.theatre)}">${esc(th)} theatre</a>` : ""}</span>`);
    else if (!m.set && !fold && th && !/sanctions/.test(m.theatre)) touches.push(`<span class="impl-src"><a href="#theatres/${esc(m.theatre)}">${esc(th)} theatre</a> · no scenario set covers it</span>`);
    if (m.set) {
      const condition = window.scenarioCondition?.(m.set) || (m.scn === "redsea" ? "Conditional on the Iran base case" : "");
      if (condition) touches.push(esc(condition));
      if (!m.set.oddsOk) touches.push("Outdated or unavailable forecast. Odds and projections withheld.");
      else if (!m.set.impactOk) touches.push("Outdated or undated sector impacts withheld.");
    }
    const touchRow = row(fold ? "Scenario" : "Touches", touches.length ? touches.map(t => `<div>${t}</div>`).join("") : '<span class="mute">No scenario indicator is linked to this event by the automated rules.</span>', "touches");
    // In the story reader an event that touches nothing says so by leaving the row out.
    if (!fold || m.indicators?.length && m.indicatorsSpecific !== false || m.signposts?.length || m.set) rows.push(touchRow);

    const exp = [];
    for (const g of m.exposure) {
      const label = g.key === "hormuz" ? "Hormuz" : g.key === "redsea" ? "Red Sea" : "Oil price";
      const shown = g.rows.slice(0, 8);
      const route = g.key === "oilPrice" ? "" : "&amp;route=" + g.key;
      exp.push(`<div><strong>${label}:</strong> ${shown.map(r =>
        `<a href="#exposure?country=${encodeURIComponent(r.iso)}${route}" class="impl-cc" data-level="${esc(r.level)}" title="${esc(r.name + ": " + r.detail)}">${esc(r.iso)} ${esc(r.level)}${r.qualifier ? " · " + esc(r.qualifier) : ""}</a>`).join(" ")}`
        + `${g.rows.length > shown.length ? ` <span class="mute">+${g.rows.length - shown.length} more</span>` : ""}</div>`);
    }
    // The reader lists the story's countries as links of their own.
    if (m.named.length && !fold) exp.push(`<div><strong>Linked in coverage:</strong> ${m.named.map(n => `<a href="#exposure?country=${encodeURIComponent(n.iso)}" class="impl-cc" title="${esc(n.name)}">${esc(n.iso)}</a>`).join(" ")}</div>`);
    if (m.model?.countries?.length) exp.push(`<div class="mute">Model note also names ${m.model.countries.map(esc).join(", ")}</div>`);
    const foldRows = [];
    const addFold = r => (fold ? foldRows : rows).push(r);
    if (exp.length) addFold(row("Exposed", exp.join(""), "exposed"));

    if (m.markets) {
      const body = m.markets.rows.map(r => {
        const range = Array.isArray(r.esc) ? `escalation ${num(r.esc[0])}–${num(r.esc[1])}${Number.isFinite(r.escProb) ? ` (${esc(r.escProb)}%)` : ""}` : "";
        return `<div class="impl-mkt"><strong>${esc(r.asset)}</strong> <span class="mute">${esc(r.unit || "")}</span> ${price(r.now) ? "reference " + price(r.now) : "latest reading unavailable"}${r.nowNote ? ` <span class="mute">(${esc(r.nowNote)})</span>` : ""}`
          + `${range ? " · " + range : ""}${r.weighted != null ? ` · case-weighted midpoint ${num(r.weighted)}` : ""}</div>`;
      }).join("");
      const impact = m.markets.impact ? `<details class="impl-more"><summary>If ${esc(m.markets.escName || "escalation")}${Number.isFinite(m.markets.escProb) ? ` (${esc(m.markets.escProb)}%)` : ""}: sector impacts</summary><ul>${
        Object.entries(m.markets.impact).map(([k, v]) => `<li><strong>${esc(k)}</strong> ${esc(v)}</li>`).join("")}</ul></details>` : "";
      addFold(row("Markets", body + impact, "markets"));
    }

    if (m.triggers.length) {
      const [first, ...rest] = m.triggers;
      const one = t => `<span class="impl-date">${esc(shortDay(t.date))}</span> ${esc(t.label)} <span class="mute">(${when(t.date)})</span> `
        + (t.source === "calendar" ? `<span class="impl-src">${link(t.publisher || "calendar", t.url)}${t.status ? " · " + esc(t.status) : ""}</span>`
          : `<span class="impl-src">Scenario key date · <a href="#scenarios">${esc(voice(t.scenario || "scenario"))}</a></span>`);
      rows.push(row("Next trigger", `<div>${one(first)}</div>${fold ? "" : rest.map(t => `<div class="mute">${t.source === "calendar" ? "Also dated" : "Then"}: ${one(t)}</div>`).join("")}`, "next"));
    } else if (!fold) rows.push(row("Next trigger", '<span class="mute">No dated trigger on file for this theatre.</span>', "next"));

    const table = fold && !touched ? "" : consequenceTable(m, th);
    const note = m.model?.note;
    const reports = m.input?.reports || {};
    const noteHtml = note ? `<p class="impl-note">${esc(stripIds(note.text))} ${note.refs.map(id => reports[id] ? link(reports[id].publisher || "source", reports[id].url) : "").filter(Boolean).join(" · ")}</p>` : "";
    const foldHtml = foldRows.length || fold && table ? `<details class="impl-more impl-fold"><summary>Thresholds, exposed countries and prices</summary>${table}${foldRows.length ? `<dl class="impl-rows">${foldRows.join("")}</dl>` : ""}</details>` : "";
    if (fold && !table && !rows.length && !noteHtml && !foldHtml) return "";
    return `<section class="impl" data-implications="ready" data-prov="automated">${heading}${fold ? "" : table}<dl class="impl-rows">${rows.join("")}</dl>${noteHtml}${foldHtml}</section>`;
  }

  /* The event against the standing assessment: each affected issue, what a reader needs to know about it now, and
     what would justify changing the assessment. "No assessment change" is a valid outcome and is said plainly. */
  function consequenceTable(m, theatreLabel) {
    const rows = [];
    const specific = m.indicatorsSpecific !== false;
    for (const i of (specific ? m.indicators || [] : [])) {
      const status = ["red", "amber", "green"].includes(i.status) ? i.status : "";
      rows.push([`${m.scn === "iran" ? "Iran war" : m.scn === "redsea" ? "Red Sea" : "Scenario"}: ${i.name}`,
        status ? `The indicator stands at ${status}.` : "The indicator has no current status.",
        i.threshold ? `It crosses its threshold: ${voice(i.threshold)}.` : "A confirmed move on this indicator."]);
    }
    for (const sp of m.signposts || []) rows.push([`${sp.case}${Number.isFinite(sp.prob) ? ` (${sp.prob}%)` : ""}`,
      `This event bears on whether the case ${sp.dir === "raise" ? "becomes more" : "becomes less"} likely.`, `Confirmed: ${sp.line}`]);
    if (theatreLabel && m.theatre !== "sanctions") rows.push([`${theatreLabel} theatre level`,
      m.set ? "Whether the theatre's risk level moves." : "Whether the theatre's risk level moves. No scenario set covers this theatre yet.",
      "Confirmed escalation or de-escalation beyond what the current level already assumes."]);
    const next = (m.triggers || [])[0];
    if (next) rows.push([next.label, `A dated decision point on ${shortDay(next.date)} (${when(next.date)}).`, "The decision itself, once announced."]);
    if (!rows.length) return "";
    const touched = specific ? (m.indicators || []).length + (m.signposts || []).length : 0;
    const verdict = touched
      ? `<p class="impl-verdict" data-change="watch"><strong>Assessment:</strong> under review. This event touches ${touched === 1 ? "one standing indicator or signpost" : "standing indicators or signposts"}; the assessment changes only if the right-hand column is met.</p>`
      : `<p class="impl-verdict" data-change="none"><strong>Assessment:</strong> no change. This event does not meet any scenario indicator or signpost on its own.</p>`;
    const body = `<div class="impl-table-wrap"><table class="impl-table"><thead><tr><th scope="col">Affected issue</th><th scope="col">What you need to know</th><th scope="col">What would justify an update</th></tr></thead><tbody>${
      rows.map(r => `<tr>${r.map((c, k) => k ? `<td>${esc(c)}</td>` : `<th scope="row">${esc(c)}</th>`).join("")}</tr>`).join("")}</tbody></table></div>`;
    return verdict + body;
  }

  async function fill(el, input, opts) {
    if (!el) return;
    el._implInput = input;
    el._implOpts = opts;
    const token = el._implToken = (el._implToken || 0) + 1;
    const model = await compute(input).catch(() => ({ok:false}));
    if (el._implToken !== token) return;
    el.innerHTML = html(model, opts);
    el.dataset.implFilled = model.ok ? (model.empty ? "empty" : "ready") : "unavailable";
    document.dispatchEvent(new CustomEvent("mena:implications-filled", {detail:{el}}));
  }
  document.addEventListener("mena:desk-updated", () => { deskPromise = null; });

  window.MenaImplications = {compute, html, fill, voice, chip, loadContext, applyRules, indicatorRules: () => IND_RULES};
  document.dispatchEvent(new Event("mena:implications-ready"));
})();
