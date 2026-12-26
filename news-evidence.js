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
    // Keep version-bound claims intact. Fall back to the cleaned publisher summary for promotional excerpts.
    if (claim.kind==="publisher-excerpt" && window.MenaStorySummary?.publisherText &&
        window.MenaStorySummary.publisherText(claim.text)!==claim.text.trim()) return null;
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

  /* A headline that another report denies, so the reader sees both. Headlines only, no AI: a denial and a claim that name the same
     thing, two particular names or tankers and mines in the same waters. Nothing is said about who is right. A wrong label is worse
     than a missing one: a country in common is not enough, since it is often the one speaking, and "shows no evidence" is no denial. */
  const DENIAL=/\b(?:den(?:y|ies|ied)|denial|lying\W{1,3}about|not mines|did not|(?:finds?|found) no evidence|lacks? evidence|no evidence (?:of|that)|refutes?|rejects?\b.{0,40}\bclaims?)\b/i;
  // An answer to a claim, a check of it or its pictures do not make it.
  const ANSWER=/\b(?:reject\w*|refut\w*|disput\w*|false|myths?|mock\w*|fact.?check|footage|video|stocks|bourses)\b/i;
  const EVENT=/\b(?:strikes?|struck|striking|airstrikes?|attack\w*|hit|hits|hitting|explo\w+|mines?|killed|downs?|downed)\b/i;
  const COMMON=new Set(("Claim Claims Claimed Denies Rejects Refutes Three Four Five Seven Eight Nine Saudi-led US-led Iran-backed "+
    "Iran Iranian Iraq Iraqi Israel Israeli Yemen Yemeni Syria Syrian Lebanon Lebanese Gaza Palestinian Saudi Arabia Emirates Qatar Kuwait Oman Bahrain Jordan Egypt "+
    "Turkey Sudan Libya Trump United States American Houthi Houthis Hezbollah Hamas Tehran Baghdad Washington Minister President Foreign Ministry Defense Defence Middle East West Bank Gulf Strait "+
    "Hormuz Drone Drones Strike Strikes Airstrike Airstrikes Army Navy Guard Guards Tanker Tankers Military Revolutionary Attack Attacks Report Reports Reported Says Said Naval Mines Vessels "+
    "Security Official Officials Force Forces Government Killed Missile Missiles Monday Tuesday Wednesday Thursday Friday Saturday Sunday December January February After Over Near With From").split(" "));
  const spelt=title=>title.replace(/\bKata[\u2019']?[ei]b\b/g,"Kataib").replace(/\bSakhr\b/g,"Sakhar");
  const names=title=>new Set((spelt(title).match(/\b[A-Z][\w\u2019'-]{3,}/g)||[]).map(word=>word.replace(/[\u2019'].*$/,"")).filter(word=>word.length>3&&!COMMON.has(word)));
  const mined=title=>/\bmines?\b/i.test(title)&&/\b(?:tankers?|vessels?|ships?|hormuz)\b/i.test(title);
  const WATERS=[/\b(?:hormuz|gulf of oman|persian gulf|arabian gulf|oman)\b/i,/\b(?:red sea|bab el.mandeb|aden|yemen)\b/i,/\bsuez\b/i,/\bblack sea\b/i,/\bmediterranean\b/i];
  const waters=title=>WATERS.flatMap((place,index)=>place.test(title)?[index]:[]);
  // Two different places cannot be one incident; a headline that names none can.
  const together=(a,b)=>!a.length||!b.length||a.some(place=>b.includes(place));
  // To deny laying mines, or to see none on an image, does not deny that a ship hit one.
  const BLAST=/\b(?:hit|hits|hitting|struck|strik\w+|explo\w+|damag\w+|not mines)\b/i;
  const LAID=/\bden\w+ (?:\w+ ){0,3}(?:lay|laid|plant|plac|deploy|sow)\w*/i;
  const seenDenials=new WeakMap();
  function dispute(item,items) {
    const title=String(item?.title||""),at=Date.parse(item?.publishedAt||item?.t||item?.at);
    if(!Array.isArray(items)||!Number.isFinite(at)||DENIAL.test(title)||ANSWER.test(title)||!EVENT.test(title))return null;
    if(!seenDenials.has(items))seenDenials.set(items,items.filter(row=>DENIAL.test(row?.title||"")&&EVENT.test(row.title)&&recordUrl(row.url))
      .map(row=>({row,at:Date.parse(row.publishedAt||row.t),names:names(row.title),mined:mined(row.title)&&BLAST.test(row.title)&&!LAID.test(row.title),waters:waters(row.title)})).filter(row=>Number.isFinite(row.at)).sort((a,b)=>b.at-a.at));
    const own=names(title),mine=mined(title),sea=waters(title);
    return seenDenials.get(items).find(row=>row.at-at<=3*864e5&&at-row.at<=6*36e5&&together(sea,row.waters)&&
      (mine&&row.mined||[...row.names].filter(name=>own.has(name)).length>1))?.row||null;
  }

  window.MenaNewsEvidence = {dispute, update, citations, eventUpdates, visibleEventUpdate, fromReports, statusLabel};
})();
