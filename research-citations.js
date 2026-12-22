// Export the filtered library, including matches beyond the mobile page.
function researchRIS(items) {
  const seen = new Set(), lines = [];
  for (const item of items) {
    let url;
    try { url = new URL(item.url); } catch { continue; }
    if (!/^https?:$/.test(url.protocol) || !item.title || seen.has(url.href)) continue;
    seen.add(url.href);
    const fields = { TY: "ELEC", TI: item.title, AU: item.author, PB: item.org,
      DA: item.date?.replaceAll("-", "/"), UR: url.href };
    for (const [key, value] of Object.entries(fields)) {
      if (value) lines.push(key + "  - " + String(value).replace(/\s+/g, " ").trim());
    }
    lines.push("ER  -", "");
  }
  return lines.join("\r\n");
}
if (typeof module !== "undefined") module.exports = researchRIS;
