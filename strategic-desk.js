// Read-only theatre detail. The feed and maritime producer have independent clocks.
(function(){
  const esc = value => String(value ?? "").replace(/[&<>"']/g, c =>
    ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"})[c]);
  const external = (url, label) => `<a href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(label)} ↗</a>`;
  const amount = n => Number.isFinite(n) ? n.toLocaleString("en-GB") : "—";
  const barrels = n => !Number.isFinite(n)?"—":n>=1e6?(n/1e6).toFixed(2)+"m":n>=1e3?Math.round(n/1e3)+"k":String(n);
  const signed = n => (n>0?"+":"")+n.toFixed(1);
  const date = s => new Date(s).toLocaleDateString("en-GB",{day:"numeric",month:"short",timeZone:"UTC"});
  const moved = n => n===0?"did not change":(n>0?"rose ":"fell ")+Math.abs(n).toFixed(1)+"%";
  function capacity(c,now) {
    if(!c || !Array.isArray(c.rows) || c.rows.length!==4) return "";
    const age = now-Date.parse(c.through);
    if(!(age>=864e5 && age<3*864e5 && Date.parse(c.through)-Date.parse(c.prior)===7*864e5))return "";
    const labels=["All crossings","Oil tankers out","Est. barrels/day","Est. barrels/tanker"];
    const rows=c.rows.map(({before,after,change},i)=>`<tr><th scope="row">${labels[i]}</th><td>${(i>1?barrels:amount)(before)}</td><td>${(i>1?barrels:amount)(after)}</td><td>${Number.isFinite(change)?signed(change)+"%":"—"}</td></tr>`).join("");
    return `<h3 class="sub">Are ships and oil recovering together?</h3>
      ${Number.isFinite(c.gap)?`<p class="sd-gap">In a week, crossings ${moved(c.rows[0].change)} and the oil they carried ${moved(c.rows[2].change)}, by estimate.</p>`:""}
      <table><caption>Seven days to</caption><thead><tr><th scope="col">Measure</th><th scope="col">${date(c.prior)}</th><th scope="col">${date(c.through)}</th><th scope="col">Change</th></tr></thead><tbody>${rows}</tbody></table>
      <p class="note">Tracked vessels only; oil is estimated from tanker size and late signals can revise it. ${c.oilDays<14?`Oil was recorded on ${amount(c.oilDays)} of 14 days and the rest count as zero. `:""}${external("https://hormuz.data-tracking.net/","Tracker")}</p>`;
  }
  // One bulletin repeated by several outlets is one count. It is about December, so it leaves with the first week of January.
  function source(record,live,now){
    if(!record || !/^https:\/\/www\.ukmto\.org\/-\/media\//.test(record.url) || now-Date.parse("2026-12-31")>8*864e5)return "";
    const pairs=live?Object.entries(record.credits||{}):[], named=pairs.filter(([,ok])=>ok).map(([name])=>name);
    const unknown=pairs.filter(([,ok])=>!ok).map(([name])=>name);
    return `<details><summary id="sd-record">22 ships hit in December: one source behind the figure</summary>
      <p>The count is from ${external(record.url,"JMIC, 31 Dec 2026, §2B")}. Mine claims remained unconfirmed.${named.length?` ${esc(named.join(", "))} ${named.length===1?"credits":"credit"} it, so ${named.length===1?"it adds":"they add"} no second confirmation.`:""}${unknown.length?` ${esc(unknown.join(", "))} ${unknown.length===1?"gives":"give"} the same figure without a source.`:""}</p></details>`;
  }
  function review(id,feed,d,short,now){
    const p=d?.profiles?.[id], age=now-Date.parse(feed?.updated);
    if(!p||d.version!==1||d.paused||!feed||feed.curatedOnly||feed.moderationRevision||feed.heldTitleKeys?.length||
       feed.coverage?.servedStale||feed.updated!==d.updated||!(age>=0&&age<=108e5))return "";
    const events=new Map(feed.events.map(e=>[e.eventId,e]));
    for(const [k,r] of Object.entries(d.refs)){
      const e=events.get(k);
      if(!e||!e.digestEligible||e.offTheatre||e.contested||e.evidence?.status!=="confirmed"||
         !e.evidence.contestChecked||!e.evidence.provenance||e.theatre!==r.theatre||e.newFactAt!==r.at||
         e.evidenceRevision!==r.evidenceRevision||e.materialRevision!==r.revision)return "";
      let n=2166136261;
      for(const ch of e.title)n=Math.imul(n^ch.codePointAt(0),16777619)>>>0;
      if(n!==r.titleKey)return "";
    }
    const sources=keys=>keys.map(k=>{
      const e=events.get(k),r=d.refs[k];
      if(!e||!r||!/^[A-Za-z0-9_-]{1,40}$/.test(k))return "";
      return `<p><a href="#wires/story/${k}">${esc(e.title)}</a> · ${date(r.at)} · ${esc(r.basis)}</p>`;
    }).join("");
    const STATE={"Supporting evidence":"supported","Contrary evidence":"challenged","Mixed evidence":"mixed"};
    /* Two models read the same headlines apart. Their view is shown once there is one; how often such reports recur is shown
       only when enough days have been counted (theatre_research.estimate), never a promise that it is being collected. */
    function assessment(c){
      const a=c.confidence||{}, out=[];
      if(Array.isArray(c.votes)&&c.votes.length===2)out.push(c.votes[0]===c.votes[1]?`Two AI readings agree: ${esc(c.votes[0].toLowerCase())}.`:`Two AI readings differ: ${esc(c.votes[0].toLowerCase())} and ${esc(c.votes[1].toLowerCase())}.`);
      if(Number.isFinite(a.rate)&&a.n>0&&Number.isFinite(a.hits))out.push(`New reports like this came on ${esc(a.hits)} of ${esc(a.n)} days checked. That is how often it is reported, not the odds of an event.`);
      return out.length?`<p class="note">${out.join(" ")}</p>`:"";
    }
    const seen=p.cases.filter(c=>c.supporting.length+c.contrary.length), quiet=p.cases.filter(c=>!(c.supporting.length+c.contrary.length));
    const paired=p.links.filter(l=>/^[a-z]+$/.test(l.to)&&l.here.length&&l.there.length);
    return `<h3 class="sub">What confirmed reports say</h3>
      ${seen.map((c,i)=>`<details><summary id="sd-evidence-${i}">${esc(c.statement)} <span class="sd-state" data-state="${STATE[c.state]||""}">${STATE[c.state]||""}</span></summary>
      ${c.supporting.length&&c.contrary.length?"<p><b>For</b></p>":""}${sources(c.supporting)}${c.contrary.length?"<p><b>Against</b></p>"+sources(c.contrary):""}
      ${assessment(c)}<p><b>Next check:</b> ${esc(c.test)}</p></details>`).join("")||`<p class="note">No confirmed report in 72 hours settles any of the ${p.cases.length} questions below.</p>`}
      ${paired.length?`<details><summary id="sd-pairs">Also seen in another theatre (${paired.length})</summary><p class="note">Happening together does not show that one caused the other.</p>
        ${paired.map(l=>`<p><a href="#theatres/${l.to}">${esc(short(l.to))}</a> · ${esc(l.label)}</p>${sources(l.here.concat(l.there))}`).join("")}</details>`:""}
      ${quiet.length?`<details><summary id="sd-open">Still open (${quiet.length})</summary><ul class="sd-list">${quiet.map(c=>`<li><b>${esc(c.statement)}</b><br>${esc(c.test)}</li>`).join("")}</ul></details>`:""}
      <p class="note">Automated, from confirmed headlines of the past 72 hours.${d.partial?" Some sources could not be read, so a gap here is not a finding.":""} It does not change the risk level.</p>`;
  }
  function render(id, snapshot, short, now=Date.now(),feed,ledger){
    let block="";
    try{block=review(id,feed,ledger,short,now)}catch{}
    const wrap=body=>body.trim()?`<section class="sd" aria-label="Strategic analysis">${body}</section>`:"";
    const d=snapshot?.strategy, p=d?.profiles?.[id];
    if(!p || d.version!==1)return wrap(block);
    const age=now-Date.parse(d.updated), live=d.fresh && age>=0 && age<=108e5;
    const count=n=>live && n>0?` <small>${n} related ${n===1?"story":"stories"}</small>`:"";
    const cases=p.cases.map((c,i)=>`<details><summary id="sd-case-${i}">${esc(c.name)}${count(c.leads)}</summary>
        <p>${esc(c.idea)}</p><p><b>Test:</b> ${esc(c.test)}</p></details>`).join("");
    const routes=p.links.filter(x=>/^[a-z]+$/.test(x.to));
    const links=routes.map(x=>{
      const a=x.incoming?x.to:id, b=x.incoming?id:x.to;
      return `<li><a href="#theatres/${x.to}">${esc(short(a))} → ${esc(short(b))}</a>${count(x.leads)}<br>${esc(x.question)} ${esc(x.watch)}</li>`;
    }).join("");
    const posts=p.posts.filter(([h,n])=>/^\w{1,15}$/.test(h)&&/^\d{18,20}$/.test(n))
        .map(([h,n])=>external("https://x.com/"+h+"/status/"+n,"@"+h)).join(", ");
    return wrap(`${id==="hormuz"?capacity(snapshot.capacityComparison,now)+source(d.record,live,now):""}${block}
      ${cases?`<h3 class="sub">Competing explanations</h3>${cases}${posts?`<p class="note">Drawn in part from posts by ${posts}</p>`:""}`:""}
      ${links?`<details><summary id="sd-links">How it could reach other theatres (${routes.length})</summary><ul class="sd-list">${links}</ul></details>`:""}`);
  }
  window.MenaStrategicDesk={render};
})();
