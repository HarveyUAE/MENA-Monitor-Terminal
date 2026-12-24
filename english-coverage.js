(() => {
  "use strict";
  const text=value=>typeof value==="string" && !/\p{Script=Arabic}/u.test(value);
  function event(row) {
    if (!Array.isArray(row?.reports)) return [];
    let changed=false;
    const reports=row.reports.flatMap(report=>{
      if(!text(report.title)) {changed=true;return []}
      if(report.excerpt && !text(report.excerpt)) {changed=true;return [{...report,excerpt:""}]}
      return [report];
    });
    if(!reports.length)return [];
    if(!changed&&text(row.title))return [row];
    const lead=reports.find(report=>report.id===row.leadId)||reports.find(report=>report.kind==="official")||reports[0];
    const origins=[...new Set(reports.map(report=>report.origin).filter(Boolean))];
    const status=reports.some(report=>report.kind==="official")?"official":origins.length>=2?"corroborated":
      new Set(reports.map(report=>report.publisher)).size>=2?"multiple":"single";
    const latest=reports.map(report=>report.publishedAt).filter(Boolean).sort().at(-1);
    return [{...row,reports,origins,status,leadId:lead.id,title:lead.title,publishedAt:lead.publishedAt,precision:lead.precision,
      clockLabel:lead.clockLabel,materialReportAt:latest,latestReportAt:latest,insight:null,evidenceVersion:""}];
  }

  // Older published feeds may still carry a misclassified group until the next refresh.
  function sportsFeature(title) {
    return /\b(?:pitch[- ]inva(?:sions?|ders?)|invad(?:e[sd]?|ing) (?:the |a )?(?:football |soccer |cricket )?pitch)\b/i.test(title) &&
      !/\b(?:kill\w*|injur\w*|dead|attack\w*|bomb\w*|massacre|strike[s]?|missiles?|shoot\w*|gunfire|troops|airstrikes?|stampede|blast\w*|explosion\w*)\b/i.test(title)
    || /^(?:football|soccer|cricket|tennis)\s*:|\b(?:Pro League|Super Cup|Champions League)\b/i.test(title) &&
    !/\b(?:kill\w*|injur\w*|dead|deaths?|dies|died|bomb\w*|massacre|missiles?|drones?|gunfire|gunm[ae]n|troops|airstrikes?|air strikes?|stampede|blast\w*|explosion\w*)\b/i.test(title);
  }
  window.MenaEnglish={text,event,sportsFeature};
})();
