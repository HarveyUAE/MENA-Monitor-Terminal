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
  /** rows: MenaGulfNow.exposure() for the Gulf; share: ships through Hormuz now as a share of its usual week. */
  function exposure(rows, share) {
    const sends = list(rows).filter(r => r?.oil > 0).sort((a, b) => b.oil - a.oil), none = sends.filter(r => /^none$/i.test(r.way)).map(r => r.name), nearly = sends.filter(r => /^almost none$/i.test(r.way)).map(r => r.name);
    if (!none.length) return "";
    return `${words(none)} ${none.length === 1 ? "has" : "have"} no way round Hormuz for oil${nearly.length ? `, and ${words(nearly)} almost none` : ""}${Number.isFinite(share) ? `; ${share}% of its usual tracked ships pass` : ""}.`;
  }
  /** rows: [{id, name, score}] for all countries; gulf: the ids to compare first. */
  function scores(rows, gulf) {
    const valid = list(rows).filter(r => r.score >= 1), here = valid.filter(r => gulf.includes(r.id)).sort((a, b) => b.score - a.score || a.name.localeCompare(b.name)); if (here.length < 2) return "";
    const high = here.filter(r => r.score === here[0].score), low = here.filter(r => r.score === here.at(-1).score); if (high.length === here.length) return "";
    return `${words(high.map(r => r.name))} ${high.length === 1 ? "is" : "are"} the most vulnerable Gulf ${high.length === 1 ? "state" : "states"} at ${high[0].score.toFixed(1)} of 10, ${words(low.map(r => r.name))} the least at ${low[0].score.toFixed(1)}.`;
  }
  root.MenaAnswers = {exposure, scores, scenarios, since, theatres, levels, words, day};
})(typeof window === "undefined" ? globalThis : window);
