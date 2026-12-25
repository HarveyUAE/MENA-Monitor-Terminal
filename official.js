/* Official records on the Sources page: changes to the OFAC, UK and UN sanctions lists, and navigation warnings, from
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
    const card = node("section", "", "card");
    card.setAttribute("aria-labelledby", "officialSanctions");
    card.append(Object.assign(node("h2", "Sanctions list changes"), {id:"officialSanctions"}));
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
    else if (Object.values(data.lists).some(l => l.checkedAt)) card.append(node("p", `No new regional listings or removals in the last ${data.days} days.`, "official-note"));
    if (edits.length) card.append(more(`Show edits to older entries (${edits.reduce((n, g) => n + g.count, 0)} names)`, edits.map(make)));
    const note = node("p", "", "official-note");
    note.append("Entries linked to the region. Check a name on the official list: ");
    const pages = new Map(Object.values(data.lists).map(l => [l.by, l.url]));
    [...pages].forEach(([by, url], i) => note.append(i ? ", " : "", link(by, url)));
    note.append(".");
    const old = Object.values(data.lists).filter(l => late(l.checkedAt));
    if (old.length) note.append(node("span", " " + old.map(l => l.name + (l.checkedAt ? " last read " + when(l.checkedAt) : " not available")).join("; ") + ".", "official-stale"));
    const held = Object.values(data.lists).filter(l => l.held);
    if (held.length) note.append(node("span", " " + held.map(l => `${l.name}: ${l.held} removals are being confirmed`).join("; ") + ".", "official-stale"));
    card.append(note);
    return card;
  }

  // "STRAIT OF HORMUZ.\nOMAN.\n1. MINE REPORTED IN..." reads better without the place lines and numbering in the row.
  const gist = text => {
    const lines = text.split("\n").map(l => l.trim()).filter(Boolean);
    while (lines.length > 1 && /^[A-Z.' -]+(?: \d+)?\.$/.test(lines[0]) && lines[0].length < 40) lines.shift();
    const line = lines.join(" ").replace(/^1\. /, "").replace(/ \d\. CANCEL (?:THIS|HYDRO|NAVAREA)[^]*$/, "").replace(/ VESSELS ARE ADVISED TO [^]*$/, "");
    return line.length > 120 ? line.slice(0, 117).trimEnd() + "..." : line;
  };
  function warnings(data) {
    const card = node("section", "", "card");
    card.setAttribute("aria-labelledby", "officialWarnings");
    card.append(Object.assign(node("h2", "Navigation warnings"), {id:"officialWarnings"}));
    const live = data.items.filter(i => !i.until || Date.parse(i.until) > Date.now());
    const make = i => row(i.areaName + " · " + KIND[i.kind], i.issuedAt, gist(i.text), node("p", i.id + (i.until ? " · Until " + when(i.until) : "") + "\n" + i.text, "official-text"));
    const main = live.filter(i => i.kind !== "hazard"), routine = live.filter(i => i.kind === "hazard");
    if (!data.checkedAt) {
      const failed = node("p", "Warnings could not be read. Check the ", "official-note official-stale");
      failed.append(link("official page", data.url), ".");
      card.append(failed);
      return card;
    }
    card.append(main.length ? list(main.map(make), n => `Show ${n} more`) : node("p", "No security warnings in the last list read.", "official-note"));
    if (routine.length) card.append(more(`Show ${routine.length} routine ${routine.length === 1 ? "notice" : "notices"}`, routine.map(make)));
    const note = node("p", "", "official-note");
    note.append(`In force on ${when(data.asOf || data.checkedAt)}, from the `, link(data.name, data.url), ". Not for navigation.");
    if (late(data.checkedAt)) note.append(node("span", " Last read " + when(data.checkedAt) + ".", "official-stale"));
    card.append(note);
    return card;
  }

  const count = (n, one, many) => n + " " + (n === 1 ? one : many);
  function ships(data) {
    const card = node("section", "", "card official-ships");
    card.setAttribute("aria-labelledby", "officialShips");
    card.append(Object.assign(node("h2", "Listed ships near Hormuz, last 7 days"), {id:"officialShips"}));
    const flag = s => s.flag ? name(s.flag) + " flag" : "";
    const listed = s => s.lists.map(l => `${l.by}: listed as ${l.name}${l.since > "1971" ? " on " + dayYear.format(Date.parse(l.since)) : ""} (${l.programs.join(", ")})`).join("\n");
    const lists = s => [...new Set(s.lists.map(l => l.by))].join(", ");
    const by = {in:"Entered the Gulf", out:"Left the Gulf"};
    const {crossings, transfers, loadings} = data;
    const rows = [
      ...(crossings?.rows || []).map(s => [s.at, row(s.name, s.at, [by[s.direction] || "In the strait", s.type, flag(s), lists(s)].filter(Boolean).join(" · "),
        node("p", listed(s) + "\nMatched by " + s.basis, "official-text"))]),
      ...[["transfers", transfers], ["loadings", loadings]].flatMap(([kind, part]) => (part?.rows || []).map(r => {
        const hit = r.ships.filter(s => s.lists), other = r.ships.filter(s => !s.lists);
        const what = kind === "loadings" ? "Loaded crude at Fujairah" : "Side by side at sea with " + (other.map(s => s.name).join(", ") || "each other") + (r.area && !/\d/.test(r.area) ? ", " + r.area : "");
        return [r.at, row(hit.map(s => s.name).join(", "), r.at, [what, ...hit.map(flag), [...new Set(hit.map(lists))].join(", ")].filter(Boolean).join(" · "),
          node("p", hit.map(s => `${listed(s)}\nMatched by IMO number ${s.imo}`).join("\n"), "official-text"))];
      })),
    ].sort((a, b) => b[0].localeCompare(a[0])).map(r => r[1]);
    if (rows.length) card.append(list(rows, n => `Show ${n} more`));
    else if (crossings?.ok) card.append(node("p", "No ship on the lists was matched by number.", "official-note"));
    const note = node("p", "", "official-note");
    const parts = [];
    if (crossings) parts.push("Only number matches count" + (crossings.nameOnly ? `; ${count(crossings.nameOnly, "ship that shares", "ships that share")} only a name with a listed one ${crossings.nameOnly === 1 ? "is" : "are"} left out` : "") + ".");
    if (crossings?.notOnLists) parts.push(`${count(crossings.notOnLists, "more match is", "more matches are")} not shown, because the lists read here do not confirm ${crossings.notOnLists === 1 ? "it" : "them"}.`);
    const could = (part, where) => part && part.checked + part.unchecked ? `${part.checked} of ${part.checked + part.unchecked} ${where}` : "";
    const checked = [could(transfers, "ships in oil transfers"), could(loadings, "tankers loading at Fujairah")].filter(Boolean);
    if (checked.length) parts.push("Could be checked: " + checked.join(", ") + ".");
    parts.push("Ships sailing with their signal off are missed. This is not a screening result: a listing may not cover every dealing, and it can change.");
    note.append(parts.join(" ") + " Lists: ");
    data.listsRead.forEach((l, i) => note.append(i ? ", " : "", link(l.by, l.url)));
    note.append(". Ship data: ", link("hormuz.data-tracking.net", data.source), " (CC BY 4.0); crossing matches from ", link("OpenSanctions", "https://www.opensanctions.org/"), " (CC BY-NC 4.0), checked against the lists.");
    const old = [["crossings", crossings], ["transfers", transfers], ["loadings", loadings]].filter(([, p]) => !p || late(p.checkedAt));
    if (old.length) note.append(node("span", " " + old.map(([k, p]) => p ? `${k} last read ${when(p.checkedAt)}` : `${k} could not be read`).join("; ").replace(/^./, c => c.toUpperCase()) + ".", "official-stale"));
    card.append(note);
    return card;
  }

  let shown = "", busy = false;
  async function load() {
    if (panel.hidden || document.hidden || busy) return;
    busy = true;
    try {
      const [data, near] = await Promise.all([window.menaSiteJson("data/official-records.json"),
        window.menaSiteJson("data/listed-ships.json").catch(() => null)]);
      if (data?.version !== 1 || !data.sanctions?.lists || !Array.isArray(data.warnings?.items)) return;
      const version = data.generatedAt + (near?.version === 1 ? near.generatedAt : "");
      if (version === shown) return;   // a redraw would close what the reader has open
      const cards = [sanctions(data.sanctions), warnings(data.warnings)];
      if (near?.version === 1 && Array.isArray(near.listsRead)) try { cards.unshift(ships(near)); } catch { /* the other two still show */ }
      mount.replaceChildren(...cards);
      mount.hidden = false;
      shown = version;
    } catch { /* the rest of the page does not depend on these cards */ } finally { busy = false; }
  }
  document.addEventListener("mena:view", load);
  document.addEventListener("visibilitychange", load);
  setInterval(load, 15 * 60000);
  load();
})();
