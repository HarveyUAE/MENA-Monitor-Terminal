// Score only explicitly adjudicated outcomes. Never infer a result from elapsed time.
function forecastAudit(s, today = new Date().toISOString().slice(0,10), parent = null) {
  const validCases = set => Array.isArray(set?.cases) && set.cases.length > 0 &&
    set.cases.every(c => typeof c?.id === "string" && c.id.trim()) &&
    new Set(set.cases.map(c=>c.id)).size === set.cases.length;
  const ids = validCases(s) ? s.cases.map(c => c.id) : [];
  const {date, outcome} = s.resolution || {};
  const day = value => typeof value === "string" && /^\d{4}-\d{2}-\d{2}$/.test(value) && Number.isFinite(Date.parse(value))
    && new Date(value).toISOString().startsWith(value);
  function adjudicated(set) {
    const r = set?.resolution;
    if (!validCases(set) || !day(today) || !day(r?.date) || today <= r.date || !r.outcome ||
        !(r.outcome === "other" || set.cases?.some(c => c.id === r.outcome))) return false;
    try {
      if (typeof r.evidenceUrl!=="string" || /[\r\n]/.test(r.evidenceUrl)) return false;
      const evidence = new URL(r.evidenceUrl);
      return evidence.protocol === "https:" && !evidence.username && !evidence.password;
    } catch { return false; }
  }
  // Legacy releases describe the Red Sea dependency only in their method.
  const condition = s.resolution?.condition ??
    (/\bconditional on the Iran set.s current base case/i.test(s.method || "") ? {set:"iran", outcome:"base"} : null);
  // This contract cannot become unconditional if a dependency is lost in transit.
  const redSea = s.id==="redsea" && date==="2027-02-28";
  let conditionStatus = null;
  if (redSea || condition !== null) {
    conditionStatus = "pending";
    if ((!redSea || (condition?.set==="iran" && condition.outcome==="base")) &&
        condition?.set && !parent?.resolution?.condition && parent?.id === condition.set && parent.resolution?.date === date &&
        adjudicated(parent) && parent.cases.some(c => c.id === condition.outcome)) {
      conditionStatus = parent.resolution.outcome === condition.outcome ? "met" : "unmet";
    }
  }
  const days = new Map(), conflicts = new Set();
  let invalidRows = 0;
  for (const row of Array.isArray(s.history) ? s.history : []) {
    if (!day(row?.d) || row.d > today || row.d >= date) continue;
    const values = ids.map(id => row.p?.[id]);
    if (!ids.length || !row.p || Array.isArray(row.p) || Object.keys(row.p).length!==ids.length ||
        !values.every(v => Number.isFinite(v) && v >= 0 && v <= 100) ||
        Math.abs(values.reduce((a,b)=>a+b,0)-100)>=1e-6) {
      invalidRows++;
      continue;
    }
    const prior = days.get(row.d);
    if (prior && prior.some((v,i)=>v!==values[i])) conflicts.add(row.d);
    days.set(row.d,values);
  }
  for (const date of conflicts) days.delete(date);
  const rows = [...days].sort(([a],[b]) => a.localeCompare(b));
  const resolved = adjudicated(s) && (conditionStatus === null || conditionStatus === "met");
  // These escalation criteria can be satisfied before the scheduled resolution date.
  // The adjudicator records the first day the outcome was knowable from the cited evidence.
  // Retain later observations in the chart, but never reward forecasts made with hindsight.
  const early = resolved && outcome === "esc" && (s.id === "iran" || s.id === "redsea");
  const knownOn = early && day(s.resolution.knownOn) && s.resolution.knownOn <= date ? s.resolution.knownOn : null;
  const knownOnRequired = early && !knownOn;
  const eligible = resolved && !knownOnRequired ? rows.filter(([d]) => !knownOn || d < knownOn) : [];
  const scores = eligible.map(([,values]) => values.reduce((sum,v,i) =>
    sum + (v/100 - Number(ids[i] === outcome)) ** 2, 0) + Number(outcome === "other" && !ids.includes("other")));
  // Compare questions at a common lead time using only what was available on the cutoff day.
  const checkpoints = [];
  if (scores.length) for (const lead of [30, 7]) {
    const cutoff = new Date(Date.parse(date) - lead * 86400000).toISOString().slice(0,10);
    if (knownOn && cutoff >= knownOn) continue;
    const i = eligible.findLastIndex(([d])=>d<=cutoff);
    if (i >= 0) checkpoints.push({lead, asOf:eligible[i][0], score:scores[i]});
  }
  return {rows, invalidRows, conflicts:[...conflicts].sort(), adjudicated:adjudicated(s), conditionStatus, knownOn, knownOnRequired, scoredDays:scores.length, checkpoints,
    firstScore:scores[0] ?? null, score: scores.length ? scores.reduce((a,b)=>a+b,0)/scores.length : null};
}
// Present the full criteria in the published order for the two frozen contracts.
forecastAudit.rules = function(set){
  const r=set.resolution, cases=set.cases, rows=[];
  if(!r?.criteria)return rows;
  const fixed=["iran","redsea"].includes(set.id) && r.date==="2027-02-28" &&
    cases.length===3 && ["esc","settle","base"].every(id=>cases.some(c=>c.id===id));
  const ordered=fixed?["esc","settle","base"].map(id=>cases.find(c=>c.id===id)):cases;
  for(const [i,c] of ordered.entries()){
    rows.push({title:(fixed?(i+1)+". ":"")+c.name,detail:r.criteria[c.id]||"Criterion unavailable"});
  }
  if(r.criteria.other&&!cases.some(c=>c.id==="other")){
    rows.push({title:(fixed?"4. ":"")+"Other · 0% assigned",detail:r.criteria.other});
    rows.push({title:"If Other occurs",detail:"The observed value is 1 for Other and 0 for each named case. Other alone adds 1 to the daily score."});
  }
  if(fixed && set.id==="redsea")rows.push({title:"Timing to verify at resolution",detail:"The summary refers to ongoing hostilities on 28 February. The detailed criterion uses strikes in the preceding 30 days. The adjudicator must explain any difference."});
  rows.push({title:"Brier score",detail:"For each valid date before resolution, sum squared differences between probabilities (0 to 1) and observed values. Average across dates. Exclude escalation forecasts from the day the result was knowable. Lower is better."});
  return rows;
};
if (typeof module !== "undefined") module.exports = forecastAudit;
