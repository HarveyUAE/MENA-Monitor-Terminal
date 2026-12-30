// Quotes and baselines are observations of the same route and container size, in the table every price uses.
(async () => {
  const $ = id => document.getElementById(id), table = $("freightRates"), note = $("freightNote");
  const day = (s, year) => new Date(s).toLocaleDateString("en-GB", { day:"numeric", month:"short", ...(year ? { year:"numeric" } : {}), timeZone:"UTC" });
  const whole = n => n.toLocaleString("en-GB", { maximumFractionDigits:0 });
  const esc = t => String(t ?? "").replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
  const link = (href, label) => { const url = new URL(href); if (url.protocol !== "https:") throw Error(); return `<a href="${esc(url.href)}" target="_blank" rel="noopener">${esc(label)}</a>`; };
  try {
    const path = "data/shipping.json";   // Today's cost panel reads the same file: one download serves both
    const {rates} = await (window.menaSiteJson ? window.menaSiteJson(path) : fetch(path, {cache:"no-cache"}).then(r => { if (!r.ok) throw Error(); return r.json(); }));
    const first = rates[0];
    if (!first || !rates.every(q => q.unit === "USD/40ft" && q.asOf === first.asOf && q.baseDate === first.baseDate && [q.price, q.basePrice].every(x => Number.isFinite(x) && x > 0)) ||
        ![first.asOf, first.baseDate].every(s => Number.isFinite(Date.parse(s)))) throw Error();
    const lines = rates.map(q => ({ name:esc(q.title), before:whole(q.basePrice), beforeTitle:day(q.baseDate, true), now:whole(q.price), move:100 * (q.price / q.basePrice - 1) }));
    const old = Math.floor((Date.now() - Date.parse(first.asOf)) / 864e5);   // the index comes out once a week
    table.innerHTML = window.menaMarketTable("Route, USD for a 40 ft box", lines, { caption:"Container freight rates before the war and now" });
    $("freightDate").innerHTML = esc(day(first.asOf)) + (old > 10 || rates.some(q => q.status === "retained") ? ` <span class="age-badge">${old} days old</span>` : "");
    const index = lines.find(l => /index/i.test(l.name)) || lines[0];
    $("freightKey").textContent = `${index === lines[0] ? "First route" : "World index"} ${index.move < 0 ? "\u2212" : "+"}${Math.abs(index.move).toFixed(0)}%`;
    note.innerHTML = `Spot rates from Asia to Europe and the global index: ${link(first.sourceUrl, first.source)}, against ${link(first.baseSourceUrl, day(first.baseDate, true))}. Gulf port charges and war-risk premiums vary.`;
  } catch {
    table.innerHTML = '<tbody><tr><td class="empty">Freight rates are not available right now.</td></tr></tbody>';
    note.textContent = "";
  }
})();
