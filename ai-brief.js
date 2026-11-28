(() => {
  "use strict";
  // Shows the open-model draft brief (data/ai-brief.json) beside the desk's daily brief.
  // The file is written by .github/workflows/ai-drafts.yml; without it the card stays hidden.
  const card = document.getElementById("aiBriefCard");
  if (!card) return;
  const esc = value => String(value ?? "").replace(/[&<>"']/g, ch => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[ch]));
  const safe = raw => {
    try {
      const url = new URL(raw);
      return url.protocol === "https:" && !url.username && !url.password ? url.href : "";
    } catch { return ""; }
  };
  const when = new Intl.DateTimeFormat("en-GB", {day:"numeric", month:"short", hour:"2-digit", minute:"2-digit", timeZone:"Asia/Dubai"});
  const link = s => safe(s?.url) ? `<a href="${esc(safe(s.url))}" target="_blank" rel="noopener">${esc(s.publisher || "Source")}</a>` : esc(s?.publisher || "");
  let loadedAt = 0;

  async function load() {
    if (Date.now() - loadedAt < 5 * 60e3) return;
    loadedAt = Date.now();
    try {
      const response = await fetch("data/ai-brief.json", {cache:"no-cache", credentials:"omit", signal:AbortSignal.timeout(9000)});
      if (!response.ok) return;
      const b = await response.json();
      const made = Date.parse(b?.generatedAt);
      if (b?.version !== 1 || !Number.isFinite(made) || !Array.isArray(b.points) || !b.points.length) return;
      // A draft older than two days is no longer a useful read; hide it rather than mislead.
      if (Date.now() - made > 48 * 3600e3) { card.hidden = true; return; }
      const model = String(b.model || "open model").split("/").pop().replace(/:free$/, "");
      card.innerHTML = `<h3 id="aiBriefTitle"><span>Open-model draft</span><span class="ai-tag">Unreviewed</span></h3>
        <p class="bl">${esc(b.bottomLine)}</p>
        <ul>${b.points.slice(0, 6).map(p => `<li>${esc(p.text)}<small>${(p.sources || []).slice(0, 4).map(link).join(" · ")}</small></li>`).join("")}</ul>
        ${Array.isArray(b.watch) && b.watch.length ? `<p class="mute" style="margin:.2rem 0 .3rem"><b>Watch:</b> ${b.watch.map(esc).join(" · ")}</p>` : ""}
        <p class="note">${esc(model)} · ${esc(when.format(made))} Dubai · from ${Number(b.sourceCount) || 0} public headlines. Verify against the sources before use.</p>`;
      card.hidden = false;
    } catch { /* The draft is optional: keep the card hidden. */ }
  }
  const check = () => { if (location.hash.slice(1).split("/")[0] === "brief") load(); };
  addEventListener("hashchange", check);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) check(); });
  check();
})();
