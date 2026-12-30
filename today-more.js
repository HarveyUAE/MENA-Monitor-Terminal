/* The panels under the first screen of Today: theatres off the map, new sanctions listings, the daily brief and rules breached.
   Nothing here repeats the first screen. Market prices, What changed and Coming up are drawn by their own modules. */
(() => {
  "use strict";
  let C = {};   // the page's own data and helpers, handed over at each drawing
  const $ = id => document.getElementById(id), list = v => Array.isArray(v) ? v : [];
  const put = (id, html) => { const el = $(id); if (el && el.dataset.h !== html) { el.innerHTML = html; el.dataset.h = html; } return el; };
  const text = (id, value) => { const el = $(id); if (el && el.textContent !== value) el.textContent = value; };
  const key = (id, figure, more) => put(id, figure ? `<b>${esc(figure)}</b>${more ? `<span>. ${esc(more)}</span>` : ""}` : "");   // a closed phone row shows the figure only
  const esc = v => String(v ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;"})[c]);
  const DAY = 864e5, day = at => new Date(at).toLocaleDateString("en-GB", {day:"numeric", month:"short", timeZone:"Asia/Dubai"});
  const first = value => { const s = String(value || "").trim(), m = /^.{40,}?[.!?](?=\s+[A-Z])/.exec(s); return m ? m[0] : s; };
  // The map covers the Gulf, Iran, Iraq and Yemen. These are the rest.
  const OFF_MAP = ["levant", "lebanon", "sudan", "turkey", "libya", "nile"];

  function theatres() {
    const rows = OFF_MAP.map(id => ({id, t: C.lvl(id), n: C.lv(id)})).sort((a, b) => b.n - a.n || (Date.parse(b.t.changedAt) || 0) - (Date.parse(a.t.changedAt) || 0));
    const known = rows.filter(r => r.n), stale = window.MenaProv?.stale("snapshot", C.regionalStamp()) === "dated";
    key("lwElseKey", !known.length ? "" : `${known.filter(r => r.n >= 4).length} of ${known.length} at 4 or 5`, known.length ? `${stale ? "Last assessed" : "Assessed"} ${day(C.regionalStamp())}` : "");
    put("lwElse", !known.length ? `<li class="empty">${esc(stale ? `No current levels. The last assessment, on ${day(C.regionalStamp())}, is more than three days old.` : C.menaDeskNone("No assessment of these theatres."))}</li>` : rows.map(({id, t, n}) => {
      const was = Number(t.prev), at = Date.parse(t.changedAt), moved = was && was !== n && Date.now() - at < 7 * DAY;
      const since = moved ? `${n > was ? "Up" : "Down"} from ${was} on ${day(at)}` : Number.isFinite(at) ? `Since ${day(at)}` : "";
      return `<li><a href="#theatres/${id}"><b class="lw-lv" style="background:var(--lv${n || 0}, var(--soft));color:var(--lv${n || 0}-ink, var(--ink))">${n || "–"}<span class="sr-only"> of 5</span></b><strong>${esc(MenaTaxonomy.short(id))}</strong><span class="lw-word">${n ? esc(C.RN[n]) : "Not assessed"}</span><small>${esc(since)}</small><span class="lw-line">${esc(first(t.line))}</span></a></li>`;
    }).join(""));
  }

  const OP = {listed:"Listed", removed:"Removed", amended:"Program changed"}, KIND = {individual:["person", "people"], entity:["organization", "organizations"], vessel:["ship", "ships"], aircraft:["aircraft", "aircraft"], unspecified:["name", "names"]};
  const place = new Intl.DisplayNames(["en"], {type:"region", fallback:"code"}), country = c => { try { return place.of(c); } catch { return c; } };
  const GULF = ["AE", "SA", "QA", "KW", "BH", "OM"];
  /** The three countries with most names, then every Gulf state named, then how many more. */
  function places(counts) {
    const rows = Object.entries(counts || {}).sort((a, b) => b[1] - a[1] || GULF.includes(b[0]) - GULF.includes(a[0])), shown = rows.filter(([c], i) => i < 3 || GULF.includes(c)), more = rows.length - shown.length;
    return shown.map(([c, n]) => `${country(c)} ${n}`).join(", ") + (more ? ` and ${more} more` : "");
  }
  let records = null, near = null, asked = 0;
  function sanctions() {
    if (Date.now() - asked > 15 * 6e4 && !document.hidden && C.curView() === "overview") {
      asked = Date.now();
      Promise.all([window.menaSiteJson("data/official-records.json").catch(() => null), window.menaSiteJson("data/listed-ships.json").catch(() => null)])
        .then(([a, b]) => { if (a?.sanctions?.lists) records = a.sanctions; else if (!records) records = false; if (b?.version === 2) near = b; sanctions(); });
    }
    if (records === null) return;
    if (!records) { put("lwSanctions", '<li class="empty">The sanctions lists could not be loaded.</li>'); return; }
    // Five batches, and the rest of the last day shown, so no batch of a day is left out without a word.
    const all = list(records.groups).filter(g => OP[g?.op]).sort((a, b) => String(b.date).localeCompare(String(a.date))), rows = all.filter((g, i) => i < 5 || g.date === all[4].date), left = all.length - rows.length;
    const late = Object.values(records.lists).filter(l => !(Date.now() - Date.parse(l.checkedAt) < 26 * 36e5));
    key("lwSancKey", rows[0] ? day(rows[0].date) + (rows[0].count ? `, ${rows[0].count} ${rows[0].count === 1 ? "name" : "names"}` : "") : `None in ${records.days} days`, rows[0] ? `Latest from ${records.lists[rows[0].list]?.by || rows[0].list}` : "");
    put("lwSanctions", rows.map(g => {
      const what = Object.entries(g.types || {}).sort((a, b) => b[1] - a[1]).map(([k, n]) => `${n} ${(KIND[k] || KIND.unspecified)[n === 1 ? 0 : 1]}`).join(", ");
      const where = places(g.countries);
      return `<li><a href="#signals"><strong>${esc(records.lists[g.list]?.by || g.list)}${g.subject ? ", " + esc(g.subject) : ""}</strong><time datetime="${esc(g.date)}">${esc(day(g.date))}</time><span class="lw-line">${esc(OP[g.op])}: ${esc(what)}${where ? ". Linked to " + esc(where) : ""}</span></a></li>`;
    }).join("") || `<li class="empty">No new regional listing in ${esc(records.days)} days.</li>`);
    const seen = near && Date.now() - Date.parse(near.generatedAt) < 2 * DAY ? list(near.crossings?.rows).filter(r => Date.now() - Date.parse(r.at) < 7 * DAY).length : null;
    put("lwSancNote", [left > 0 ? `${left} more ${left === 1 ? "batch" : "batches"} in the last ${records.days} days, under All listings.` : "", seen == null ? "" : `${seen} listed ${seen === 1 ? "ship" : "ships"} matched crossing Hormuz in seven days. Partial coverage.`, late.length ? `Not read in the last day: ${late.map(l => l.by).join(", ")}.` : "", "Not a screening list."].filter(Boolean).map(esc).join(" "));
  }

  // The judgment itself; the reasoning after a colon reads wrongly without the rest, which is in the brief.
  const judgment = t => first(t).replace(/^(.{25,}?):\s.*$/, "$1.");
  function brief() {
    const b = C.briefs[0], ok = b?.bottomLine && [C.dubaiISO(), C.dubaiISO(-1)].includes(b.date), at = ok ? "#brief/" + b.date : "#brief";
    if ($("lwBriefLink")) $("lwBriefLink").href = at;
    key("lwBriefKey", ok ? day(b.date) : "", ok ? `${C.briefIdentity(b).kind}, no human review` : "");
    put("lwBrief", ok ? `<a class="lw-lead" href="${esc(at)}">${esc(C.briefIdentity(b).title)}</a><p class="lw-by">${esc(C.briefIdentity(b).kind)}, no human review</p><ul>${list(b.keyJudgments).filter(k => k?.t).slice(0, 3).map(k => `<li><span>${esc(judgment(k.t))}</span>${C.confChip(k.conf)}</li>`).join("")}</ul>` : `<p class="empty">${esc(C.menaDeskNone("No brief for today yet."))}</p>`);
  }

  function rules() {
    const on = list(C.latestBreachedAlerts).filter(a => a.local), el = $("lwRules"); if (!el) return;
    el.hidden = !on.length;
    put("lwRules", on.length ? `<a href="#alerts"><strong>${on.length === 1 ? "One of your rules is breached" : `${on.length} of your rules are breached`}</strong> ${esc(on.slice(0, 2).map(a => a.label || a.name).filter(Boolean).join("; "))}</a>` : "");
  }
  function keys() {   // the one figure a closed panel shows on a phone
    const n = $("todayChanges")?.dataset.moves, period = $("changesPeriod")?.textContent.startsWith("Since") ? "since your last review" : "at the latest reviews";
    put("lwChgKey", n ? `<b>${n === "0" ? "No material" : n} ${n === "1" ? "move" : "moves"}</b><span> ${period}</span>` : "");
    const lead = $("todayAsset")?.querySelector("[data-group] :is(small, span):last-child")?.textContent.trim(); if (lead) text("todayMktKey", `${lead} since the war`);
    const next = $("todayNext")?.querySelector("li"), when = next?.querySelector("time")?.textContent || ""; text("lwNextKey", when ? `Next: ${when === day(Date.now()) ? "today" : when}` : "");
    const card = $("todayWatchCard"); if (card) { const off = !(window.MenaWatchlist && !window.MenaWatchlist.isEmpty()) && !window.MenaFollowing?.selectedTopics?.().length; if (card.hidden !== off) { card.hidden = off; window.MenaToday?.fit?.(); } }   // the row it shares closes up or opens
  }
  /** What a reader who hid a panel still has to hear: a breached rule, or a theatre off the map whose level rose in the last day. */
  function notices() {
    if (!C.lvl) return [];
    const on = list(C.latestBreachedAlerts).filter(a => a.local).length, out = on ? [{panel: "changes", href: "#alerts", text: on === 1 ? "One of your rules is breached" : `${on} of your rules are breached`}] : [];
    for (const id of OFF_MAP) { const t = C.lvl(id), n = C.lv(id), was = Number(t.prev), age = Date.now() - Date.parse(t.changedAt); if (was && n > was && age >= 0 && age < DAY) out.push({panel: "elsewhere", href: "#theatres/" + id, text: `${MenaTaxonomy.short(id)} rose from ${was} to ${n} on ${day(t.changedAt)}`}); }
    return out;
  }
  function render(page) { C = page; for (const draw of [theatres, sanctions, brief, rules, keys, () => window.MenaToday?.line?.()]) try { draw(); } catch (e) { console.warn(e); } }
  window.MenaTodayMore = {render, notices};
})();
