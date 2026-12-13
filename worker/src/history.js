// Save the wording readers saw. One row per URL and title. Refresh the
// last-seen hour only once per hour to bound writes on unchanged editions.
const HOUR = 3600000;
const WINDOW = 168 * HOUR;
export function recordEdition(sql, items, now) {
  const hour = Math.floor(now / HOUR) * HOUR;
  sql.exec(`CREATE TABLE IF NOT EXISTS headlines (
    url TEXT, title TEXT, source TEXT, published TEXT, theatre TEXT,
    seen INTEGER, PRIMARY KEY(url,title))`);
  sql.exec("CREATE INDEX IF NOT EXISTS by_seen ON headlines(seen)");
  sql.exec("DELETE FROM headlines WHERE seen < ?",hour - WINDOW);
  const data = items.filter(x => !x.cachedAt && x.url.length <= 4096)
    .map(x => [x.url,x.title,x.source,x.t,x.theatre]);
  sql.exec(`INSERT INTO headlines(url,title,source,published,theatre,seen)
    SELECT json_extract(value,'$[0]'),json_extract(value,'$[1]'),
           json_extract(value,'$[2]'),json_extract(value,'$[3]'),
           json_extract(value,'$[4]'),? FROM json_each(?) WHERE true
    ON CONFLICT(url,title) DO UPDATE SET seen=excluded.seen
    WHERE headlines.seen < excluded.seen`,hour,JSON.stringify(data));
}

export function searchHistory(sql, query, now) {
  if (!sql.exec("SELECT name FROM sqlite_master WHERE name='headlines'").toArray().length) return [];
  const words = query.toLowerCase().split(/\s+/).slice(0,8);
  const matches = words.map(() => "instr(lower(title),?) > 0").join(" AND ");
  const rows = sql.exec(`SELECT url,title,source,published AS t,theatre,seen AS seenHour
    FROM headlines WHERE seen >= ? AND ${matches}
    ORDER BY seen DESC,rowid DESC LIMIT 300`,now - WINDOW,...words).toArray();
  const seen = new Set();
  return rows.filter(row => !seen.has(row.url) && seen.add(row.url)).slice(0,50);
}
