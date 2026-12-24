// Ask AI limits, counted in one Durable Object so every data centre shares them.
// The edge cache is separate in each data centre (and absent on some hostnames), so counts kept there reset by location.
const MINUTE = 60000;
const DAY = 86400000;

// An IPv6 household owns a whole /64, so counting single addresses would let one visitor rotate through them.
export function visitorOf(ip) {
  if (!ip.includes(":")) return ip;
  const [head, tail] = ip.toLowerCase().split("::");
  const left = head ? head.split(":") : [], right = tail ? tail.split(":") : [];
  const full = tail === undefined ? left : [...left, ...Array(Math.max(0, 8 - left.length - right.length)).fill("0"), ...right];
  return full.slice(0, 4).map(part => part.replace(/^0+(?=.)/, "")).join(":") + "::/64";
}

// Addresses are never stored: only a hash salted with a value that is replaced each day.
async function visitorKey(sql, ip, day) {
  let salt = sql.exec("SELECT value FROM ask_salt WHERE day = ?", day).toArray()[0]?.value;
  if (!salt) {
    salt = crypto.randomUUID();
    sql.exec("DELETE FROM ask_salt");
    sql.exec("INSERT INTO ask_salt(day,value) VALUES (?,?)", day, salt);
  }
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(salt + visitorOf(ip)));
  return [...new Uint8Array(digest).slice(0, 12)].map(b => b.toString(16).padStart(2, "0")).join("");
}

function tables(sql) {
  sql.exec("CREATE TABLE IF NOT EXISTS ask_salt (day INTEGER PRIMARY KEY, value TEXT)");
  sql.exec("CREATE TABLE IF NOT EXISTS ask_count (key TEXT PRIMARY KEY, n INTEGER, expires INTEGER)");
}

// Take one question from the allowance. Returns the limit that refused it, or null when it may run.
export async function takeQuestion(sql, ip, limits, now = Date.now()) {
  tables(sql);
  const day = Math.floor(now / DAY);
  const who = await visitorKey(sql, ip, day);
  // From here to the end there is no await, so two questions cannot both take the last place.
  sql.exec("DELETE FROM ask_count WHERE expires <= ?", now);
  const checks = [
    ["minute", `m/${who}/${Math.floor(now / MINUTE)}`, limits.perMinute, now + MINUTE],
    ["day", `d/${who}/${day}`, limits.perDay, (day + 1) * DAY],
    ["site", `all/${day}`, limits.site, (day + 1) * DAY],
  ];
  const used = key => sql.exec("SELECT n FROM ask_count WHERE key = ?", key).toArray()[0]?.n || 0;
  for (const [name, key, limit] of checks) if (used(key) >= limit) return name;
  for (const [, key, , expires] of checks)
    sql.exec("INSERT INTO ask_count(key,n,expires) VALUES (?,1,?) ON CONFLICT(key) DO UPDATE SET n = n + 1", key, expires);
  return null;
}

// Headline searches use the same tables, in the news object. Every search reads the whole seven-day table, so the rows read
// are counted for the day too. Both are stored: an idle object is removed from memory within seconds.
export async function takeSearch(sql, ip, limits, now = Date.now()) {
  tables(sql);
  const spent = sql.exec("SELECT n FROM ask_count WHERE key = ? AND expires > ?", "rows", now).toArray()[0]?.n || 0;
  if (spent >= limits.rowsPerDay) return "site";
  return takeQuestion(sql, ip, {perMinute: limits.perMinute, perDay: limits.perDay, site: Infinity}, now);
}

export function addSearchRows(sql, rows, now = Date.now()) {
  sql.exec("INSERT INTO ask_count(key,n,expires) VALUES ('rows',?,?) ON CONFLICT(key) DO UPDATE SET n = n + excluded.n",
    rows, (Math.floor(now / DAY) + 1) * DAY);
}

export function questionsToday(sql, now = Date.now()) {
  tables(sql);
  return sql.exec("SELECT n FROM ask_count WHERE key = ?", "all/" + Math.floor(now / DAY)).toArray()[0]?.n || 0;
}
