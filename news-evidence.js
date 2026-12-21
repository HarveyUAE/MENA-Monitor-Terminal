(() => {
  "use strict";
  const hash = value => typeof value === "string" && /^[a-f0-9]{64}$/.test(value);
  function validCitation(source) {
    try {
      const url = new URL(source.url);
      return url.protocol === "https:" && !url.username && !url.password &&
        typeof source.publisher === "string" && Boolean(source.publisher.trim()) &&
        typeof source.title === "string";
    } catch {
      return false;
    }
  }
  function update(row) {
    const claim = row?.approvedUpdate;
    if (claim?.version !== 2 || !["publisher-excerpt","reviewed-claim"].includes(claim.kind)
        || !hash(claim.claimId) || !hash(row.sourceId) || !hash(row.sourceVersion)
        || claim.sourceId !== row.sourceId || claim.sourceVersion !== row.sourceVersion
        || typeof claim.text !== "string" || !claim.text.trim() || claim.text.length > 300) return null;
    if (claim.kind === "reviewed-claim" && (!Array.isArray(claim.citations) ||
        !claim.citations.length || claim.citations.length > 4 || !claim.citations.every(validCitation))) return null;
    if (claim.kind === "reviewed-claim" && "expiresAt" in claim) {
      const now = Date.now(), start = Date.parse(claim.reviewedAt), end = Date.parse(claim.expiresAt);
      if (!(start <= now && now < end && end - start <= 7 * 86400000)) return null;
    }
    return claim;
  }

  function citations(row) {
    const claim = update(row);
    return claim?.citations || (claim ? [{url:row.url,publisher:row.source || "Source",title:row.title || ""}]
      .filter(validCitation) : []);
  }

  function eventUpdates(group, event, focusedReport) {
    if (!event?.eventId || !hash(event.evidenceRevision) || !Array.isArray(event.evidenceSources)) return [];
    const versions = new Map(event.evidenceSources.filter(pair=>Array.isArray(pair)&&pair.length===2));
    const displayed = recordTitle(focusedReport?.title || event.title);
    const eventLead = displayed === recordTitle(event.title);
    function matchesDisplay(row) {
      if (update(row).kind==="reviewed-claim" && eventLead) return true;
      if (displayed && recordTitle(row.title)!==displayed) return false;
      if (!focusedReport?.url) return true;
      return row.sourceId===focusedReport.sourceId && recordUrl(row.url)===recordUrl(focusedReport.url);
    }
    const valid = group.filter(row => row.eventKey === event.key && row.eventId === event.eventId
      && row.evidenceRevision === event.evidenceRevision && versions.get(row.sourceId) === row.sourceVersion && update(row)
      && (update(row).kind==="reviewed-claim" || (!event.evidence?.partisanOnly
        && !["partisan","state","social","osint"].includes(row.label)))
      && matchesDisplay(row));
    const seen = new Set();
    return valid.sort((a, b) => Number(update(b).kind==="reviewed-claim")-Number(update(a).kind==="reviewed-claim")
      || Date.parse(b.t) - Date.parse(a.t)).filter(row => {
      const ids = [row.reportingOrigin || row.source || row.sourceId, update(row).text, ...citations(row).map(source=>source.url)];
      if (ids.some(id => seen.has(id))) return false;
      ids.forEach(id => seen.add(id));
      return true;
    }).slice(0, 2);
  }
  function visibleEventUpdate(group, event, activeUpdate, lead) {
    // Outside the ranked digest, a single report can show its own current excerpt.
    // Never attach it to another headline or bypass a mismatched event manifest.
    if (!event && group.length === 1) {
      const row = group[0];
      if (row.eventKey && !row.eventId && !row.evidenceRevision &&
          update(row)?.kind === "publisher-excerpt" && activeUpdate(row)) return row;
    }
    return eventUpdates(group, event, lead).find(activeUpdate) || null;
  }

  function recordUrl(value) {
    try {
      const url = new URL(value);
      for (const key of [...url.searchParams.keys()]) {
        if (/^(utm_|at_)/i.test(key) || key==="traffic_source") url.searchParams.delete(key);
      }
      return url.protocol==="https:" && !url.username && !url.password ? url.href : "";
    } catch {
      return "";
    }
  }

  function recordTitle(value) {
    return String(value || "").normalize("NFC").replace(/[‘’]/g,"'").replace(/\s+/g," ").trim().toLowerCase();
  }

  function fromReports(feed, reports) {
    if (feed?.newsEvidenceSchema!==2 || !Array.isArray(reports)) return null;
    const records = new Set(reports.map(report=>[recordUrl(report.url),recordTitle(report.title)].join("\n")));
    const matching = (feed.items||[]).filter(row=>recordUrl(row.url) && records.has([recordUrl(row.url),recordTitle(row.title)].join("\n")));
    for (const event of feed.events||[]) {
      const row = eventUpdates(matching,event)[0];
      if (row) return row;
    }
    return null;
  }

  function statusLabel(row) {
    const status=update(row)?.status;
    return status==="disputed" ? "Disputed or differing accounts" : status==="official-statement" ? "Official statement" : "";
  }

  window.MenaNewsEvidence = {update, citations, eventUpdates, visibleEventUpdate, fromReports, statusLabel};
})();
