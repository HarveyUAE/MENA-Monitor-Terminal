// Score only explicitly adjudicated outcomes. Never infer a result from elapsed time.
function forecastAudit(s, today = new Date().toISOString().slice(0,10), parent = null) {
  const ids = s.cases.map(c => c.id);
  const {date, outcome} = s.resolution || {};
  const day = value => typeof value === "string" && /^\d{4}-\d{2}-\d{2}$/.test(value) && Number.isFinite(Date.parse(value))
    && new Date(value).toISOString().startsWith(value);
  function adjudicated(set) {
    const r = set?.resolution;
    if (!day(today) || !day(r?.date) || today <= r.date || !r.outcome ||
        !(r.outcome === "other" || set.cases?.some(c => c.id === r.outcome))) return false;
    try {
      const evidence = new URL(r.evidenceUrl);
      return evidence.protocol === "https:" && !evidence.username && !evidence.password;
    } catch { return false; }
  }
  // Legacy releases describe the Red Sea dependency only in their method.
  const condition = s.resolution?.condition ??
    (/\bconditional on the Iran set.s current base case/i.test(s.method || "") ? {set:"iran", outcome:"base"} : null);
  let conditionStatus = null;
  if (condition !== null) {
    conditionStatus = "pending";
    if (condition.set && parent?.id === condition.set && parent.resolution?.date === date &&
        parent.cases?.some(c => c.id === condition.outcome) && adjudicated(parent)) {
      conditionStatus = parent.resolution.outcome === condition.outcome ? "met" : "unmet";
    }
  }
  const days = new Map();
  for (const row of s.history || []) {
    if (!day(row.d) || row.d > today || row.d >= date) continue;
    const values = ids.map(id => row.p?.[id]);
    if (values.every(v => Number.isFinite(v) && v >= 0 && v <= 100)
        && Math.abs(values.reduce((a,b)=>a+b,0)-100)<1e-6) days.set(row.d, values);
  }
  const rows = [...days].sort(([a],[b]) => a.localeCompare(b));
  const resolved = adjudicated(s) && (conditionStatus === null || conditionStatus === "met");
  const scores = resolved ? rows.map(([,values]) => values.reduce((sum,v,i) =>
    sum + (v/100 - Number(ids[i] === outcome)) ** 2, 0) + Number(outcome === "other")) : [];
  // Compare questions at a common lead time using only what was available on the cutoff day.
  const checkpoints = [];
  if (resolved) for (const lead of [30, 7]) {
    const cutoff = new Date(Date.parse(date) - lead * 86400000).toISOString().slice(0,10);
    const i = rows.findLastIndex(([d])=>d<=cutoff);
    if (i >= 0) checkpoints.push({lead, asOf:rows[i][0], score:scores[i]});
  }
  return {rows, conditionStatus, checkpoints, firstScore:scores[0] ?? null, score: scores.length ? scores.reduce((a,b)=>a+b,0)/scores.length : null};
}
if (typeof module !== "undefined") module.exports = forecastAudit;
