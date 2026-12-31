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
  function render(id, snapshot, short, now=Date.now()){
    const d=snapshot?.strategy, p=d?.profiles?.[id];
    if(!p || d.version!==1)return "";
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
      <p class="note">Research only · no score impact</p>
      ${id==="hormuz"?capacity(snapshot.capacityComparison,now)+source(d.record,live):""}
      ${cases?"<h3>Competing explanations</h3>":""}
      <p class="note">${live?`72h headline matches · ${esc(d.updated.slice(0,16).replace("T"," "))} UTC${d.partial?" · partial coverage":""}. Each event counts once per topic. Matches can overlap and do not confirm a theory.`:"Current headline matches unavailable."}</p>
      ${cases}
      ${posts?`<p class="note">Background · Dec 2026 · ${posts}</p>`:""}
      <h3>Connections to test</h3><p class="note">Possible effects. Counts use the linked theatre’s headlines.</p>${links}</section>`;
  }
  window.MenaStrategicDesk={render};
})();
