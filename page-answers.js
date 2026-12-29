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
  root.MenaAnswers = {scenarios, since, theatres, levels, words, day};
})(typeof window === "undefined" ? globalThis : window);
