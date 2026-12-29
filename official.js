/* Official records on the Sources page: changes to the OFAC, UK, UN and EU sanctions lists, and navigation warnings, from
   data/official-records.json (scripts/official_records.mjs), and listed ships near Hormuz, from data/listed-ships.json
   (scripts/listed_ships.py). */
(() => {
  const mount = document.getElementById("officialRecords");
  const panel = mount?.closest(".view");
  if (!mount) return;
  const HOUR = 3600000, SHOWN = matchMedia("(max-width:839px)").matches ? 3 : 5;
  const day = new Intl.DateTimeFormat("en-GB", {day:"numeric", month:"short", timeZone:"UTC"});
  const dayYear = new Intl.DateTimeFormat("en-GB", {day:"numeric", month:"short", year:"numeric", timeZone:"UTC"});
  const country = new Intl.DisplayNames(["en"], {type:"region", fallback:"code"});
  const when = value => {
    const at = Date.parse(value);
    if (!Number.isFinite(at)) return "";
    return (new Date(at).getUTCFullYear() === new Date().getUTCFullYear() ? day : dayYear).format(at);
  };
  const node = (tag, text, cls) => {
    const el = document.createElement(tag);
    if (text) el.textContent = text;
    if (cls) el.className = cls;
    return el;
  };
  const link = (text, url) => {
    if (!/^https:\/\//.test(url || "")) return node("span", text);
    return Object.assign(node("a", text), {href:url, target:"_blank", rel:"noopener noreferrer"});
  };
  const CHANGE = {listed:"Listed", removed:"Removed", amended:"Program changed", edited:"Entry edited"};
  const TYPE = {individual:["person","people"], entity:["organization","organizations"], vessel:["ship","ships"], aircraft:["aircraft","aircraft"], unspecified:["name","names"]};
  const KIND = {threat:"Security", exercise:"Exercise or hazardous operations", hazard:"Navigation"};
  const name = code => { try { return country.of(code); } catch { return code; } };

  function row(title, date, detail, body) {
    const li = node("li"), box = node("details"), head = node("summary");
    const time = node("time", when(date));
    time.dateTime = date || "";
    head.append(node("strong", title), time, node("span", detail));
    box.append(head, body);
    li.append(box);
    return li;
  }
  /* One frame for the three cards: what it is, the limit that matters most, the rows, and how the rows were made behind a tap. */
  function frame(id, title, small, first) {
    const card = node("section", "", "card"), head = node("div", "", "ch");
    card.setAttribute("aria-labelledby", id);
    head.append(Object.assign(node("h2", title), {id}), node("small", small));
    card.append(head);
    if (first) card.append(node("p", first, "official-note official-first"));
    return card;
  }
  function method(card, ...parts) {
    const box = node("details", "", "official-more official-how"), text = node("p", "", "official-note");
    text.append(...parts);
    box.append(node("summary", "How to read this"), text);
    card.append(box);
  }
  const alert = (card, text) => { if (text) card.append(node("p", text, "official-note official-stale")); };
  function list(rows, label) {
    const out = document.createDocumentFragment(), first = node("ol");
    first.append(...rows.slice(0, SHOWN));
    out.append(first);
    if (rows.length > SHOWN) out.append(more(label(rows.length - SHOWN), rows.slice(SHOWN)));
    return out;
  }
  function more(label, rows) {
    const box = node("details", "", "official-more"), ol = node("ol");
    ol.append(...rows);
    box.append(node("summary", label), ol);
    return box;
  }
  const late = checkedAt => !(Date.now() - Date.parse(checkedAt) < 26 * HOUR);

  function sanctions(data) {
    const card = frame("officialSanctions", "Sanctions list changes", `Last ${data.days} days`, "Names tied to the region, not a screening list.");
    const make = g => {
      const by = data.lists[g.list]?.by || g.list;
      const types = Object.entries(g.types).sort((a, b) => b[1] - a[1]).map(([t, n]) => n + " " + (TYPE[t] || TYPE.unspecified)[n === 1 ? 0 : 1]).join(", ");
      const places = Object.entries(g.countries).sort((a, b) => b[1] - a[1]).slice(0, 4).map(([c]) => name(c)).join(", ");
      const names = g.names.map(n => n.name).join("; ") + (g.count > g.names.length ? `; and ${g.count - g.names.length} more` : "");
      return row(by + (g.subject ? " · " + g.subject : ""), g.date, [CHANGE[g.op] || "Changed", types, places].filter(Boolean).join(" · "), node("p", names, "official-names"));
    };
    // An edit to an old entry is not a new listing, so it waits behind a tap.
    const main = data.groups.filter(g => g.op !== "edited"), edits = data.groups.filter(g => g.op === "edited");
    if (main.length) card.append(list(main.map(make), n => `Show ${n} earlier`));
    else {   // only lists that answered can say that nothing changed
      const read = Object.values(data.lists).filter(l => l.ok), both = read.filter(l => !l.additionsOnly), says = (what, lists) => lists.length ? `No new regional ${what} in the last ${data.days} days on: ${lists.map(l => l.by).join(", ")}.` : "";
      const text = [says("listings or removals", both), says("listings", read.filter(l => l.additionsOnly))].filter(Boolean).join(" ");
      if (text) card.append(node("p", text, "official-note"));
    }
    if (edits.length) card.append(more(`Show edits to older entries (${edits.reduce((n, g) => n + g.count, 0)} names)`, edits.map(make)));
    const note = [], late1 = [];
    note.push("Check a name on the official list: ");
    const pages = new Map(Object.values(data.lists).map(l => [l.by, l.url]));
    [...pages].forEach(([by, url], i) => note.push(i ? ", " : "", link(by, url)));
    note.push(".");
    const about = title => /\bin view of (.+)$|\bagainst (.+)$/.exec(title || "")?.slice(1).find(Boolean)?.slice(0, 90);
    const eu = Object.values(data.lists).find(l => l.additionsOnly);
    if (eu) note.push(" EU rows are names that a law adds and ties to this region. EU removals are not covered.");
    if (eu?.unread) late1.push(`${eu.unread.length === 1 ? "One recent EU law" : eu.unread.length + " recent EU laws"} could not be read: ${eu.unread.map(u => about(u.title) || u.celex).join("; ")}.`);
    const old = Object.values(data.lists).filter(l => late(l.checkedAt));
    if (old.length) late1.push(old.map(l => l.name + (l.checkedAt ? " last read " + when(l.checkedAt) : " not available")).join("; ") + ".");
    const failed = Object.values(data.lists).filter(l => !l.ok && !l.unread && !late(l.checkedAt));
    if (failed.length) late1.push(failed.map(l => `${l.name} could not be read at the last check; last read ${when(l.checkedAt)}`).join("; ") + ".");
    const held = Object.values(data.lists).filter(l => l.held);
    if (held.length) late1.push(held.map(l => `${l.name}: ${l.held} removals are being confirmed`).join("; ") + ".");
    alert(card, late1.join(" "));
    method(card, ...note);
    return card;
  }

  // "STRAIT OF HORMUZ.\nOMAN.\n1. MINE REPORTED IN..." reads better without the place lines and numbering in the row.
  const gist = text => {
    const lines = text.split("\n").map(l => l.trim()).filter(Boolean);
    while (lines.length > 1 && /^[A-Z.' -]+(?: \d+)?\.$/.test(lines[0]) && lines[0].length < 40) lines.shift();
    const line = window.MenaAnswers.calm(lines.join(" ").replace(/^1\. /, "").replace(/ \d\. CANCEL (?:THIS|HYDRO|NAVAREA)[^]*$/, "").replace(/ VESSELS ARE ADVISED TO [^]*$/, ""));
    // One position goes under the sentence; an area with many corners stays in the full text.
    const at = line.match(/\d{1,3}-[\d.]+[NS] \d{1,3}-[\d.]+[EW]/g) || [], says = line.replace(/(?: in| in vicinity(?: of)?)?[: (]*\d{1,3}-[\d.]+[NS] \d{1,3}-[\d.]+[EW][^]*$/, "").replace(/[ .,:]+$/, "").replace(/ in areas? bound by$/, "");
    return {title:says.length > 110 ? says.slice(0, 107).trimEnd() + "..." : says, at:at.length === 1 ? at[0] : ""};
  };
  function warnings(data) {
    const card = frame("officialWarnings", "Navigation warnings", data.checkedAt ? "In force on " + when(data.asOf || data.checkedAt) : "", "Not for navigation.");
    const live = data.items.filter(i => !i.until || Date.parse(i.until) > Date.now());
    const make = i => { const g = gist(i.text); return row(g.title, i.issuedAt, [i.areaName, KIND[i.kind], g.at].filter(Boolean).join(" · "), node("p", i.id + (i.until ? " · Until " + when(i.until) : "") + "\n" + i.text, "official-text")); };
    const main = live.filter(i => i.kind !== "hazard"), routine = live.filter(i => i.kind === "hazard");
    if (!data.checkedAt) {
      const failed = node("p", "Warnings could not be read. Check the ", "official-note official-stale");
      failed.append(link("official page", data.url), ".");
      card.append(failed);
      return card;
    }
    card.append(main.length ? list(main.map(make), n => `Show ${n} more`) : node("p", "No security warnings in the last list read.", "official-note"));
    if (routine.length) card.append(more(`Show ${routine.length} routine ${routine.length === 1 ? "notice" : "notices"}`, routine.map(make)));
    if (late(data.checkedAt)) alert(card, "Last read " + when(data.checkedAt) + ".");
    method(card, "The list comes from the ", link(data.name, data.url), ". Open a row for the notice as it was sent.");
    return card;
  }

  const count = (n, one, many) => n.toLocaleString("en-GB") + " " + (n === 1 ? one : many);
  const BASIS = {
    imo: s => `Same IMO number, ${s.imo}`,
    mmsi: () => "Broadcasts the radio number (MMSI) on the listing. Such numbers can be reused or faked.",
    "tracker-imo": () => "Matched on IMO number by the tracker, which does not publish the number.",
    "tracker-mmsi": () => "Matched on radio number (MMSI) by the tracker. Such numbers can be reused or faked.",
  };
  function ships(data) {
    const card = frame("officialShips", "Ships on a sanctions list near Hormuz", `Last ${data.days || 7} days`, "Partial coverage, not a screening result.");
    card.classList.add("official-ships");
    // A file that has not been replaced for days must not go on naming ships.
    const recent = p => p && {...p, rows: (p.rows || []).filter(r => Date.now() - Date.parse(r.at) < 8 * 24 * HOUR)};
    const [crossings, transfers, loadings, area] = [data.crossings, data.transfers, data.loadings, late(data.area?.checkedAt) ? data.area && {...data.area, rows: []} : data.area].map(recent);
    const flag = s => s.flag ? name(s.flag) + " flag" : "";
    const lists = all => [...new Set(all.flatMap(s => s.lists.map(l => l.by)))].join(", ");
    const why = s => [...s.lists.map(l => `${l.by}: listed as ${l.name}${l.since > "1971" ? " on " + dayYear.format(Date.parse(l.since)) : ""} (${l.programs.join(", ")})`), BASIS[s.basis]?.(s)].filter(Boolean).join("\n");
    const make = (hits, at, what) => row(hits.map(called).join(", "), at, [what, ...hits.map(s => [s.type, flag(s)].filter(Boolean).join(", ")), lists(hits)].filter(Boolean).join(" · "),
      node("p", hits.map(why).join("\n"), "official-text"));
    // A renamed ship is given with the name it was listed under, so that one ship under two names is seen as one.
    const called = s => { const old = s.lists[0].name; return s.name + (old.toLowerCase() === s.name.toLowerCase() || /^IMO /.test(old) ? "" : ` (listed as ${old})`); };
    const passed = {in:"Entered the Gulf", out:"Left the Gulf"};
    const rows = [
      ...(crossings?.rows || []).map(s => [s.at, () => make([s], s.at, passed[s.direction] || "In the strait")]),
      ...(transfers?.rows || []).map(r => [r.at, () => make(r.ships.filter(s => s.lists), r.at, "Side by side at sea" +
        (r.ships.some(s => !s.lists) ? " with " + r.ships.filter(s => !s.lists).map(s => s.name).join(", ") : "") + (r.area && !/\d/.test(r.area) ? ", " + r.area : ""))]),
      ...(loadings?.rows || []).map(r => [r.at, () => make(r.ships, r.at, "Loaded crude at Fujairah")]),
    ].sort((a, b) => b[0].localeCompare(a[0])).map(r => r[1]());
    // What could be checked comes before any ship is named.
    const could = (part, one, many) => part && part.checked + part.unchecked ? `${part.checked.toLocaleString("en-GB")} of ${count(part.checked + part.unchecked, one, many)}` : "";
    const checked = [could(crossings, "ship that crossed", "ships that crossed"), could(transfers, "ship in oil transfers", "ships in oil transfers"),
      could(loadings, "tanker loading at Fujairah", "tankers loading at Fujairah"), could(area, "ship in the area", "ships in the area")].filter(Boolean);
    if (rows.length) card.append(list(rows, n => `Show ${n} more`));
    else if ([crossings, transfers, loadings].some(p => p?.checkedAt)) card.append(node("p", "No listed ship was matched by number in what could be read.", "official-note"));
    if (area?.rows?.length) card.append(more(`Show ${count(area.total, "listed ship", "listed ships")} in the area on ${when(area.checkedAt)}`, area.rows.map(s => make([s], s.at, s.area))));

    const note = [], text = checked.length ? ["Checked by number: " + checked.join(", ") + "."] : [];
    const t = crossings?.tracker;
    if (t?.nameOnly) text.push(`${count(t.nameOnly, "ship that shares", "ships that share")} only a name with a listed one ${t.nameOnly === 1 ? "is" : "are"} left out.`);
    if (t?.untied?.length) text.push(`Left open: ${t.untied.join(", ")}, which could not be tied to one listing with certainty.`);
    text.push("Ships with their signal off or a changed number are missed.");
    note.push(text.join(" ") + " Lists read: ");
    data.listsRead.forEach((l, i) => note.push(i ? ", " : "", link(l.by, l.url), " on " + when(l.readOn)));
    note.push(". Ship data: ", link("hormuz.data-tracking.net", data.source), " (CC BY 4.0)");
    if (t) note.push(`; some crossing matches are the tracker's, from `, link("OpenSanctions", "https://www.opensanctions.org/"), ` listings to ${when(t.listingsTo)} (CC BY-NC 4.0)`);
    note.push(".");
    const bad = [["crossings", crossings], ["oil transfers", transfers], ["Fujairah loadings", loadings], ["ships in the area", area]].filter(([, p]) => !p || late(p.checkedAt))
      .map(([k, p]) => p ? `${k} last read ${when(p.checkedAt)}` : `${k} could not be read`);
    if (t === null) bad.push("the tracker's own matches could not be read");
    for (const l of data.listsRead) if (!(Date.now() - Date.parse(l.readOn) < 72 * HOUR)) bad.push(`the ${l.by} list was last read ${when(l.readOn)}`);
    if (bad.length) alert(card, bad.join("; ").replace(/^./, c => c.toUpperCase()) + ".");
    method(card, ...note);
    return card;
  }
  /* The page's title counts what the cards list, and leaves out a file that could not be read or is a day old. */
  function answer(data, near) {
    const crossed = near?.version === 2 && near.crossings && !late(near.crossings.checkedAt || near.generatedAt) ? new Set(near.crossings.rows.filter(r => Date.now() - Date.parse(r.at) < 8 * 24 * HOUR).map(r => r.name)).size : null;
    const live = data.warnings.checkedAt && !late(data.warnings.checkedAt) ? data.warnings.items.filter(i => i.kind === "threat" && (!i.until || Date.parse(i.until) > Date.now())).length : null;
    document.getElementById("sourcesTitle").textContent = window.MenaAnswers.sources({ships:crossed, warnings:live, days:near?.days}) || "Sources";
    document.getElementById("sourcesSub").textContent = "From the official lists and notices themselves. Below them, posts and reports from the sources we follow.";
  }

  let shown = "", busy = false;
  async function load() {
    if (panel.hidden || document.hidden || busy) return;
    busy = true;
    try {
      const [data, near] = await Promise.all([window.menaSiteJson("data/official-records.json"),
        window.menaSiteJson("data/listed-ships.json").catch(() => null)]);
      if (data?.version !== 1 || !data.sanctions?.lists || !Array.isArray(data.warnings?.items)) return;
      const version = data.generatedAt + (near?.version === 2 ? near.generatedAt : "");
      if (version === shown) return;   // a redraw would close what the reader has open
      const cards = [sanctions(data.sanctions), warnings(data.warnings)];
      if (near?.version === 2 && Array.isArray(near.listsRead)) try { cards.unshift(ships(near)); } catch { /* the other two still show */ }
      mount.replaceChildren(...cards);
      mount.hidden = false;
      answer(data, near);
      shown = version;
    } catch { /* the rest of the page does not depend on these cards */ } finally { busy = false; }
  }
  document.addEventListener("mena:view", load);
  document.addEventListener("visibilitychange", load);
  setInterval(load, 15 * 60000);
  load();
})();
