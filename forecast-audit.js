// Score only explicitly adjudicated outcomes. Never infer a result from elapsed time.
function forecastAudit(s, today = new Date().toISOString().slice(0,10)) {
  const ids = s.cases.map(c => c.id);
  const {date, outcome, evidenceUrl} = s.resolution || {};
  const day = value => /^\d{4}-\d{2}-\d{2}$/.test(value) && Number.isFinite(Date.parse(value))
    && new Date(value).toISOString().startsWith(value);
  const days = new Map();
  for (const row of s.history || []) {
    if (!day(row.d) || row.d > today || row.d >= date) continue;
    const values = ids.map(id => row.p?.[id]);
    if (values.every(v => Number.isFinite(v) && v >= 0 && v <= 100)
        && Math.abs(values.reduce((a,b)=>a+b,0)-100)<1e-6) days.set(row.d, values);
  }
  const rows = [...days].sort(([a],[b]) => a.localeCompare(b));
  let evidence;
  try { evidence = new URL(evidenceUrl); } catch { /* unresolved */ }
  const resolved = day(date) && today > date && (ids.includes(outcome) || outcome === "other")
    && evidence?.protocol === "https:" && !evidence.username && !evidence.password;
  const scores = resolved ? rows.map(([,values]) => values.reduce((sum,v,i) =>
    sum + (v/100 - Number(ids[i] === outcome)) ** 2, 0) + Number(outcome === "other")) : [];
  return {rows, score: scores.length ? scores.reduce((a,b)=>a+b,0)/scores.length : null};
}
if (typeof module !== "undefined") module.exports = forecastAudit;
