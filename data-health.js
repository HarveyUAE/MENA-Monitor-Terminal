(() => {
  const SITUATION_INTERVAL = 60 * 60e3;   // read every 15 minutes; one slow round is no gap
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
    const dubai = value => new Intl.DateTimeFormat("en-GB", {day:"numeric", month:"short", hour:"2-digit", minute:"2-digit", timeZone:"Asia/Dubai"}).format(Date.parse(value));
    return "Some official sanctions notices may be missing: " + affected.map(row =>
      row.name + (validTime(row.lastSuccessAt) ? " was last read on " + dubai(row.lastSuccessAt) + " Dubai" :
        " has not been read yet")).join("; ") + ".";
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
      ["Country scores", dates("scorecards", row => row.asOf)],
      ["Research publication", dates("research", row => row.date)],
      ["Gulf equities collector check", dates("markets", row => row.autoCheckedAt)],
    ];
  }

  function render(element, {feed, desk, situation:status}, esc) {
    const isCount = value => Number.isInteger(value) && value >= 0;
    const count = value => isCount(value) ? value : "—";
    const validRatio = (value, total) => isCount(value) && isCount(total) && value <= total;
    const ratio = (value, total, label, fallback = "Coverage unavailable") => validRatio(value, total)
      ? `${value} of ${total} ${label}` : fallback;
    const summary = (title, value, total, label) => {
      const meter = validRatio(value, total) && total > 0
        ? `<meter aria-hidden="true" min="0" max="${total}" value="${value}" style="inline-size:5rem;block-size:.65rem"></meter>` : "";
      return `<summary style="padding-block:.25rem;cursor:pointer">${title}
        <span class="note" style="display:flex;align-items:center;flex-wrap:wrap;gap:.25rem .5rem;margin:0;padding-inline-start:1rem">
          ${meter}<span>${ratio(value, total, label)}</span>
        </span>
      </summary>`;
    };
    const feeds = feed?.sources;
    const official = status.sources.filter(source => source.kind === "official");
    const succeeded = sources => sources.filter(source => source.status === "ok").length;
    const newsHealth = Object.values(feed?.health || {}).sort((a,b) =>
      (b.fails || 0) - (a.fails || 0));
    const time = value => esc(formatTime(value));
    const row = (label, value) => `<tr><th scope="row">${esc(label)}</th><td>${value}</td></tr>`;
    const table = (label, rows) => `<div class="scroll" tabindex="0" role="region" aria-label="${label}"><table class="t"><tbody>${rows.join("")}</tbody></table></div>`;
    const html = `
      ${status.warning ? `<p class="stale">${esc(status.warning)}</p>` : ""}
      <details>${summary("News feeds", feeds?.usable, Number.isInteger(feeds?.configured) ? feeds.configured - (feeds.standby || 0) : null, "usable at the last check")}
        ${table("News coverage",[
          row("Attempted feeds", ratio(feeds?.attempted, feeds?.configured, "configured feeds", count(feeds?.attempted))),
          row("Reachable feeds", ratio(feeds?.reachable, feeds?.attempted, "attempted feeds", count(feeds?.reachable))),
          row("Usable feeds", ratio(feeds?.usable, feeds?.reachable, "reachable feeds", count(feeds?.usable))),
          row("Standby feeds", count(feeds?.standby)),
          row("Last attempt", time(feed?.coverage?.attemptedAt || feed?.checkedAt)),
          row("Last success", time(feed?.lastSuccessfulCheck)),
          row("Collector state", esc(feed?.coverage?.state || "Unavailable")),
          ...newsHealth.map(source => row(source.name, `${esc(source.status || "Unknown")} · Last success ${time(source.lastOk)}`)),
        ])}
      </details>
      <details>${summary("Timeline and official sources", succeeded(status.sources),
        status.checkedAt ? status.sources.length : null, "read at the last check")}
        ${table("Situation coverage",[
          row("Last completed snapshot", time(status.checkedAt)),
          row("Latest request", status.failed ? "Failed" : status.checkedAt ? "Snapshot available" : "Pending"),
          row("Successful official checks", ratio(succeeded(official), status.checkedAt ? official.length : null, "official sources")),
          ...status.sources.map(source => row(source.name, `${esc(sourceState[source.status] || "Unknown")} ·
            ${esc((source.scopes || []).join(", "))} · Checked ${time(source.checkedAt)} · Last success ${time(source.lastSuccessAt)}`)),
        ])}
      </details>
      <details>${summary("Notes on the timeline", status.matched,
        status.checkedAt ? status.total : null, "events have a note written from their current reports")}
        ${table("Assessment and desk clocks",[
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

  /** The newest accuracy check that counts (data/accuracy.json), as a sentence for the method page. */
  function accuracy(doc, day) {
    const check = (Array.isArray(doc?.checks) ? doc.checks : []).find(row => row?.trusted === true);
    const {severity, label, grouping} = check?.agreed || {}, counts = [check?.right, severity, label, grouping];
    if (!counts.every(n => Number.isInteger(n) && n >= 0 && n <= check.stories) || !Number.isFinite(Date.parse(check.at))) return "";
    return `On ${day(check.at)} it agreed with the severity of ${severity}, the source label of ${label} and the grouping of reports in ${grouping}. It agreed on all three for ${check.right}. The target is 45.`;
  }

  globalThis.MenaDataHealth = {currentAssessment, sanctions, situation, deskClocks, accuracy, render};
})();
