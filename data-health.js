(() => {
  const SITUATION_INTERVAL = 20 * 60e3;
  const validTime = value => Number.isFinite(Date.parse(value));
  const sourceState = {ok:"Checked", retained:"Previous data retained", unavailable:"Unavailable"};
  const timestamp = value => validTime(value) ? new Date(value).toISOString() : null;
  const latest = values => values.map(timestamp).filter(Boolean).sort().at(-1) || null;
  const formatTime = value => timestamp(value)?.replace("T"," ").replace(/:\d\d\.\d+Z$/," UTC") || "Unavailable";

  function currentAssessment(event, draft) {
    if (!event.evidenceVersion || draft?.evidenceVersion !== event.evidenceVersion ||
        !validTime(draft.generatedAt)) return false;
    const available = new Set(event.reports.map(row => row.id));
    return [draft.what, draft.why, draft.watch].every(line =>
      typeof line?.text === "string" && line.text.trim() && line.text.length <= 450 &&
      Array.isArray(line.refs) && line.refs.every(ref => available.has(ref))) &&
      draft.what.refs.length > 0;
  }

  function sanctions(snapshot, failed, now = Date.now()) {
    if (!snapshot) return failed ? "Official sanctions coverage unavailable" : "";
    const sources = Object.values(snapshot.sources || {}).filter(row =>
      row.kind === "official" && row.scopes?.includes("sanctions"));
    const affected = sources.filter(row => failed || row.status !== "ok" ||
      !validTime(row.lastSuccessAt) || now - Date.parse(row.lastSuccessAt) > SITUATION_INTERVAL);
    if (!sources.length) return "No official sanctions feeds configured";
    if (!affected.length) return "";
    return "Official sanctions coverage degraded · " + affected.map(row =>
      row.name + (validTime(row.lastSuccessAt) ? " last succeeded " + formatTime(row.lastSuccessAt) :
        " has no recorded successful check")).join(" · ");
  }

  function situation(snapshot, drafts, failed) {
    const events = snapshot?.events || [];
    const matched = events.filter(event => currentAssessment(event, drafts[event.id]));
    return {
      checkedAt:snapshot?.checkedAt, failed, sources:Object.values(snapshot?.sources || {}),
      warning:sanctions(snapshot,failed), total:events.length, matched:matched.length,
      assessedAt:latest(matched.map(event => drafts[event.id].generatedAt)),
    };
  }

  function deskClocks(desk) {
    const cols = desk?.cols || {};
    const dates = (key, clock) => latest((cols[key] || []).map(([, row]) => clock(row)));
    return [
      ["Desk edition", timestamp(desk?.asOf)],
      ["Regional outlook", dates("snapshot", row => row.updated || row.asOf)],
      ["Regional risk review", dates("snapshot", row => row.levelsAssessedAt)],
      ["Daily brief", dates("briefs", row => row.publishedAt || row.generatedAt || row.date)],
      ["Scenario assessment", dates("scenarios", row => row.asOf)],
      ["Country risk assessment", dates("scorecards", row => row.asOf)],
      ["Research publication", dates("research", row => row.date)],
      ["Gulf equities collector check", dates("markets", row => row.autoCheckedAt)],
    ];
  }

  function render(element, {feed, desk, situation:status}, esc) {
    const count = value => Number.isInteger(value) ? value : "—";
    const feeds = feed?.sources;
    const newsHealth = Object.values(feed?.health || {}).sort((a,b) =>
      (b.fails || 0) - (a.fails || 0));
    const time = value => esc(formatTime(value));
    const row = (label, value) => `<tr><th scope="row">${esc(label)}</th><td>${value}</td></tr>`;
    const table = (label, rows) => `<div class="scroll" tabindex="0" role="region" aria-label="${label}"><table class="t"><tbody>${rows.join("")}</tbody></table></div>`;
    const html = `
      ${status.warning ? `<p class="stale">${esc(status.warning)}</p>` : ""}
      <details><summary>News coverage and feed checks${feeds ? ` · ${count(feeds.usable)}/${count(feeds.configured)} usable` : ""}</summary>
        ${table("News coverage",[
          row("Configured feeds", count(feeds?.configured)), row("Reachable feeds", count(feeds?.reachable)),
          row("Usable feeds", count(feeds?.usable)), row("Last attempt", time(feed?.coverage?.attemptedAt || feed?.checkedAt)),
          row("Last success", time(feed?.lastSuccessfulCheck)),
          row("Collector state", esc(feed?.coverage?.state || "Unavailable")),
          ...newsHealth.map(source => row(source.name, `${esc(source.status || "Unknown")} · Last success ${time(source.lastOk)}`)),
        ])}
      </details>
      <details><summary>Situation and official source checks${status.sources.length ?
        ` · ${status.sources.filter(source => source.status === "ok").length}/${status.sources.length} checked` : ""}</summary>
        ${table("Situation coverage",[
          row("Last completed snapshot", time(status.checkedAt)),
          row("Latest request", status.failed ? "Failed" : status.checkedAt ? "Snapshot available" : "Pending"),
          ...status.sources.map(source => row(source.name, `${esc(sourceState[source.status] || "Unknown")} ·
            ${esc((source.scopes || []).join(", "))} · Checked ${time(source.checkedAt)} · Last success ${time(source.lastSuccessAt)}`)),
        ])}
      </details>
      <details><summary>Assessments and desk publication times${status.checkedAt ?
        ` · ${status.matched}/${status.total} drafts match current evidence` : ""}</summary>
        ${table("Assessment and desk clocks",[
          row("Drafts matching current evidence", status.checkedAt ? `${status.matched} of ${status.total}` : "Unavailable"),
          row("Latest matching draft", time(status.assessedAt)),
          ...deskClocks(desk).map(([label, stamp]) => row(label, time(stamp))),
        ])}
      </details>`;
    if (element._lastHealth === html) return;
    const open = [...element.querySelectorAll("details")].map(detail => detail.open);
    element._lastHealth = html;
    element.innerHTML = html;
    element.querySelectorAll("details").forEach((detail,index) => detail.open = Boolean(open[index]));
  }

  globalThis.MenaDataHealth = {currentAssessment, sanctions, situation, deskClocks, render};
})();
