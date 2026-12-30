/* The first line of an analysis page answers its question in one sentence, written by rule from published data. */
(root => {
  "use strict";
  const list = v => Array.isArray(v) ? v : [], DAY = 864e5;
  const day = at => new Date(at).toLocaleDateString("en-GB", {day:"numeric", month:"short", timeZone:"Asia/Dubai"});
  const words = names => names.length < 2 ? names.join("") : names.slice(0, -1).join(", ") + " and " + names.at(-1);
  const LEVELS = ["", "calm", "watch", "elevated", "high", "active conflict"];

  /** The day every change on a scenario set is measured from: the newest forecast at least seven days before the last one, as on Today. */
  function since(set) {
    const cases = list(set?.cases), rows = list(set?.history).filter(h => cases.every(c => Number.isFinite(h?.p?.[c.id]))), last = Date.parse(rows.at(-1)?.d);
    return rows.filter(h => last - Date.parse(h.d) >= 7 * DAY).at(-1) || null;
  }
  function scenarios(set) {
    const cases = list(set?.cases).filter(c => Number.isFinite(c.prob)).sort((a, b) => b.prob - a.prob); if (!cases.length) return "";
    const [first] = cases, prior = since(set), move = prior ? first.prob - prior.p[first.id] : 0;
    const change = move ? `, ${move > 0 ? "up" : "down"} ${Math.abs(move)} ${Math.abs(move) === 1 ? "point" : "points"} since ${day(prior.d)}` : prior ? `, unchanged since ${day(prior.d)}` : "";
    const tied = cases.filter(c => c.prob === first.prob).map(c => c.name); if (tied.length > 1) return `${words(tied)} are equally likely, at ${first.prob}% each.`;
    return `${first.name} is the likeliest outcome at ${first.prob}%${change}.`;
  }
  /** rows: [{name, level, prev, changedAt}] for the theatres with a current level. */
  function theatres(rows, now = Date.now()) {
    const known = list(rows).filter(r => r.level >= 1); if (!known.length) return "";
    const rated = known.length < rows.length ? "rated " : "";   // a theatre with no current level is not counted, and the sentence says so
    const top = Math.max(...known.map(r => r.level)), at = known.filter(r => r.level === top);
    const moved = known.filter(r => r.prev && r.prev !== r.level && now - Date.parse(r.changedAt) < 7 * DAY && Date.parse(r.changedAt) <= now).sort((a, b) => Date.parse(b.changedAt) - Date.parse(a.changedAt))[0];
    const lead = at.length === 1 ? `${at[0].name} is at ${top} of 5, ${LEVELS[top]}` : at.length === known.length ? `All ${known.length} ${rated}theatres are at ${top} of 5, ${LEVELS[top]}` : `${at.length} of ${known.length} ${rated}theatres are at ${top} of 5, ${LEVELS[top]}`;
    return lead + (moved ? `; ${moved.name} ${moved.level > moved.prev ? "rose" : "fell"} from ${moved.prev} to ${moved.level} on ${day(moved.changedAt)}` : "; no level has moved in seven days") + ".";
  }
  /** A theatre's published level at the end of each Dubai day since `from`, at most `days` of them, with that day's moves:
      [{day, level, moves:[[from, to]]}]. Empty when the record is missing or does not add up to today's level. */
  function levels(changes, id, current, {days = 30, from = 0, changedAt = "", now = Date.now()} = {}) {
    if (!(current >= 1) || !Array.isArray(changes)) return [];
    const at = c => Date.parse(c.at), mine = changes.filter(c => c?.theatre === id && at(c) >= from && at(c) <= now).sort((a, b) => at(a) - at(b));
    if (mine.length && mine.at(-1).to !== current || mine.some((c, i) => i && mine[i - 1].to !== c.from)) return [];
    const moved = Date.parse(changedAt); if (moved >= from && moved <= now && !mine.some(c => Math.abs(at(c) - moved) < 3 * 36e5)) return [];
    const zone = 4 * 36e5, dayOf = t => Math.floor((t + zone) / DAY), last = dayOf(now), start = Math.max(last - days + 1, from ? dayOf(from) : 0), out = [];
    for (let d = start; d <= last; d++) {
      const before = mine.filter(c => dayOf(at(c)) <= d), today = before.filter(c => dayOf(at(c)) === d);
      out.push({day:d * DAY + DAY / 2 - zone, level:before.length ? before.at(-1).to : mine.length ? mine[0].from : current, moves:today.map(c => [c.from, c.to])});
    }
    return out;
  }
  /** rows: MenaGulfNow.exposure() for the Gulf. */
  function exposure(rows) {
    const sends = list(rows).filter(r => r?.oil > 0).sort((a, b) => b.oil - a.oil), none = sends.filter(r => /^none$/i.test(r.way)).map(r => r.name), nearly = sends.filter(r => /^almost none$/i.test(r.way)).map(r => r.name);
    if (!none.length) return "";
    return `${words(none)} ${none.length === 1 ? "has" : "have"} no way round Hormuz for oil${nearly.length ? `, and ${words(nearly)} almost none` : ""}.`;
  }
  /** rows: [{id, name, score}] for all countries; group: the ids to compare, here the six GCC states. Weakest first. */
  const weakest = (rows, group) => list(rows).filter(r => r.score >= 1 && group.includes(r.id)).sort((a, b) => b.score - a.score || a.name.localeCompare(b.name));
  function scores(rows, group) {
    const here = weakest(rows, group); if (here.length < 2) return "";
    const high = here.filter(r => r.score === here[0].score), low = here.filter(r => r.score === here.at(-1).score); if (high.length === here.length) return "";
    return `${words(high.map(r => r.name))} ${high.length === 1 ? "is" : "are"} the most vulnerable GCC ${high.length === 1 ? "state" : "states"} at ${high[0].score.toFixed(1)} of 10, ${words(low.map(r => r.name))} the least at ${low[0].score.toFixed(1)}.`;
  }
  const pc = v => `${Math.abs(v).toFixed(1)}%`, way = (v, up = "up", down = "down") => `${v < 0 ? down : up} ${pc(v)}`, signed = v => `${v > 0 ? "+" : v < 0 ? "\u2212" : ""}${pc(v)}`;
  const level = v => v >= 90 && v < 115 ? "about double" : v >= 185 && v < 215 ? "about triple" : "", cost = v => Math.abs(v) < .05 ? "the same as" : `${pc(v)} ${v < 0 ? "less" : "more"} than`;
  /** prices: [{id, name, move}], indices: [{name, move}], changes in percent since the war began; left: markets whose close is too old to count. */
  function markets(prices, indices, left = 0) {
    const get = id => list(prices).find(p => p.id === id && Number.isFinite(p.move)), gas = get("ttf"), oil = get("brent"), rows = list(indices).filter(r => Number.isFinite(r.move)), up = rows.filter(r => r.move > 0).length;
    const one = gas || oil, price = gas && oil ? `${oil.name} costs ${cost(oil.move)} before the war and ${gas.name} ${level(gas.move) || cost(gas.move).replace(/ (than|as)$/, "")}` : one ? `${one.name} costs ${level(one.move) ? level(one.move) + " its price" : cost(one.move)} before the war` : "";
    const stocks = rows.length > 2 ? `${up} of ${left ? "the " : ""}${rows.length} regional stock markets ${left ? "with a recent close " : ""}${up === 1 ? "is" : "are"} above ${up === 1 ? "its" : "their"} last close before the war` : "";
    return price || stocks ? [price, stocks].filter(Boolean).join("; ") + "." : "";
  }
  /** One price and how it has moved lately: {price, day, week}. */
  function price(prices, id) {
    const p = list(prices).find(x => x.id === id && x.price > 0); if (!p) return "";
    const moves = [[p.day, "on the day"], [p.week, "in a week"]].filter(([v]) => Number.isFinite(v)).map(([v, over]) => `${Math.abs(v) < .05 ? "unchanged" : way(v)} ${over}`);
    return `${p.name} is at $${p.price.toFixed(2)}${moves.length ? ", " + words(moves) : ""}.`;
  }
  const ends = rows => { const s = list(rows).filter(r => Number.isFinite(r.move)).sort((a, b) => b.move - a.move); return s.length > 2 ? [s[0], s.at(-1)] : null; };
  function indices(rows, left = 0) {
    const e = ends(rows); if (!e) return ""; const [top, low] = e, of = left ? ` with a recent close` : "";
    if (low.move >= 0) return `Every regional market${of} is above its pre-war close, from ${top.name}, ${way(top.move)}, to ${low.name}, ${way(low.move)}.`;
    if (top.move <= 0) return `No regional market${of} is above its pre-war close: ${top.name} is ${way(top.move)}, ${low.name} ${way(low.move)}.`;
    return `${left ? `Of the ${rows.length} markets${of}, ` : ""}${top.name} has gained the most since the war began, ${pc(top.move)}; ${low.name} has lost the most, ${pc(low.move)}.`;
  }
  const leaders = rows => { const e = ends(rows); return e ? `${e[0].name} leads at ${signed(e[0].move)}, ${e[1].name} trails at ${signed(e[1].move)}.` : ""; };
  /* A common name loses its capital inside a sentence; a place or a grade keeps it. */
  const mid = name => /^(Brent|WTI|US|Dubai|Dutch|Asian|Thai|Henry|Australian|Japan|Urea, )/.test(name) ? name : name.replace(/^[A-Z](?=[a-z])/, c => c.toLowerCase());
  function commodities(rows) {
    const e = ends(rows); if (!e) return ""; const [top, low] = e;
    return `${top.name} has ${top.move < 0 ? "fallen the least" : "risen the most"} since the war began, ${pc(top.move)}; ${mid(low.name)} has ${low.move < 0 ? "fallen the most" : "risen the least"}, ${pc(low.move)}.`;
  }
  const above = (rows, what) => { const r = list(rows).filter(x => Number.isFinite(x.move)); return r.length ? `${r.filter(x => x.move > 0).length} of ${r.length} ${what}.` : ""; };
  /** items: dated events, soonest first. */
  const calendar = items => list(items).length ? `Next on the calendar: ${items[0].title}, ${items[0].when}.` : "";
  /** brent: the price now; rows: [{name, value, stuck}], the budget breakeven of each exporter and whether its oil can leave. */
  function fiscal(brent, rows) {
    const known = list(rows).filter(r => r.value > 0); if (!(brent > 0) || !known.length) return "";
    const over = known.filter(r => brent > r.value), stuck = over.filter(r => r.stuck).map(r => r.name).sort();
    return `At $${Math.round(brent)} Brent is above the budget breakeven of ${over.length} of ${known.length} exporters${stuck.length ? `, but ${words(stuck)} ${stuck.length === 1 ? "has" : "have"} almost no way to ship oil except through Hormuz` : ""}.`;
  }
  /** The Gulf sells against Dubai, not Brent: said only when that changes the count. */
  function dubai(price, brent, rows) {
    const known = list(rows).filter(r => r.value > 0), lost = known.filter(r => brent > r.value && price <= r.value).map(r => r.name).sort();
    return price > 0 && brent > 0 && lost.length ? `At Dubai crude's $${Math.round(price)}, nearer to what Gulf exporters are paid, ${words(lost)} ${lost.length === 1 ? "falls" : "fall"} short.` : "";
  }
  const says = {Open:"open", Conditional:"open with conditions", Restricted:"restricted", Closed:"closed"};
  /** row: Hormuz as in straits(), with ships and prior, the count with signals on now and the week before; wide: {current, prior}, a count that adds hidden ships. */
  function hormuz(row, wide) {
    const seen = Number.isFinite(row?.share) && row.ships >= 0 ? `${row.ships} ${row.ships === 1 ? "ship" : "ships"} with signals on in the latest week, ${Number.isFinite(row.prior) && row.prior !== row.ships ? `${row.ships > row.prior ? "up" : "down"} from ${row.prior}, and ` : ""}${row.share}% of usual` : "";
    const all = wide?.current >= 0 ? `a wider count finds ${wide.current}${wide.prior >= 0 && wide.prior !== wide.current ? `, ${wide.current > wide.prior ? "up" : "down"} from ${wide.prior}` : ""}` : "", counts = [seen, all].filter(Boolean).join("; ");
    return says[row?.status] ? `Hormuz is ${says[row.status]}${counts ? ": " + counts : ""}.` : counts ? `Hormuz: ${counts}.` : "";
  }
  /** What the desk wrote about a strait, without what it says of counts: the table beside it has newer ones. A sentence that
      opens with a count keeps only a clause that names a danger, since the rest of it qualifies the count. */
  const count = /\b(counts?|crossings?|transits|transponders?|PortWatch|trackers?|supplied|retained)\b/i, danger = /\b(strikes?|struck|attacks?|risks?|threats?|threaten|mines?|missiles?|drones?|hostilit|seiz|sunk|piracy|closed?|blockade)/i;
  const strait = text => String(text || "").split(/(?<=[.!?])\s+/).flatMap(sentence => { const parts = sentence.split(/;\s+(?![^(]*\))/), counted = count.test(parts[0]); return parts.filter(part => part && !count.test(part) && (!counted || danger.test(part))); }).map(part => part.trim().replace(/[.;]*$/, ".").replace(/^./, c => c.toUpperCase())).join(" ");
  /** A research house's shorthand in words. */
  const finance = text => String(text || "").replace(/^[a-z]/, c => c.toUpperCase()).replace(/(^|[\s(])-(?=\d)/g, "$1\u2212").replace(/\b([1-4])Q(?:20)?(\d\d)\b/g, "Q$1 20$2").replace(/\b9M(?:20)?(\d\d)\b/g, "the first nine months of 20$1").replace(/\b([1-4])Q\b/g, "Q$1")
    .replace(/\bq\/q\b/gi, "on the quarter").replace(/\by\/y\b/gi, "on the year").replace(/\bYTD\b/g, "this year").replace(/\bincl\.\s/g, "including ").replace(/\bGRE\b/g, "state-owned company").replace(/\bUST\b/g, "US Treasuries").replace(/(\d)bp\b/g, "$1 bp").replace(/>\s?(?=USD|~|\d)/g, "over ").replace(/~\s?(?=USD|\d)/g, "about ");
  /** rows: [{name, status, share}] for the straits, share as a percentage of a usual week. */
  function straits(rows) {
    const counted = r => Number.isFinite(r.share);
    const known = list(rows).filter(r => says[r.status] || counted(r)), first = known.find(counted);
    return known.length ? known.map(r => `${r.name} is ${[says[r.status], counted(r) ? `at ${r.share}%${r === first ? " of a usual week's ships" : ""}` : ""].filter(Boolean).join(", ")}`).join("; ") + "." : "";
  }
  const stories = n => `${n} ${n === 1 ? "story" : "stories"}`;
  const TWICE = "by two or more newsrooms or an official record";
  /** The places with the most stories: [["Hormuz", 18], ["Iran", 17]]. */
  function places(rows) {
    const n = new Map(); for (const r of rows) if (r.place) n.set(r.place, (n.get(r.place) || 0) + 1);
    return [...n].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]));
  }
  /** rows: [{place, confirmed, at, kept}], one for each story in the list; place and narrowed say how the reader filtered it. */
  function news(rows, {place = "", narrowed = false} = {}) {
    const all = list(rows); if (!all.length) return "";
    const ok = all.filter(r => r.confirmed).length, sure = ok ? `${ok === all.length ? all.length === 1 ? "it is" : "all" : ok}${ok === all.length && all.length === 1 ? "" : ok === 1 ? " is" : " are"} confirmed ${TWICE}` : `none is confirmed ${TWICE} yet`;
    const top = place || narrowed ? [] : places(all).slice(0, 2);
    return `${place ? place + ": " : ""}${stories(all.length)}${narrowed ? " with these filters" : ""}${top.length === 2 ? `, led by ${top[0][0]} with ${top[0][1]} and ${top[1][0]} with ${top[1][1]}` : ""}; ${sure}.`;
  }
  function wire(rows, {now, clock, place = "", narrowed = false}) {
    const all = list(rows).filter(r => r.at > 0); if (!all.length) return "";
    const hour = all.filter(r => now - r.at < 36e5), top = place ? [] : places(hour), last = Math.max(...all.map(r => r.at));
    return `${place ? place + ": " : ""}${hour.length ? stories(hour.length) : "No story"} updated in the past hour${narrowed ? " with these filters" : ""}${hour.length > 2 && top[0]?.[1] > 1 ? `, ${top[0][1]} of them on ${top[0][0]}` : ""}; the newest came at ${clock(last)}.`;
  }
  function saved(rows) {
    const all = list(rows), kept = all.filter(r => r.kept).length;
    return all.length ? `${all.length} saved ${all.length === 1 ? "story" : "stories"}${kept ? `, ${kept} of them no longer on the wire` : ""}.` : "";
  }
  /** rows: [{place, at}]; span: "the past 7 days". */
  function timeline(rows, {span, clock}) {
    const all = list(rows); if (!all.length) return "";
    const top = places(all), one = top.length === 1;
    return `${all.length} ${all.length === 1 ? "development" : "developments"} in ${span}${one ? ` on ${top[0][0]}` : top.length ? `, ${top[0][1]} of them on ${top[0][0]}` : ""}; the latest on ${clock(Math.max(...all.map(r => r.at)))}.`;
  }
  /** tags: the topic of each item on the map. */
  function map(tags, span) {
    const all = list(tags), n = new Map(); if (!all.length || !span) return "";
    for (const tag of all) if (tag && !/^(Other|Report|Official record)$/.test(tag)) n.set(tag, (n.get(tag) || 0) + 1);
    const top = [...n].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0])).slice(0, 2);
    return `${all.length} ${all.length === 1 ? "development" : "developments"} mapped in ${span}${top.length ? `, ${words(top.map(([tag, k], i) => `${k}${i ? "" : " of them"} on ${tag.toLowerCase()}`))}` : ""}.`;
  }
  /** ships and warnings are counts, or null when their file could not be read. */
  function sources({ships, warnings, days = 7}) {
    const said = [Number.isInteger(ships) ? `${ships || "No"} ${ships === 1 ? "ship" : "ships"} on a sanctions list crossed Hormuz in the past ${days} days` : "",
      Number.isInteger(warnings) ? `${warnings || "no"} security ${warnings === 1 ? "warning is" : "warnings are"} in force at sea` : ""].filter(Boolean);
    return said.length ? said.join("; ").replace(/^./, c => c.toUpperCase()) + "." : "";
  }
  /** "UKMTO #276 · Attack · Strait of Hormuz" in plain words, or null for any other title. */
  function notice(title) {
    const m = /^UKMTO #(\d+) · ([^·]+) · (.+)$/.exec(title || ""); if (!m) return null;
    const what = {Attack:"Attack on a ship reported", Advisory:"Advisory to ships"}[m[2]] || m[2][0] + m[2].slice(1).toLowerCase() + " reported";
    return {title:`${what} in the ${m[3].replace(/^(Central|Northern|Southern)/, w => w.toLowerCase())}`, number:m[1]};
  }
  /** A sea notice arrives in capitals: words go to sentence case, a ship keeps its name, a position stays as it is. */
  function calm(text) {
    const name = s => s.toLowerCase().replace(/(^|[ '-])[a-z]/g, c => c.toUpperCase()).replace(/\b\w*\d\w*\b/g, w => w.toUpperCase());
    return String(text || "").toLowerCase().replace(/(^|[.] )([a-z])/g, (_, a, b) => a + b.toUpperCase())
      .replace(/\b(m\/[vt]|vessel|tanker|barge) ([a-z0-9' -]+?)(?=,| (?:suffered|is|was|has|reported|sank|in|and|along|unlit|adrift)\b|\.|$)/gi, (all, kind, ship) => /^(adrift|in|is|was)\b/i.test(ship) ? all : (/\//.test(kind) ? kind.toUpperCase() : kind) + " " + name(ship))
      .replace(/\b\d{1,3}-[\d.]+[nsew]\b/g, p => p.toUpperCase()).replace(/\b(?:gps|gnss|ais|racon|odas)\b/gi, w => w.toUpperCase())
      .replace(/\b\d{4}z\b/g, t => t.toUpperCase()).replace(/\b(\d{1,2} )(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\b/g, (_, d, m) => d + m[0].toUpperCase() + m.slice(1))
      .replace(/\b(?:oman|iran|iraq|hormuz|fujairah|kuwait|qatar|bahrain|pakistan|yemen|djibouti|saudi arabia|red sea|gulf of [a-z]+|strait of [a-z]+|(?:persian|arabian) gulf|arabian sea)\b/gi, w => w.replace(/(^| )(?!of\b)[a-z]/g, c => c.toUpperCase()));
  }
  /** rows: [{exports, peg}] for the countries listed. */
  function economies(rows) {
    const all = list(rows), sells = all.filter(r => r.exports).length, peg = all.filter(r => r.peg).length; if (all.length < 2) return "";
    return `${sells} of ${all.length} economies export oil or gas, and ${peg || "none"} ${peg === 1 ? "pegs its" : peg ? "peg their" : "pegs its"} currency to the dollar.`;
  }
  /** rows: [{name, value}], value in percent a year. */
  function growth(rows, year) {
    const known = list(rows).filter(r => Number.isFinite(r.value)).sort((a, b) => b.value - a.value); if (known.length < 2 || !year) return "";
    const pct = v => (v < 0 ? "\u2212" : "") + Math.abs(v).toFixed(1) + "%", low = known.at(-1), top = known[0];
    return `${top.name} grows fastest in ${year}, at ${pct(top.value)}, and ${low.name} ${low.value < 0 ? "shrinks most" : "slowest"}, at ${pct(low.value)}, in IMF projections.`;
  }
  /** rows: [{place, date}] of outside research; today: "2026-12-29". What came out in the past seven days, and on which place most. */
  function research(rows, today) {
    const all = list(rows).filter(r => Number.isFinite(Date.parse(r.date))); if (!all.length || !Number.isFinite(Date.parse(today))) return "";
    const week = all.filter(r => { const age = Date.parse(today) - Date.parse(r.date); return age >= 0 && age < 7 * DAY; }), top = places(week), pieces = n => `${n} ${n === 1 ? "piece" : "pieces"} of outside research`;
    if (!week.length) return `${pieces(all.length)}, the newest from ${day(Math.max(...all.map(r => Date.parse(r.date))))}.`;
    return `${pieces(week.length)} came out in the past 7 days${top[0]?.[1] > 1 ? `, most on ${words(top.filter(([, n]) => n === top[0][1]).slice(0, 2).map(([name]) => name))}` : ""}.`;
  }
  /** labels: the breached rules, newest first; total: all rules. */
  function alerts(labels, total) {
    const n = labels.length, low = s => s.replace(/^(Escalation|More|Fewer|Ships|Theatres|Distinct|Wire|Market|Scenario|Score|Chokepoints)\b/, w => w.toLowerCase());
    if (!(total > 0)) return "";
    if (!n) return total === 1 ? "The one rule is not breached." : `None of the ${total} rules is breached.`;
    return `${n} of ${total} ${total === 1 ? "rule is" : n === 1 ? "rules is" : "rules are"} breached${n > 2 ? ", the newest" : ""}: ${labels.slice(0, n > 2 ? 1 : 2).map(low).join("; ")}.`;
  }
  /** count: updates that match; following: whether anything is followed at all. */
  const watching = (count, following) => !following ? "Follow a country, a strait or a word to collect its news here." : count ? `${count} ${count === 1 ? "update" : "updates"} in the past 72 hours ${count === 1 ? "matches" : "match"} what you follow.` : "Nothing in the past 72 hours matches what you follow.";
  root.MenaAnswers = {alerts, watching, map, economies, growth, research, calm, news, wire, saved, timeline, sources, notice, exposure, scores, weakest, scenarios, since, theatres, levels, markets, price, indices, leaders, commodities, above, calendar, fiscal, dubai, hormuz, strait, finance, straits, words, day};
})(typeof window === "undefined" ? globalThis : window);
