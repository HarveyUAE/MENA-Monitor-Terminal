(() => {
  "use strict";
  const hash = value => typeof value === "string" && /^[a-f0-9]{64}$/.test(value);
  function update(row) {
    const claim = row?.approvedUpdate;
    if (claim?.version !== 2 || claim.kind !== "publisher-excerpt"
        || !hash(claim.claimId) || !hash(row.sourceId) || !hash(row.sourceVersion)
        || claim.sourceId !== row.sourceId || claim.sourceVersion !== row.sourceVersion
        || typeof claim.text !== "string" || !claim.text.trim() || claim.text.length > 300) return null;
    return claim;
  }

  function eventUpdates(group, event) {
    if (!event?.eventId || !hash(event.evidenceRevision) || !Array.isArray(event.evidenceSources)) return [];
    const versions = new Map(event.evidenceSources);
    const valid = group.filter(row => row.eventKey === event.key && row.eventId === event.eventId
      && row.evidenceRevision === event.evidenceRevision && versions.get(row.sourceId) === row.sourceVersion && update(row));
    const seen = new Set();
    return valid.sort((a, b) => Date.parse(b.t) - Date.parse(a.t)).filter(row => {
      const ids = [row.reportingOrigin || row.source || row.sourceId, update(row).text];
      if (ids.some(id => seen.has(id))) return false;
      ids.forEach(id => seen.add(id));
      return true;
    }).slice(0, 2);
  }
  window.MenaNewsEvidence = {update, eventUpdates};
})();
