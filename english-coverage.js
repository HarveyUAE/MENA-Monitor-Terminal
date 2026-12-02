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

  window.MenaEnglish={text,event};
})();
