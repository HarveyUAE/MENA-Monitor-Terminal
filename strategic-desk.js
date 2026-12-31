// Read-only theatre detail. The feed and maritime producer have independent clocks.
(function(){
  const esc = value => String(value ?? "").replace(/[&<>"']/g, c =>
    ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"})[c]);
  const external = (url, label) => `<a href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(label)} ↗</a>`;
  const amount = n => Number.isFinite(n) ? n.toLocaleString("en-GB") : "—";
  const signed = n => (n>0?"+":"")+n.toFixed(1);
  const date = s => new Date(s).toLocaleDateString("en-GB",{day:"numeric",month:"short",timeZone:"UTC"});
  function capacity(c,now) {
    const missing = '<p class="note">No comparable recent weeks for traffic and outbound oil.</p>';
    if(!c || !Array.isArray(c.rows) || c.rows.length!==4) return missing;
    const age = now-Date.parse(c.through);
    if(!(age>=864e5 && age<3*864e5 && Date.parse(c.through)-Date.parse(c.prior)===7*864e5))return missing;
    const labels=["All crossings","Oil tankers out","Est. barrels/day","Est. barrels/tanker"];
    const rows=c.rows.map(({before,after,change},i)=>`<tr><th scope="row">${labels[i]}</th><td>${amount(before)}</td><td>${amount(after)}</td><td>${Number.isFinite(change)?signed(change)+"%":"—"}</td></tr>`).join("");
    return `<h3>Traffic and oil flows</h3>
      ${Number.isFinite(c.gap)?`<p class="sd-gap">Crossings changed by ${signed(c.rows[0].change)}% and estimated oil by ${signed(c.rows[2].change)}%. <strong>${Math.abs(c.gap).toFixed(1)} percentage points apart.</strong></p>`:""}
      <table><caption>Seven days ending · UTC</caption><thead><tr><th scope="col">Measure</th><th scope="col">${date(c.prior)}</th><th scope="col">${date(c.through)}</th><th scope="col">Change</th></tr></thead><tbody>${rows}</tbody></table>
      <p class="note">Provisional, tracked vessels only. All crossings include both directions. Oil is estimated from outbound vessel capacity. Cargo, fleet downtime and causes remain unknown. Late tracking can revise these figures. ${c.oilDays<14?`Oil records on ${amount(c.oilDays)}/14 days. Other observed days count as zero. `:""}${external("https://hormuz.data-tracking.net/","Tracker")}</p>`;
  }
  function source(record,live){
    if(!record || !/^https:\/\/www\.ukmto\.org\/-\/media\//.test(record.url))return "";
    const pairs=live?Object.entries(record.credits):[], named=pairs.filter(([,ok])=>ok).map(([name])=>name);
    const unknown=pairs.filter(([,ok])=>!ok).map(([name])=>name);
    return `<details><summary id="sd-record">Source check · 22 vessels struck</summary>
      <p>${external(record.url,"JMIC · 31 Dec 2026, §2B")} reports 22 vessels struck in December. Mine claims remained unconfirmed.</p>
      ${pairs.length?`<p>${pairs.length} matching outlets · ${named.length} name JMIC. ${named.length?"One underlying count.":""}</p>
      ${named.length?`<p>Explicit credit · ${esc(named.join(", "))}</p>`:""}
      ${unknown.length?`<p>Unresolved · ${esc(unknown.join(", "))}</p>`:""}`:""}
      <p class="note">Matching figures do not establish independent reporting or loss of fleet capacity.</p></details>`;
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
    const panel=d.panel;
    function assessment(c){
      const a=c.confidence;
      if(!a)return "";
      const pct=n=>Number.isFinite(n)?Math.round(n*100)+"%":"—";
      const votes=!c.supporting.length&&!c.contrary.length?"No evidence to review":c.votes?`Analyst · ${esc(c.votes[0])} / Challenger · ${esc(c.votes[1])}${c.votes[0]!==c.votes[1]?" · Disagreement":""}`:
        panel?.status==="Reviewed"?"Evidence changed · awaiting next review":"Independent reviews pending";
      return `<p><b>${c.topic?"AI topic relevance":"AI evidence review"}</b> · ${votes}</p>
        <p><b>Historical confidence</b> · ${Number.isFinite(a.calibrated)?pct(a.calibrated)+" from "+esc(a.comparable)+" comparable forecasts":"Collecting outcomes"}</p>
        <p class="note">${esc(a.hits)} matches in ${esc(a.n)} eligible daily samples${Number.isFinite(a.rate)?" · Smoothed frequency "+pct(a.rate)+" · 95% Wilson interval "+pct(a.low)+"–"+pct(a.high):""}${a.scored?" · Brier score "+esc(a.brier)+" over "+esc(a.scored)+" raw forecasts":""} · ${c.due?"Next check from "+esc(c.due.slice(0,16).replace("T"," "))+" UTC":"Awaiting next daily baseline"}</p>`;
    }
    const research=panel?`<details><summary id="sd-discovery">Generated hypothesis · ${p.watch?esc(p.watch.topic):"Awaiting a qualifying theme"}</summary>
      ${p.watch?`<p><b>${esc(p.watch.statement)}</b></p>${sources(p.watch.supporting)}${assessment(p.watch)}`:"<p>No eligible headline matched a monitored theme in this theatre.</p>"}</details>
      <details><summary id="sd-method">Daily AI review · ${esc(panel.status)} · Confidence history</summary>
      <p>${panel.models?esc(panel.models.join(" / "))+" · "+esc(panel.at.slice(0,16).replace("T"," "))+" UTC":"No independent pair available yet."} Open a hypothesis for its two readings. The models work separately. Changes invalidate prior readings.</p>
      <p>Each theatre tracks its most frequent qualifying theme. A match means a new qualifying report in the next daily sample, supporting the proposition or repeating the theme. Days without new eligible theatre coverage are skipped. These are reporting frequencies, not odds of real-world events.</p>
      <p>Frequency requires 30 outcomes with at least five of each kind. Calibration then requires 30 previous forecasts in the same 20-point band. Lower Brier scores indicate smaller errors.</p></details>`:"";
    const day=d.days.at(-1);
    return `<h3>Evidence review · ${p.cases.filter(c=>c.supporting.length+c.contrary.length).length} of ${p.cases.length} with matches</h3>
      <p class="note">${esc(d.updated.slice(0,16).replace("T"," "))} UTC · 72h headline screen${d.partial?" · partial coverage":""}. Matches are leads. Gaps are unknown. No score impact.</p>${research}
      ${p.cases.map((c,i)=>`<details><summary id="sd-evidence-${i}">${esc(c.statement)} · ${esc(c.state)}</summary>
      <p><b>Supporting · ${c.supporting.length}</b></p>${sources(c.supporting)}
      <p><b>Contrary · ${c.contrary.length}</b></p>${sources(c.contrary)}
      ${assessment(c)}<p><b>Next check</b> · ${esc(c.test)}</p>
      ${c.history.slice(-5).reverse().map(h=>`<p class="note">${esc(h.at.slice(0,16).replace("T"," "))} UTC · ${esc(h.why)} · ${esc(h.forCount)} supporting / ${esc(h.againstCount)} contrary</p>`).join("")}</details>`).join("")}
      ${p.candidate?"<p>Follow-up · Is this an isolated event?</p>"+sources([p.candidate]):""}
      <details><summary id="sd-pairs">Cross-theatre checks · ${p.links.filter(l=>l.here.length&&l.there.length).length} paired</summary>
      <p class="note">Concurrent topics do not establish causation.</p>
      ${p.links.filter(l=>/^[a-z]+$/.test(l.to)).map(l=>`<p><a href="#theatres/${l.to}">${esc(short(l.to))}</a> · ${esc(l.label)} · ${l.here.length&&l.there.length?"Both sides observed":"Incomplete"}</p>${sources(l.here.concat(l.there))}`).join("")}</details>
      <details><summary id="sd-daily">Regional brief · ${esc(day.active)} hypotheses with matches · ${esc(day.mixed)} mixed</summary>
      <p class="note">Latest sample per Dubai day across all theatres. Only confirmed events passing the source, timing and wording checks qualify.</p>
      ${d.days.slice().reverse().map(x=>`<p>${esc(x.date)} · ${esc(x.eligible)} of ${esc(x.reviewed)} events eligible · ${esc(x.active)} hypotheses with matches · ${esc(x.mixed)} mixed</p>`).join("")}</details>`;
  }
  function render(id, snapshot, short, now=Date.now(),feed,ledger){
    let block="";
    try{block=review(id,feed,ledger,short,now)}catch{}
    const d=snapshot?.strategy, p=d?.profiles?.[id];
    if(!p || d.version!==1)return block?`<section class="sd" aria-label="Strategic analysis"><h3>Strategic analysis</h3>${block}</section>`:"";
    const age=now-Date.parse(d.updated), live=d.fresh && age>=0 && age<=108e5;
    const count=n=>live && Number.isInteger(n)?` · ${n} topic ${n===1?"match":"matches"}`:"";
    const cases=p.cases.map((c,i)=>`<details><summary id="sd-case-${i}">${esc(c.name)}${count(c.leads)}</summary>
        <p>${esc(c.idea)}</p><p><b>Test</b> · ${esc(c.test)}</p></details>`).join("");
    const links=p.links.filter(x=>/^[a-z]+$/.test(x.to)).map(x=>{
      const a=x.incoming?x.to:id, b=x.incoming?id:x.to;
      return `<div class="sd-route"><a href="#theatres/${x.to}">${esc(short(a))} → ${esc(short(b))}</a>
        <small>${esc(count(x.leads))}</small><p>${esc(x.question)} ${esc(x.watch)}</p></div>`;
    }).join("");
    const posts=p.posts.filter(([h,n])=>/^\w{1,15}$/.test(h)&&/^\d{18,20}$/.test(n))
        .map(([h,n])=>external("https://x.com/"+h+"/status/"+n,"@"+h)).join(" · ");
    return `<section class="sd" aria-label="Strategic analysis"><h3>Strategic analysis</h3>
      <p class="note">Research only · no score impact</p>${block}
      ${id==="hormuz"?capacity(snapshot.capacityComparison,now)+source(d.record,live):""}
      ${cases?"<h3>Competing explanations</h3>":""}
      <p class="note">${live?`72h headline matches · ${esc(d.updated.slice(0,16).replace("T"," "))} UTC${d.partial?" · partial coverage":""}. Each event counts once per topic. Matches can overlap and do not confirm a theory.`:"Current headline matches unavailable."}</p>
      ${cases}
      ${posts?`<p class="note">Background · Dec 2026 · ${posts}</p>`:""}
      <h3>Connections to test</h3><p class="note">Possible effects. Counts use the linked theatre’s headlines.</p>${links}</section>`;
  }
  window.MenaStrategicDesk={render};
})();
