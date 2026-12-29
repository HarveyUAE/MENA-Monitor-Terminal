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
    const [first, second] = cases, prior = since(set), move = prior ? first.prob - prior.p[first.id] : 0;
    const change = move ? `, ${move > 0 ? "up" : "down"} ${Math.abs(move)} ${Math.abs(move) === 1 ? "point" : "points"} since ${day(prior.d)}` : prior ? `, unchanged since ${day(prior.d)}` : "";
    if (second && second.prob === first.prob) return `${first.name} and ${second.name.toLowerCase()} are equally likely, at ${first.prob}% each.`;
    return `${first.name} is the likeliest outcome at ${first.prob}%${change}.`;
  }
  /** rows: [{name, level, prev, changedAt}] for the theatres with a current level. */
  function theatres(rows, now = Date.now()) {
    const known = list(rows).filter(r => r.level >= 1); if (!known.length) return "";
    const top = Math.max(...known.map(r => r.level)), at = known.filter(r => r.level === top);
    const moved = known.filter(r => r.prev && r.prev !== r.level && now - Date.parse(r.changedAt) < 7 * DAY && Date.parse(r.changedAt) <= now).sort((a, b) => Date.parse(b.changedAt) - Date.parse(a.changedAt))[0];
    const lead = at.length === 1 ? `${at[0].name} is at ${top} of 5, ${LEVELS[top]}` : at.length === known.length ? `All ${known.length} theatres are at ${top} of 5, ${LEVELS[top]}` : `${at.length} of ${known.length} theatres are at ${top} of 5, ${LEVELS[top]}`;
    return lead + (moved ? `; ${moved.name} ${moved.level > moved.prev ? "rose" : "fell"} from ${moved.prev} to ${moved.level} on ${day(moved.changedAt)}` : "; no level has moved in seven days") + ".";
  }
  /** A theatre's level on each of the last `days` days, oldest first, rebuilt from the published changes. Null before the scale changed. */
  function levels(changes, id, current, {days = 30, from = 0, now = Date.now()} = {}) {
    if (!(current >= 1)) return [];
    const mine = list(changes).filter(c => c.theatre === id && Date.parse(c.at) <= now).sort((a, b) => Date.parse(b.at) - Date.parse(a.at)), out = []; let level = current, i = 0;
    for (let n = 0; n < days; n++) {
      const end = now - n * DAY;
      while (i < mine.length && Date.parse(mine[i].at) > end) level = mine[i++].from;
      out.push(end >= from ? level : null);
    }
    return out.reverse();
  }
  root.MenaAnswers = {scenarios, since, theatres, levels, words, day};
})(typeof window === "undefined" ? globalThis : window);
