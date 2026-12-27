/* Live TV (package E): official YouTube embeds, muted by default, with ownership labels.
 *
 * Mounts (all optional; the module no-ops without them):
 *   #watchBroadcastCard  the Watch card (scope-aware single player + lead story + headlines)
 *   #tvWallMount         the four-slot wall and channel directory on the Live TV view
 *                        (created inside [data-view="tv"] if the shell has not provided it)
 * Data: data/tv.json (built by scripts/refresh_tv.py), data/feed.json, data/desk.json (optional desk.tv).
 * Storage: menaTv.v1 {mode:"youtube"|"direct", slots:[name x4], autoScope:true}; migrates menaTvMode/menaTvWall.
 * Events in: mena:scope / mena:watch-filter {scope}, mena:view, mena:feed-updated, mena:desk-updated.
 * Today autoplays muted, preferring allowlisted HLS. The TV wall stays click-to-play.
 */
(() => {
  "use strict";
  if (window.MenaTV) return;

  const SLOT_LABEL = { "regional-en": "Regional", "gulf-ar": "Gulf", markets: "Markets", intl: "International" };
  const SLOT_ORDER = ["regional-en", "gulf-ar", "markets", "intl"];
  const DEFAULT_SLOTS = ["Al Jazeera English", "CNBC Arabia", "Bloomberg TV", "Asharq Bloomberg"];
  const QUICK_LABEL = { "Al Jazeera English": "Al Jazeera", "Al Jazeera Arabic": "Al Jazeera Ar.", "Bloomberg TV": "Bloomberg", "Asharq Bloomberg": "Asharq", "i24NEWS English": "i24NEWS" };
  // Channels removed or renamed in the catalogue. Saved walls are rewritten through this map (keep in step with index.html).
  const TV_RENAMED = { "France 24 English": "Asharq Bloomberg", "Al Arabiya": "CNBC Arabia", "Asharq News": "Asharq Bloomberg" };
  const HLS_JS = "https://cdn.jsdelivr.net/npm/hls.js@1.5.17/dist/hls.min.js";
  const HLS_SRI = "sha384-9v3HcdYrO3D+OPDTjZ40RXocgE4GtXVCd3/mCS62JsM93JXgI1afJVuwjFvsu6ni"; // sha384 of the exact pinned file
  const STORE_KEY = "menaTv.v1";

  // Scope -> preferred channels (first usable wins) and the wire headlines that go with it.
  const tvLabel = (scope, fallback) => (window.MenaTaxonomy ? window.MenaTaxonomy.scopeLabel(scope, fallback) : fallback);
  const SCOPES = {
    all: { label: tvLabel("all", "Region"), channels: ["Al Jazeera English", "TRT World", "DW News"], theatres: null },
    hormuz: { label: tvLabel("hormuz", "Strait of Hormuz"), channels: ["Al Jazeera English", "Asharq Bloomberg"], theatres: ["hormuz", "iran", "gulf"], re: /hormuz|persian gulf|tanker|iran/i },
    redsea: { label: tvLabel("redsea", "Red Sea and the Houthis"), channels: ["Al Hadath", "Al Jazeera Arabic", "Al Jazeera English"], theatres: ["redsea"], re: /red sea|houthi|suez|bab el|aden|yemen/i },
    sanctions: { label: tvLabel("sanctions", "Gulf sanctions"), channels: ["Bloomberg TV", "Asharq Bloomberg", "CNBC Arabia", "Al Jazeera English"], theatres: null, tag: "Sanctions", re: /sanction|ofac|treasury|designat/i },
    levant: { label: tvLabel("levant", "Levant"), channels: ["Al Jazeera English", "i24NEWS English"], theatres: ["levant", "lebanon"], re: /lebanon|syria|gaza|israel|hezbollah/i },
  };

  const SELF = document.currentScript;
  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const safeUrl = (u) => { if (typeof u !== "string" || /[\r\n]/.test(u)) return false; try { const p = new URL(u); return p.protocol === "https:" && !p.username && !p.password; } catch (e) { return false; } };
  const store = {
    get(k, d) { try { const v = JSON.parse(localStorage.getItem(k)); return v == null ? d : v; } catch (e) { return d; } },
    set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) { /* storage unavailable */ } },
  };
  const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const two = (n) => String(n).padStart(2, "0");
  const fmtChecked = (iso) => { const d = new Date(iso); return isNaN(d) ? "" : `${d.getUTCDate()} ${MONTHS[d.getUTCMonth()]} ${two(d.getUTCHours())}:${two(d.getUTCMinutes())} UTC`; };
  const age = (iso) => {
    const m = (Date.now() - Date.parse(iso)) / 6e4;
    if (!isFinite(m) || m < 0) return "";
    return m < 60 ? `${Math.max(1, Math.round(m))}m` : m < 2880 ? `${Math.round(m / 60)}h` : `${Math.round(m / 1440)}d`;
  };
  const shown = (el) => !!el && el.isConnected && el.getClientRects().length > 0;

  const st = {
    tv: null, feed: null, desk: null,
    scope: "all",
    mode: "youtube", slots: DEFAULT_SLOTS.slice(), auto: true,
    cardName: null, cardPlaying: false, cardStop: null,
    wallPlaying: [false, false, false, false], wallStops: [null, null, null, null], wallNotes: ["", "", "", ""],
    loadedAt: 0,
    camera: "", cameraStop: null,
  };

  /* ---------- state ---------- */
  // Apply the rename map, drop duplicates (a duplicate takes the first default not already used) and pad to four.
  function migrateSlots(arr) {
    const src = Array.isArray(arr) ? arr : [];
    const used = new Set();
    const out = DEFAULT_SLOTS.map((d, i) => {
      let n = typeof src[i] === "string" ? src[i] : d;
      n = TV_RENAMED[n] || n;
      if (used.has(n)) n = DEFAULT_SLOTS.find((x) => !used.has(x)) || d;
      used.add(n);
      return n;
    });
    return out;
  }
  function loadPrefs() {
    const saved = store.get(STORE_KEY, null);
    if (saved && typeof saved === "object") {
      if (saved.mode === "direct" || saved.mode === "youtube") st.mode = saved.mode;
      if (Array.isArray(saved.slots)) {
        st.slots = migrateSlots(saved.slots);
        if (JSON.stringify(st.slots) !== JSON.stringify(saved.slots)) savePrefs();
      }
      if (typeof saved.autoScope === "boolean") st.auto = saved.autoScope;
      return;
    }
    // Migrate the legacy keys once. An explicit "hls" choice becomes the opt-in direct mode.
    const oldMode = store.get("menaTvMode", null), oldWall = store.get("menaTvWall", null);
    if (oldMode === "hls") st.mode = "direct";
    if (Array.isArray(oldWall)) st.slots = migrateSlots(oldWall);
    if (oldMode || oldWall) savePrefs();
  }
  // A saved slot whose channel is no longer in tv.json falls back to a default that is (guards future removals).
  function guardSlots() {
    if (!names().length) return;
    const used = new Set();
    let changed = false;
    st.slots = st.slots.map((n, i) => {
      if (info(n) && !used.has(n)) { used.add(n); return n; }
      const r = [DEFAULT_SLOTS[i], ...DEFAULT_SLOTS, ...names()].find((x) => info(x) && !used.has(x));
      changed = true;
      if (r) { used.add(r); return r; }
      return n;
    });
    if (changed) savePrefs();
  }
  const savePrefs = () => store.set(STORE_KEY, { mode: st.mode, slots: st.slots, autoScope: st.auto });

  const channels = () => st.tv?.channels || {};
  const info = (n) => channels()[n] || null;
  const canEmbed = (n) => { const c = info(n); return !!(c && c.embeddable === true && c.video); };
  const canHls = (n) => { const c = info(n); return !!(c && c.hls && safeUrl(c.hls)); };
  const ytLive = (n) => { const c = info(n); return c?.handle ? `https://www.youtube.com/@${encodeURIComponent(c.handle)}/live` : ""; };
  const names = () => Object.keys(channels());
  const playable = () => names().filter(canEmbed);

  const canWatch = (n) => canHls(n) || canEmbed(n);
  function pickForScope(scope) {
    const s = SCOPES[scope] || SCOPES.all;
    const ok = s.channels.find(canWatch);
    if (ok) return ok;
    return playable()[0] || s.channels[0];
  }

  /* ---------- players ---------- */
  function ytSrc(c) {
    return `https://www.youtube-nocookie.com/embed/${encodeURIComponent(c.video)}?autoplay=1&mute=1&playsinline=1&rel=0&modestbranding=1`;
  }
  function mountYouTube(box, name, c, onFail) {
    const f = document.createElement("iframe");
    f.src = ytSrc(c) + (onFail ? `&enablejsapi=1&origin=${encodeURIComponent(location.origin)}` : "");
    f.title = `${name} live (YouTube, muted)`;
    f.allow = "autoplay; encrypted-media; picture-in-picture; fullscreen";
    f.allowFullscreen = true;
    f.referrerPolicy = "strict-origin-when-cross-origin";
    f.setAttribute("sandbox", "allow-scripts allow-same-origin allow-presentation allow-popups allow-popups-to-escape-sandbox");
    f.setAttribute("loading", onFail ? "eager" : "lazy");
    f.dataset.tvFrame = name;
    box.replaceChildren(f);
    // Cross-origin iframe load alone cannot confirm playback. Subscribe only
    // on Today, and ignore messages from other players (including the wall).
    const origin = new URL(f.src).origin;
    let timer, handshake;
    function receive(e) {
      if (e.source !== f.contentWindow || e.origin !== origin) return;
      let msg;
      try { msg = JSON.parse(e.data); } catch { return; }
      if (msg?.event === "onError" || msg?.event === "onAutoplayBlocked") return onFail();
      const state = msg?.event === "onStateChange" ? msg.info : msg?.info?.playerState;
      if (state === 0) return onFail();
      if (state === 1 || state === 2) {
        clearTimeout(timer); timer = null;
        clearInterval(handshake);
      } else if (state === 3 && !timer) timer = setTimeout(onFail, 20000);
    }
    if (onFail) {
      window.addEventListener("message", receive);
      timer = setTimeout(onFail, 20000);
      handshake = setInterval(() => {
        const send = (msg) => f.contentWindow?.postMessage(JSON.stringify(msg), origin);
        send({ event: "listening" });
        for (const event of ["onStateChange", "onError", "onAutoplayBlocked"])
          send({ event: "command", func: "addEventListener", args: [event] });
      }, 1000);
    }
    return () => {
      clearTimeout(timer); clearInterval(handshake);
      window.removeEventListener("message", receive);
      f.src = "about:blank"; f.remove();
    };
  }
  let hlsLoading = null;
  function loadHlsJs() {
    if (window.Hls) return Promise.resolve(window.Hls);
    hlsLoading = hlsLoading || new Promise((res) => {
      const s = document.createElement("script");
      s.src = HLS_JS; s.async = true; s.integrity = HLS_SRI; s.crossOrigin = "anonymous";
      s.onload = () => res(window.Hls || null);
      s.onerror = () => res(null);
      document.head.appendChild(s);
    });
    return hlsLoading.then((lib) => { if (!lib) hlsLoading = null; return lib; });
  }
  function mountHls(box, name, c, onFail) {
    const v = document.createElement("video");
    v.muted = true; v.controls = true; v.playsInline = true; v.autoplay = true;
    v.setAttribute("aria-label", `${name} live (direct stream, muted)`);
    v.dataset.tvVideo = name;
    box.replaceChildren(v);
    let player = null, dead = false, timer = setTimeout(() => fail(), 20000);
    const fail = () => { if (dead) return; stop(); onFail(); };
    const stop = () => {
      dead = true; clearTimeout(timer);
      try { player?.destroy(); } catch (e) { /* already gone */ }
      try { v.pause(); v.removeAttribute("src"); v.load(); } catch (e) { /* ignore */ }
      v.remove();
    };
    v.addEventListener("playing", () => clearTimeout(timer));
    v.addEventListener("waiting", () => {
      if (dead || v.paused) return;
      clearTimeout(timer);
      timer = setTimeout(fail, 15000);
    });
    v.addEventListener("pause", () => { if (!v.error) clearTimeout(timer); });
    v.addEventListener("ended", fail);
    v.addEventListener("error", fail);
    const start = () => v.play().catch((e) => {
      // A restrictive device policy should leave the native play control usable.
      if (e.name === "NotAllowedError") clearTimeout(timer);
    });
    if (v.canPlayType("application/vnd.apple.mpegurl")) {
      v.src = c.hls; start();
    } else {
      loadHlsJs().then((Hls) => {
        if (dead) return;
        if (!Hls || !Hls.isSupported()) return fail();
        player = new Hls({ lowLatencyMode: true, capLevelToPlayerSize: true });
        player.on(Hls.Events.ERROR, (e, d) => { if (d.fatal) fail(); });
        player.loadSource(c.hls);
        player.attachMedia(v);
        start();
      }).catch(fail);
    }
    return stop;
  }

  /* Render a stage: cover with a play button, a running player, or a link-out card. */
  function linkButtons(name) {
    const c = info(name) || {};
    const a = [];
    if (safeUrl(c.site)) a.push(`<a class="btn sm" href="${esc(c.site)}" target="_blank" rel="noopener noreferrer">Website</a>`);
    const y = ytLive(name);
    if (y) a.push(`<a class="btn sm" href="${esc(y)}" target="_blank" rel="noopener noreferrer">YouTube</a>`);
    return a.join("");
  }
  function stageCover(box, name, note, playAttr) {
    const c = info(name);
    if (!c) { box.innerHTML = `<div class="tv-cover"><p class="tv-cover-msg">Channel list not available.</p></div>`; return; }
    if (!canEmbed(name)) {
      const why = c.linkOnly ? "Link-out only" : c.embeddable === false ? "Embedding is disabled by the broadcaster" : "No verified live embed right now";
      box.innerHTML = `<div class="tv-cover" data-tv-linkout><b>${esc(name)}</b><p class="tv-cover-msg">${esc(why)}. Open it on the broadcaster.</p><div class="tv-links">${linkButtons(name)}</div></div>`;
      return;
    }
    const mode = st.mode === "direct" && canHls(name) ? "direct stream" : "YouTube";
    box.innerHTML = `<div class="tv-cover"><b>${esc(name)}</b><button aria-label="Play muted: ${esc(name)} via ${mode}" class="btn tv-play" type="button" ${playAttr}>Play muted</button>${note ? `<p class="tv-cover-msg">${esc(note)}</p>` : ""}</div>`;
  }
  function startStage(box, name, onFail) {
    const c = info(name);
    if (!c || !canEmbed(name)) return null;
    if (st.mode === "direct" && canHls(name)) {
      return mountHls(box, name, c, () => { onFail("Direct stream failed. Showing the YouTube embed."); });
    }
    return mountYouTube(box, name, c);
  }

  /* ---------- shared bits ---------- */
  function ownership(name) {
    const c = info(name) || {};
    const f = c.funding || "Ownership not recorded";
    const warn = /qatar|state|partisan|aligned/i.test(f) ? " tv-own-flag" : "";
    return `<span class="tv-own${warn}" data-tv-funding title="${esc(c.perspective || "")}">${esc(f)}</span>`;
  }
  function checkedChip(name) {
    const c = info(name);
    if (!c || !c.checkedAt) return "";
    return c.stale ? `<span class="tv-checked dated" title="${esc(c.checkedAt)}">Last known stream</span>` : "";
  }
  function directTitle() {
    const n = names().filter(canHls);
    return n.length ? `Opt-in. Direct streams are offered only for ${n.join(", ")}.` : "Opt-in. No channel offers a direct stream right now.";
  }
  function modeToggle() {
    return `<div class="tv-modes" role="group" aria-label="Playback source"><button class="btn sm" type="button" data-tv-mode="youtube" aria-pressed="${st.mode === "youtube"}">YouTube</button><button class="btn sm" type="button" data-tv-mode="direct" aria-pressed="${st.mode === "direct"}" title="${esc(directTitle())}">Direct</button></div>`;
  }
  function chanOptions(sel, watch = false) {
    const by = {};
    names().forEach((n) => { const s = info(n).slot || "intl"; (by[s] = by[s] || []).push(n); });
    return SLOT_ORDER.filter((s) => by[s]).map((s) => `<optgroup label="${esc(SLOT_LABEL[s])}">${by[s].map((n) => `<option value="${esc(n)}"${n === sel ? " selected" : ""}>${esc(n)}${canEmbed(n) || (watch && canHls(n)) ? "" : " (link-out)"}</option>`).join("")}</optgroup>`).join("");
  }

  /* ---------- Watch card ---------- */
  function ensureCard() {
    const card = $("watchBroadcastCard");
    if (!card) return null;
    if (card.dataset.tvReady) return card;
    card.dataset.tvReady = "1";
    card.classList.add("tv-card");
    card.removeAttribute("aria-labelledby");
    card.innerHTML = `
      <div class="ch"><h2 id="tvCardTitle">Live TV</h2><span class="tv-scope" id="tvCardScope"></span><a class="more" href="#tv">TV wall</a></div>
      <div class="tv-body">
        <div class="tv-stage" id="tvCardStage"></div>
        <div class="tv-meta" id="tvCardMeta"></div>
        <div class="tv-lead" id="tvCardLead"></div>
        <div class="tv-heads" id="tvCardHeads"></div>
      </div>`;
    card.setAttribute("aria-labelledby", "tvCardTitle");
    return card;
  }
  function stopCard() { try { st.cardStop?.(); } catch (e) { /* ignore */ } st.cardStop = null; st.cardPlaying = false; }
  /* The card sits far down Today, and a stream uses about 36 MB a minute, so it starts by itself only once it is close
     to the visible screen. Play starts it at once. */
  let cardNear = typeof IntersectionObserver !== "function", cardWatched = null;
  const cardWatcher = cardNear ? null : new IntersectionObserver((entries) => {
    cardNear = entries.at(-1).isIntersecting;
    if (cardNear) sync();
  }, { rootMargin: "200px" });
  function watchCard(box) {
    if (!cardWatcher || cardWatched === box) return;
    cardWatcher.disconnect();
    cardNear = false;
    cardWatcher.observe(cardWatched = box);
  }
  function renderCardStage() {
    const box = $("tvCardStage");
    if (!box) return;
    watchCard(box);
    stopCard();
    if (cardNear && shown(box) && canWatch(st.cardName)) return playCard();
    stageCover(box, st.cardName, "", "data-tv-cardplay");
  }
  function playCard() {
    const box = $("tvCardStage"), name = st.cardName, c = info(name);
    if (!shown(box) || !canWatch(name)) return;
    stopCard();
    // Keep the requested broadcaster and the wall preferences intact. A
    // failed session retries at a low rate, or immediately on user input.
    const unavailable = () => {
      stopCard();
      box.innerHTML = `<div class="tv-cover"><p class="tv-cover-msg" role="status">Stream unavailable. Retrying in one minute.</p><button class="btn tv-play" type="button" data-tv-cardplay>Retry muted</button><div>${linkButtons(name)}</div></div>`;
      const retry = setTimeout(() => { if (shown(box)) loadTv().then(() => { if (st.cardStop === cancelRetry && shown(box)) renderAll(); }); }, 60000);
      const cancelRetry = () => clearTimeout(retry);
      st.cardStop = cancelRetry;
    };
    const embed = () => {
      if (!canEmbed(name)) return unavailable();
      st.cardStop = mountYouTube(box, name, c, unavailable);
    };
    st.cardPlaying = true;
    if (canHls(name)) st.cardStop = mountHls(box, name, c, embed);
    else embed();
  }
  function altsFor(name) {
    const slot = info(name)?.slot;
    const sc = SCOPES[st.scope] || SCOPES.all;
    const pool = [...new Set([...sc.channels, ...names().filter((n) => info(n).slot === slot)])].filter((n) => info(n));
    return pool.filter((n) => n !== name).slice(0, 4);
  }
  function renderCardMeta() {
    const m = $("tvCardMeta");
    if (!m) return;
    const n = st.cardName;
    const c = info(n);
    $("tvCardScope").textContent = (SCOPES[st.scope] || SCOPES.all).label;
    $("tvCardTitle").textContent = n ? `Live TV: ${n}` : "Live TV";
    if (!c) { m.innerHTML = `<p class="empty">Live TV channel data is not available right now.</p>`; return; }
    const alts = altsFor(n);
    // One-click switching between the scope's channels and the default wall, as on other live dashboards; the
    // select below still lists every channel.
    const quick = [...new Set([...(SCOPES[st.scope] || SCOPES.all).channels, ...DEFAULT_SLOTS])].filter((q) => info(q)).slice(0, 4);
    m.innerHTML = `
      <div class="tv-row tv-quick" role="group" aria-label="Switch channel">${quick.map((q) => `<button class="btn sm" type="button" data-tv-pick="${esc(q)}" aria-pressed="${q === n}">${esc(QUICK_LABEL[q] || q)}</button>`).join("")}</div>
      <div class="tv-row tv-credit">${ownership(n)}${checkedChip(n)}${c.liveTitle && canEmbed(n) ? `<span class="tv-title" title="${esc(c.liveTitle)}">${esc(c.liveTitle)}</span>` : ""}</div>
      <p class="tv-persp">${esc(c.perspective || "")}</p>
      <div class="tv-row tv-controls">
        <label class="tv-sel"><span class="tv-sr">Channel</span><select class="btn sm" id="tvCardSel" aria-label="Channel">${chanOptions(n, true)}</select></label>
        ${alts.length ? `<span class="tv-alts"><span class="tv-lab">Compare perspective:</span>${alts.map((a) => `<button class="btn sm" type="button" data-tv-pick="${esc(a)}" title="${esc(info(a).funding || "")}">${esc(a)}</button>`).join("")}</span>` : ""}
      </div>
      <div class="tv-row tv-controls">${modeToggle()}<label class="tv-auto"><input type="checkbox" id="tvAuto"${st.auto ? " checked" : ""}> Follow scope</label><span class="tv-links">${linkButtons(n)}</span></div>`;
  }
  function itemsForScope(limit = 3) {
    const items = Array.isArray(st.feed?.items) ? st.feed.items : [];
    const sc = SCOPES[st.scope] || SCOPES.all;
    const hit = items.filter((x) => {
      if (!sc.theatres && !sc.re && !sc.tag) return true;
      return (sc.theatres && sc.theatres.includes(x.theatre)) || (sc.tag && x.tag === sc.tag) || (sc.re && sc.re.test(x.title || ""));
    });
    return hit.sort((a, b) => Date.parse(b.t) - Date.parse(a.t)).slice(0, limit);
  }
  /* A headline opens the same story reader as everywhere else when the page has one for it, and the publisher otherwise. */
  /* The player on Today's map. The card itself moves, so there is only ever one player; closing it puts the card back.
     An open player is remembered, and opens again by itself only on a wide screen that is not saving data. */
  const DOCK_KEY = "menaWatchLive";
  let dockHome = null;
  function dockTv(open, { remember = true, focus = true } = {}) {
    const card = $("watchBroadcastCard"), host = $("mapTv"), opener = $("mapTvOpen");
    if (!card || !host || open === !!dockHome) return;
    if (open) {
      dockHome = { mark: Object.assign(document.createElement("p"), { className: "card empty", textContent: "Live TV is open on the map." }), hidden: card.hidden };
      card.before(dockHome.mark);
      host.append(card);
      card.hidden = false;
    } else {
      stopCard();
      dockHome.mark.replaceWith(card);
      card.hidden = dockHome.hidden;
      dockHome = null;
    }
    host.hidden = !open; opener.hidden = open;
    opener.setAttribute("aria-expanded", String(open));
    if (remember) try { localStorage.setItem(DOCK_KEY, open ? "1" : "0"); } catch (e) { /* private window */ }
    if (open && card.dataset.tvReady) { cardNear = true; renderCardStage(); }
    document.dispatchEvent(new CustomEvent("mena:today-map"));   // strait labels keep clear of the player
    if (focus) (open ? $("mapTvClose") : opener).focus({ preventScroll: true });
  }
  function reopenDock() {
    let kept = "";
    try { kept = localStorage.getItem(DOCK_KEY); } catch (e) { /* private window */ }
    if (/^#overview\/live-tv/.test(location.hash)) return;   // that link leads to the card itself
    if (kept === "1" && matchMedia("(min-width: 1024px)").matches && !navigator.connection?.saveData) dockTv(true, { remember: false, focus: false });
  }
  function headlineLink(x) {
    const reader = window.MenaBriefings?.wireHref?.(x.url);
    if (reader) return `<a href="${esc(reader)}" data-wire-url="${esc(x.url)}">${esc(x.title)}</a>`;
    return `<a href="${esc(safeUrl(x.url) ? x.url : "#")}" target="_blank" rel="noopener noreferrer">${esc(x.title)}</a>`;
  }
  /* The filtered News list for a scope (a theatre, or the Sanctions topic), as MenaStoryLinks writes it. */
  function scopeFeedHref(scope) {
    const tax = window.MenaTaxonomy, links = window.MenaStoryLinks;
    const theatre = tax?.data?.scopes?.[scope]?.theatre || (scope === "levant" ? "levant" : "");
    if (!links || scope === "all") return "#wires/wire";
    return links.feedHref(theatre ? { theatre } : scope === "sanctions" ? { topic: "Sanctions" } : {});
  }
  function renderWallHeads() {
    const h = $("tvWallHeads");
    if (!h) return;
    const sc = SCOPES[st.scope] || SCOPES.all;
    const all = $("tvNewsAll");
    if (all) { all.href = scopeFeedHref(st.scope); all.textContent = st.scope === "all" ? "Full wire" : `All ${sc.label} stories`; }
    for (const b of document.querySelectorAll("[data-tv-scope]")) b.setAttribute("aria-pressed", String(b.dataset.tvScope === st.scope));
    if (!st.feed) { h.innerHTML = `<li class="empty">Wire headlines are not available.</li>`; return; }
    const rows = itemsForScope(Infinity);
    const groups = window.MenaEvents?.relatedGroups?.(rows) || rows.map(first => ({first, related:[]}));
    const evidence = new Map((Array.isArray(st.feed.events) ? st.feed.events : []).map(event => [event.key, event.evidence?.label]));
    const report = x => {
      const status = evidence.get(x.eventKey);
      const source = (x.source || "Source unavailable").replace(/ \(via Google News\)$/, "");
      return `${headlineLink(x)}<span class="tv-src">${esc(source)} · <time datetime="${esc(x.t)}" title="${esc(x.t)}">${esc(age(x.t))}</time>${status ? " · "+esc(status) : ""}</span>`;
    };
    h.innerHTML = groups.length
      ? groups.slice(0,6).map(({first,related}) => `<li>${report(first)}${related.length ? `<details class="related-reports"><summary>${related.length} related report${related.length===1?"":"s"}</summary>${related.map(x=>`<div>${report(x)}</div>`).join("")}</details>` : ""}</li>`).join("")
      : `<li class="empty">No ${esc(sc.label)} headlines in the current wire.</li>`;

  }
  function renderCardHeads() {
    renderWallHeads();
    const h = $("tvCardHeads");
    if (!h) return;
    const sc = SCOPES[st.scope] || SCOPES.all;
    if (!st.feed) { h.innerHTML = `<h3 class="tv-h">Latest ${esc(sc.label)} headlines</h3><p class="empty">Wire headlines are not available.</p>`; return; }
    const rows = itemsForScope();
    h.innerHTML = `<h3 class="tv-h">Latest ${esc(sc.label)} headlines</h3>` + (rows.length
      ? `<ul class="tv-hl">${rows.map((x) => `<li>${headlineLink(x)}<span class="tv-src">${esc((x.source || "").replace(/ \(via Google News\)$/, ""))} · ${esc(age(x.t))}</span></li>`).join("")}</ul>`
      : `<p class="empty">No ${esc(sc.label)} headlines in the current wire.</p>`);
  }
  function renderCardLead() {
    const el = $("tvCardLead");
    if (!el) return;
    const n = st.cardName;
    const d = st.desk?.cols?.tv?.find?.(([id]) => id === "now")?.[1] || st.desk?.tv;
    const lead = d?.channels?.[n];
    if (!lead || !lead.lead) {
      el.innerHTML = `<h3 class="tv-h">Now leading</h3><p class="empty">No automated lead-story note for this channel.</p>`;
      return;
    }
    const t = safeUrl(lead.url) ? `<a href="${esc(lead.url)}" target="_blank" rel="noopener noreferrer">${esc(lead.lead)}</a>` : esc(lead.lead);
    el.innerHTML = `<h3 class="tv-h">Now leading</h3><p>${t}</p>`;
  }
  function setCardChannel(name, { manual = false } = {}) {
    if (!name) return;
    if (manual) { st.auto = false; savePrefs(); }
    const changed = name !== st.cardName;
    st.cardName = name;
    if (manual && canWatch(name)) { if (changed || !st.cardPlaying) playCard(); }   // a reader's choice starts at once
    else if (changed) renderCardStage();
    renderCardMeta(); renderCardLead(); renderCardHeads();
  }
  function applyScope(scope, { force = false } = {}) {
    st.scope = SCOPES[scope] ? scope : "all";
    if (st.auto || force || !st.cardName) setCardChannel(pickForScope(st.scope));
    else { renderCardMeta(); renderCardHeads(); }
    document.dispatchEvent(new CustomEvent("mena:tv", { detail: { scope: st.scope, channel: st.cardName } }));
  }

  /* ---------- Wall + directory ---------- */
  function ensureWall() {
    let m = $("tvWallMount");
    if (!m) {
      const view = document.querySelector('[data-view="tv"]');
      if (!view) return null;
      m = document.createElement("div");
      m.id = "tvWallMount";
      const anchor = view.querySelector(".workspace-head, header");
      anchor ? anchor.insertAdjacentElement("afterend", m) : view.prepend(m);
    }
    if (m.dataset.tvReady) return m;
    m.dataset.tvReady = "1";
    m.classList.add("tv-wall-mount");
    document.documentElement.classList.add("tv-modern");
    m.innerHTML = `
      <section class="card tv-wall-card" aria-labelledby="tvWallTitle">
        <div class="ch"><h2 id="tvWallTitle">Watch wall</h2><button type="button" class="btn sm" id="tvBrowse">Channel directory ↓</button></div>
        <div class="tv-wall-bar" id="tvWallBar"></div>
        <div class="tv-wall" id="tvWallGrid"></div>
      </section>
      <section class="card" id="tvCameras" aria-labelledby="tvCamerasTitle" hidden>
        <div class="ch"><h2 id="tvCamerasTitle">City cameras</h2></div>
        <div class="tv-wall-bar" id="tvCameraPick" role="group" aria-label="City"></div>
        <div class="tv-camera"><div class="tv-stage" id="tvCameraStage" hidden></div><p class="tv-persp" id="tvCameraNote"></p></div>
      </section>
      <section class="card tv-news-card" aria-labelledby="tvNewsTitle">
        <div class="ch"><h2 id="tvNewsTitle">Regional wire</h2><a class="more" id="tvNewsAll" href="#wires">Full wire</a></div>
        <p class="desk-caption">Wire reports follow the selected topic, independently of the channels playing.</p>
        <div class="tv-scopes" role="group" aria-label="Regional wire topic">${Object.entries(SCOPES).map(([id, sc]) => `<button class="btn sm" type="button" data-tv-scope="${id}" aria-pressed="${id === st.scope}">${esc(sc.label)}</button>`).join("")}</div>
        <ul class="tv-hl" id="tvWallHeads"><li class="empty">Loading headlines…</li></ul>
      </section>
      <section class="card tv-dir-card" aria-labelledby="tvDirTitle">
        <div class="ch"><h2 id="tvDirTitle">Channel directory</h2><span class="tv-count" id="tvDirCount" role="status"></span></div>
        <div class="tv-dir-tools">
          <input type="search" id="tvQuery" aria-label="Find channel" placeholder="Find channel">
          <select class="btn sm" id="tvLanguage" aria-label="Channel language"><option value="">All languages</option><option>English</option><option>Arabic</option></select>
          <button class="btn sm" id="tvClear" type="button">Reset</button>
        </div>
        <div class="scroll" tabindex="0" role="region" aria-label="Live TV channel directory"><table class="t tv-dir" id="tvDir"></table></div>
      </section>`;
    return m;
  }
  function stopSlot(i) { try { st.wallStops[i]?.(); } catch (e) { /* ignore */ } st.wallStops[i] = null; st.wallPlaying[i] = false; }
  function stopWall() { for (let i = 0; i < 4; i++) stopSlot(i); }
  function renderWallBar() {
    const b = $("tvWallBar");
    if (!b) return;
    b.innerHTML = `${modeToggle()}<button class="btn sm" type="button" id="tvPlayAll">Play all</button><button class="btn sm" type="button" id="tvStopAll">Stop all</button><button class="btn sm" type="button" id="tvResetSlots">Reset</button>`;
  }
  /* A camera whose stream is not confirmed is left out, so a button always has a picture behind it. One plays at a time. */
  const cameras = () => Object.entries(st.tv?.cameras || {}).filter(([, c]) => c.video && c.embeddable === true);
  function stopCamera() { st.cameraStop?.(); st.cameraStop = null; st.camera = ""; }
  function renderCameras() {
    const card = $("tvCameras"), list = cameras();
    if (!card) return;
    if (st.camera && !list.some(([name]) => name === st.camera)) stopCamera();
    card.hidden = !list.length;
    const playing = list.find(([name]) => name === st.camera)?.[1];
    $("tvCameraPick").innerHTML = list.map(([name]) => `<button class="btn sm" type="button" data-tv-camera="${esc(name)}" aria-pressed="${name === st.camera}">${esc(name)}</button>`).join("");
    $("tvCameraStage").hidden = !playing;
    $("tvCameraNote").textContent = playing ? `${playing.view}. Camera and broadcast: ${playing.funding}, on YouTube.${playing.liveTitle ? ` Stream title: ${playing.liveTitle}` : ""}` : "Select a city to start its camera, muted. Select it again to stop.";
  }
  function pickCamera(name) {
    const same = name === st.camera, info = st.tv?.cameras?.[name];
    stopCamera();
    if (!same && info) { st.camera = name; st.cameraStop = mountYouTube($("tvCameraStage"), `${name} camera`, info); }
    renderCameras();
    document.querySelector(`[data-tv-camera="${CSS.escape(name)}"]`)?.focus({ preventScroll: true });
  }
  function renderSlotStage(i) {
    const box = document.querySelector(`[data-tv-slotstage="${i}"]`);
    if (!box) return;
    stopSlot(i);
    stageCover(box, st.slots[i], st.wallNotes[i], `data-tv-slotplay="${i}"`);
  }
  function playSlot(i) {
    const box = document.querySelector(`[data-tv-slotstage="${i}"]`);
    if (!box) return;
    stopSlot(i);
    const stop = startStage(box, st.slots[i], (msg) => { st.mode = "youtube"; st.wallNotes[i] = msg; renderSlotStage(i); });
    if (stop) { st.wallStops[i] = stop; st.wallPlaying[i] = true; }
  }
  function renderWall() {
    const w = $("tvWallGrid");
    if (!w) return;
    stopWall();
    renderWallBar(); renderWallHeads();
    w.innerHTML = st.slots.map((n, i) => {
      const c = info(n);
      return `<div class="tv-slot" data-tv-slot="${i}">
        <div class="tv-slot-head"><label><span class="tv-sr">Slot ${i + 1} channel</span><select class="btn sm" data-tv-slotsel="${i}" aria-label="Slot ${i + 1} channel">${chanOptions(n)}</select></label></div>
        <div class="tv-stage" data-tv-slotstage="${i}"></div>
        <div class="tv-slot-foot">${c ? ownership(n) + checkedChip(n) : ""}</div>
      </div>`;
    }).join("");
    st.slots.forEach((_, i) => renderSlotStage(i));
    renderDirectory();
  }
  function filterDirectory() {
    const q=$("tvQuery").value.trim().toLowerCase(),lang=$("tvLanguage").value;
    const rows=$("tvDir").querySelectorAll("tbody tr");
    let count=0;
    for (const row of rows) {
      row.hidden=Boolean((lang && row.cells[1].textContent!==lang) || !row.cells[0].firstChild.textContent.toLowerCase().includes(q));
      if (!row.hidden) count++;
    }
    $("tvDirCount").textContent=!rows.length?"Directory unavailable":count?`${count} of ${rows.length}`:"No matches";
  }
  function findChannel(name) {
    ensureWall();
    $("tvQuery").value=name;
    $("tvLanguage").value="";
    filterDirectory();
    requestAnimationFrame(()=>{
      $("tvQuery").focus({preventScroll:true});
      $("tvDirTitle").scrollIntoView({block:"center"});
    });
  }
  function renderDirectory() {
    const t = $("tvDir");
    if (!t) return;
    const all = names().sort((a, b) => SLOT_ORDER.indexOf(info(a).slot) - SLOT_ORDER.indexOf(info(b).slot));

    t.innerHTML = `<thead><tr><th scope="col">Channel</th><th scope="col">Language</th><th scope="col">Ownership / funding</th><th scope="col">Stream</th><th scope="col"></th></tr></thead><tbody>${all.map((n) => {
      const c = info(n);
      const status = c.stale ? "Unverified" : c.checkFailed ? "Check failed" : canEmbed(n) ? `Live${canHls(n) ? " · direct" : ""}` : c.linkOnly || c.embeddable === false ? "Link only" : "Not live";
      return `<tr><th scope="row">${esc(n)}<div class="tv-slotname">${esc(SLOT_LABEL[c.slot] || "")}</div></th><td>${esc(c.lang || "")}</td><td>${ownership(n)}<div class="tv-persp">${esc(c.perspective || "")}</div></td><td>${esc(status)}<div>${checkedChip(n)}</div></td><td class="tv-act">${canEmbed(n) ? `<button class="btn sm" type="button" data-tv-wallpick="${esc(n)}">Add to wall</button>` : ""}${linkButtons(n)}</td></tr>`;
    }).join("")}</tbody>`;
    filterDirectory();
  }

  /* ---------- data ---------- */
  async function getJson(path, maxAgeMs) {
    try {
      if (window.menaSiteJson) { const v = await window.menaSiteJson(path, { maxAgeMs }); if (v) return v; }
    } catch (e) { /* fall through */ }
    try { const r = await fetch(path, { cache: "no-cache" }); return r.ok ? await r.json() : null; } catch (e) { return null; }
  }
  async function loadTv() {
    const tv = await getJson("data/tv.json", 3e5);
    if (tv?.channels) { st.tv = tv; st.loadedAt = Date.now(); guardSlots(); }
    return !!st.tv;
  }
  async function loadSide() {
    const [feed, desk] = await Promise.all([getJson("data/feed.json", 6e4), getJson("data/desk.json", 6e4)]);
    if (feed) st.feed = feed;
    if (desk) st.desk = desk;
  }

  /* ---------- lifecycle ---------- */
  /* #tv?scope=<id>: a story's "Watch coverage" link opens the wall on that scope. */
  let hashScope = "";
  function scopeFromHash() {
    const [path, query = ""] = location.hash.slice(1).split("?");
    if (path.split("/")[0] !== "tv") { hashScope = ""; return; }
    const scope = new URLSearchParams(query).get("scope");
    if (!scope || !SCOPES[scope] || location.hash === hashScope) return;
    hashScope = location.hash;
    applyScope(scope, { force: true });
  }
  function sync() {
    scopeFromHash();
    const card = $("watchBroadcastCard");
    if (card?.dataset.tvReady) {
      if (!shown(card) && st.cardStop) renderCardStage();
      else if (cardNear && shown(card) && !st.cardStop && canWatch(st.cardName)) playCard();
    }
    const wall = $("tvWallMount");
    if (wall?.dataset.tvReady && !shown(wall) && st.wallPlaying.some(Boolean)) { st.slots.forEach((_, i) => { if (st.wallPlaying[i]) renderSlotStage(i); }); }
    if (st.camera && !shown(wall)) { stopCamera(); renderCameras(); }
    if (shown(card) || shown(wall)) {
      if (Date.now() - st.loadedAt > 6e5) refresh();
    }
  }
  async function refresh() {
    await loadTv();
    renderAll();
    loadSide().then(() => { renderCardLead(); renderCardHeads(); });
  }
  function renderAll() {
    if (ensureCard()) {
      if (!st.cardName || !info(st.cardName)) st.cardName = pickForScope(st.scope);
      if (!st.cardPlaying) renderCardStage();
      renderCardMeta(); renderCardLead(); renderCardHeads();
    }
    renderWallWhenOpen();
  }
  function renderWallWhenOpen() {
    if (window.menaLater?.("tv", renderWallWhenOpen)) return;
    if (ensureWall()) { if(st.wallPlaying.some(Boolean)) renderDirectory(); else renderWall(); renderWallHeads(); renderCameras(); }
  }

  function onClick(e) {
    const t = e.target;
    if (!(t instanceof Element)) return;
    const tvScope = t.closest("[data-tv-scope]");
    if (tvScope) { applyScope(tvScope.dataset.tvScope, { force: true }); window.MenaTerminalFlow?.replaceCurrent?.("#tv" + (tvScope.dataset.tvScope === "all" ? "" : "?scope=" + tvScope.dataset.tvScope)); return; }
    const scopeBtn = t.closest("[data-watch-scope]");
    if (scopeBtn) { setTimeout(() => applyScope(scopeBtn.dataset.watchScope), 0); return; }
    if (t.closest("#mapTvOpen")) { dockTv(true); return; }
    if (t.closest("#mapTvClose")) { dockTv(false); return; }
    if (t.closest("[data-tv-cardplay]")) { playCard(); return; }
    const sp = t.closest("[data-tv-slotplay]");
    if (sp) { playSlot(+sp.dataset.tvSlotplay); return; }
    const pick = t.closest("[data-tv-pick]");
    if (pick) { setCardChannel(pick.dataset.tvPick, { manual: true }); return; }
    const camera = t.closest("[data-tv-camera]");
    if (camera) { pickCamera(camera.dataset.tvCamera); return; }
    const mode = t.closest("[data-tv-mode]");
    if (mode) {
      st.mode = mode.dataset.tvMode; savePrefs();
      renderCardMeta();
      if (ensureWall() && $("tvWallGrid")) renderWall();
      return;
    }
    if (t.closest("#tvBrowse, #tvClear")) { findChannel(""); return; }
    if (t.closest("#tvPlayAll")) { st.slots.forEach((_, i) => playSlot(i)); return; }
    if (t.closest("#tvStopAll")) { stopCamera(); renderCameras(); st.slots.forEach((_, i) => renderSlotStage(i)); return; }
    if (t.closest("#tvResetSlots")) { st.slots = DEFAULT_SLOTS.slice(); savePrefs(); renderWall(); return; }
    const wp = t.closest("[data-tv-wallpick]");
    if (wp) {
      const name=wp.dataset.tvWallpick;
      const existing=st.slots.indexOf(name);
      const slot=existing>=0?existing:st.wallPlaying.findIndex(playing=>!playing);
      if(slot<0){
        $("tvDirCount").textContent="Wall full. Change a channel above.";
        return;
      }
      const select=document.querySelector(`[data-tv-slotsel="${slot}"]`);
      if(existing<0){
        select.value=name;
        select.dispatchEvent(new Event("change",{bubbles:true}));
      }
      select.focus({preventScroll:true});
      select.closest(".tv-slot").scrollIntoView({block:"center"});
    }
  }
  function onChange(e) {
    const t = e.target;
    if (!(t instanceof Element)) return;
    if (t.id === "tvLanguage") { filterDirectory(); return; }
    if (t.id === "tvCardSel") { setCardChannel(t.value, { manual: true }); return; }
    if (t.id === "tvAuto") { st.auto = t.checked; savePrefs(); if (st.auto) applyScope(st.scope, { force: true }); return; }
    if (t.matches("[data-tv-slotsel]")) {
      const i = +t.dataset.tvSlotsel;
      st.slots[i] = t.value; st.wallNotes[i] = ""; savePrefs(); renderSlotStage(i);
      const foot = document.querySelector(`[data-tv-slot="${i}"] .tv-slot-foot`);
      if (foot) foot.innerHTML = info(t.value) ? ownership(t.value) + checkedChip(t.value) : "";
    }
  }

  function injectCss() {
    if (document.querySelector('link[href*="tv.css"],link[href^="site.css"]')) return;
    const me = SELF || [...document.scripts].find((s) => /tv\.js/.test(s.src));
    const base = me?.src ? me.src.replace(/tv\.js.*$/, "") : "";
    const l = document.createElement("link");
    l.rel = "stylesheet"; l.href = `${base}tv.css`;
    document.head.appendChild(l);
  }

  function init() {
    injectCss();
    loadPrefs();
    $("mapTv")?.addEventListener("keydown", (e) => { if (e.key === "Escape") { e.preventDefault(); dockTv(false); } });
    const pressed = document.querySelector("[data-watch-scope][aria-pressed='true']");
    if (pressed) st.scope = SCOPES[pressed.dataset.watchScope] ? pressed.dataset.watchScope : "all";
    document.addEventListener("click", onClick);
    document.addEventListener("change", onChange);
    document.addEventListener("input",e=>{if(e.target.id==="tvQuery")filterDirectory()});
    const onScope = (e) => { const s = e.detail?.scope; if (s) applyScope(s); };
    document.addEventListener("mena:scope", onScope);
    document.addEventListener("mena:watch-filter", onScope);
    document.addEventListener("mena:view", () => setTimeout(sync, 0));
    document.addEventListener("mena:desk-panel", sync);
    window.addEventListener("hashchange", () => setTimeout(sync, 0));
    document.addEventListener("mena:feed-updated", (e) => {
      if (Array.isArray(e.detail?.items)) st.feed = Object.assign({}, st.feed, { items: e.detail.items });
      renderCardHeads();
    });
    document.addEventListener("mena:desk-updated", () => { loadSide().then(() => renderCardLead()); });
    window.addEventListener("pageshow", (e) => { if (e.persisted) sync(); });
    window.addEventListener("online", () => { if (shown($("tvCardStage")) && !st.cardPlaying) refresh(); });
    window.addEventListener("pagehide", () => { stopCard(); stopWall(); stopCamera(); });
    scopeFromHash();
    refresh().then(() => setTimeout(reopenDock, 1500));   // after the page itself has drawn
  }

  window.MenaTV = {
    findChannel,
    version: 1,
    state: () => ({ scope: st.scope, channel: st.cardName, mode: st.mode, slots: st.slots.slice(), auto: st.auto, playing: st.cardPlaying }),
    dock: dockTv,
    setScope: (s) => applyScope(s, { force: true }),
    select: (n) => setCardChannel(n, { manual: true }),
    channels: () => JSON.parse(JSON.stringify(channels())),
    stopAll: () => { stopCard(); stopWall(); stopCamera(); },
    refresh,
  };

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
