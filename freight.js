// Quotes and baselines are observations of the same route and container size.
(async () => {
  const box = document.getElementById("freightRates");
  const money = n => n.toLocaleString("en-US", { style:"currency", currency:"USD", maximumFractionDigits:0 });
  const date = s => new Date(s).toLocaleDateString("en-GB", { day:"numeric", month:"short", year:"numeric", timeZone:"UTC" });
  function add(parent, tag, text) {
    const el = document.createElement(tag);
    el.textContent = text;
    parent.append(el);
    return el;
  }
  try {
    const path = "data/shipping.json";   // Today's cost panel reads the same file: one download serves both
    const {rates} = await (window.menaSiteJson ? window.menaSiteJson(path) : fetch(path, {cache:"no-cache"}).then(r => { if (!r.ok) throw Error(); return r.json(); }));
    const fragment = document.createDocumentFragment();
    const table = document.createElement("table");
    table.className = "an-table";
    fragment.append(table);
    const header = table.createTHead().insertRow();
    for (const [i, label] of ["Route, USD for a 40 ft box","Before the war","Latest","Since the war"].entries()) { const th = add(header,"th",label); th.scope = "col"; if (i) th.className = "num"; }
    const body = table.createTBody();
    for (const q of rates) {
      if (![q.price,q.basePrice].every(x => Number.isFinite(x) && x>0) ||
          ![q.asOf,q.baseDate].every(s => Number.isFinite(Date.parse(s)))) continue;
      const row = body.insertRow();
      add(row,"th",q.title).scope="row";
      add(row,"td",money(q.basePrice)).className="num";
      add(row,"td",money(q.price)).className="num";
      const pct = 100*(q.price/q.basePrice-1);
      add(row,"td",(pct>0?"+":"")+pct.toFixed(1)+"%").className="num "+(pct>0?"higher":"lower");
    }
    if (!body.rows.length || body.rows.length!==rates.length) throw Error();
    const first = rates[0];
    if (!rates.every(q => q.unit==="USD/40ft" && q.asOf===first.asOf && q.baseDate===first.baseDate)) throw Error();
    const footer = add(fragment,"div","");
    function source(label,href) {
      const url = new URL(href);
      if (url.protocol!=="https:") throw Error();
      add(footer,"a",label).href=url.href;
    }
    source(first.source+" · "+date(first.asOf), first.sourceUrl);
    footer.append("  /  ");
    source("Before the war · "+date(first.baseDate), first.baseSourceUrl);
    if (rates.some(q=>q.status==="retained") || Date.now()-Date.parse(first.asOf)>14*86400000) footer.append(" · Last available");
    add(fragment,"small","Asia–Europe spot rates and global index. Gulf port charges and war-risk premiums vary.");
    box.replaceChildren(fragment);
  } catch {
    box.textContent="Freight quotes unavailable. The shipping map shows route activity.";
  }
})();
