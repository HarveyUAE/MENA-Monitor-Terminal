(() => {
  "use strict";

  const KEY = "menaFollowing";
  const topics = {
    hormuz: {name:window.MenaTaxonomy.name("hormuz"), detail:"Vessel incidents, passage and maritime advisories."},
    redsea: {name:window.MenaTaxonomy.name("redsea"), detail:"Shipping incidents, disruption and rerouting."},
    sanctions: {name:"Gulf sanctions", detail:"Designations and restrictions affecting the Gulf."},
  };
  const eventLink = /^#(?:event\/(?:situation\/[a-f0-9]{20}|wire\/https%3A%2F%2F[^/]{1,5990})|wires\/story\/[A-Za-z0-9%._~-]{1,5990}(?:\?[A-Za-z0-9%._~=&,-]{0,300})?)$/i;
  const clock = new Intl.DateTimeFormat("en-GB", {
    day:"numeric", month:"short", hour:"2-digit", minute:"2-digit", timeZone:"Asia/Dubai",
  });
  const stamp = value=>typeof value==="number" ? value : Date.parse(value) || 0;
  const clockText = value=>stamp(value) ? clock.format(stamp(value))+" Dubai" : "Time unavailable";
  const isTopic = key=>Object.hasOwn(topics,key);
  const validTime = value=>Number.isFinite(value) && value>=0 && value<=Date.now();
  const activityAt = row=>Math.max(stamp(row.firstSeenAt),stamp(row.updatedAt)) || stamp(row.materialReportAt);
  const blank = ()=>({topics:{},saved:[]});

  function storedState() {
    try {
      const value=JSON.parse(localStorage.getItem(KEY));
      if (value?.version!==1) return blank();
      const enrolled=Object.entries(value.topics || {}).filter(([id,checked])=>isTopic(id) && validTime(checked));
      const saved=Array.isArray(value.saved) ? value.saved.filter(row=>eventLink.test(row?.href) &&
        typeof row.title==="string" && typeof row.scope==="string" && validTime(row.savedAt)).slice(0,100)
        .map(row=>window.MenaEnglish.text(row.title)?row:{...row,title:"Saved briefing",language:"en"}) : [];
      return {topics:Object.fromEntries(enrolled),saved};
    } catch { return blank(); }
  }

  /* ---------- Watchlist core (menaWatchlist.v1) ----------
     Shape: {countries:[ISO2], theatres:[id], chokepoints:[id], keywords:[str], sectors:[str]}.
     On first read it migrates menaWatch (theatres) and menaKw (keywords); both are left in place. */
  const WL_KEY="menaWatchlist.v1";
  const WL_GROUPS=["countries","theatres","chokepoints","keywords","sectors"];
  const WL_LABEL={countries:"Country",theatres:"Theatre",chokepoints:"Chokepoint",keywords:"Keyword",sectors:"Sector"};
  const COUNTRY_NAMES={AE:"UAE",SA:"Saudi Arabia",QA:"Qatar",KW:"Kuwait",OM:"Oman",BH:"Bahrain",IR:"Iran",IQ:"Iraq",EG:"Egypt",IL:"Israel",JO:"Jordan",LB:"Lebanon",TR:"Turkey",SY:"Syria",YE:"Yemen",LY:"Libya",SD:"Sudan",DZ:"Algeria",MA:"Morocco",TN:"Tunisia"};
  const COUNTRY_TERMS={AE:["UAE","United Arab Emirates","Emirati","Dubai","Abu Dhabi","Fujairah"],SA:["Saudi","Riyadh","Jeddah","Yanbu"],QA:["Qatar","Qatari","Doha"],KW:["Kuwait","Kuwaiti"],OM:["Oman","Omani","Muscat"],BH:["Bahrain","Bahraini","Manama"],IR:["Iran","Iranian","Tehran","IRGC"],IQ:["Iraq","Iraqi","Baghdad","Basra","Kurdistan"],EG:["Egypt","Egyptian","Cairo"],IL:["Israel","Israeli","Tel Aviv","Jerusalem"],JO:["Jordan","Jordanian","Amman"],LB:["Lebanon","Lebanese","Beirut","Hezbollah"],TR:["Turkey","Türkiye","Turkiye","Turkish","Ankara"],SY:["Syria","Syrian","Damascus"],YE:["Yemen","Yemeni","Houthi","Houthis","Sanaa","Aden"],LY:["Libya","Libyan","Tripoli"],SD:["Sudan","Sudanese","Khartoum"],DZ:["Algeria","Algerian","Algiers"],MA:["Morocco","Moroccan","Rabat"],TN:["Tunisia","Tunisian","Tunis"]};
  const THEATRE_NAMES=Object.fromEntries(window.MenaTaxonomy.ids.map(id=>[id,window.MenaTaxonomy.name(id)]));
  const CHOKE_NAMES={hormuz:"Hormuz",babelmandeb:"Bab el-Mandeb",suez:"Suez Canal"};
  const CHOKE_TERMS={hormuz:["Hormuz"],babelmandeb:["Bab el-Mandeb","Bab al-Mandab","Bab el Mandeb","Mandeb"],suez:["Suez"]};
  const SECTORS=["Banks","Deals","FX","Sovereigns"];
  const wlBlank=()=>({countries:[],theatres:[],chokepoints:[],keywords:[],sectors:[],searches:[]});
  const SS=window.MenaSavedSearches;
  const wlValid={
    countries:v=>Object.hasOwn(COUNTRY_NAMES,v), theatres:v=>Object.hasOwn(THEATRE_NAMES,v),
    chokepoints:v=>Object.hasOwn(CHOKE_NAMES,v), sectors:v=>SECTORS.includes(v),
    keywords:v=>typeof v==="string" && v.trim().length>0 && v.length<=60,
  };
  const wlClean=raw=>{
    const out=wlBlank();
    for (const g of WL_GROUPS) {
      const list=Array.isArray(raw?.[g]) ? raw[g] : [];
      for (const raw of list) { const v=g==="theatres"?window.MenaTaxonomy.canon(raw):raw; if (typeof v==="string" && wlValid[g](g==="keywords"?v.trim():v) && !out[g].some(x=>x.toLowerCase()===v.toLowerCase())) out[g].push(g==="keywords"?v.trim():v); }
    }
    out.keywords=out.keywords.slice(0,30);
    out.searches=SS.clean(raw?.searches);
    return out;
  };
  const lsRead=key=>{ try { return JSON.parse(localStorage.getItem(key)); } catch { return null; } };
  let wlState=null, wlMem=null, wlVersion=0;
  function wlLoad() {
    let stored=lsRead(WL_KEY);
    if (stored && typeof stored==="object") return wlClean(stored);
    const legacyTheatres=lsRead("menaWatch"), legacyKw=lsRead("menaKw");
    if (!Array.isArray(legacyTheatres) && !Array.isArray(legacyKw)) return wlMem ? wlClean(wlMem) : wlBlank();
    const migrated=wlClean({theatres:legacyTheatres,keywords:legacyKw});
    try { localStorage.setItem(WL_KEY,JSON.stringify(migrated)); } catch {}
    return migrated;
  }
  const wlGet=()=>{ if (!wlState) wlState=wlLoad(); return wlState; };
  function wlCommit(next) {
    wlState=wlClean(next);
    wlMem=wlState;
    wlVersion++;
    try { localStorage.setItem(WL_KEY,JSON.stringify(wlState)); } catch {}
    document.dispatchEvent(new CustomEvent("mena:watchlist",{detail:wlState}));
    return wlState;
  }
  const wlSame=(a,b)=>String(a).toLowerCase()===String(b).toLowerCase();
  function wlAdd(group,value) {
    if (!WL_GROUPS.includes(group)) return false;
    const v=group==="keywords" ? String(value??"").trim() : String(value??"").trim();
    const norm=group==="countries" ? v.toUpperCase() : group==="sectors" ? SECTORS.find(s=>wlSame(s,v)) : group==="keywords" ? v : v.toLowerCase();
    if (!norm || !wlValid[group](norm)) return false;
    const cur=wlGet();
    if (cur[group].some(x=>wlSame(x,norm))) return false;
    wlCommit({...cur,[group]:[...cur[group],norm]});
    return true;
  }
  function wlRemove(group,value) {
    if (!WL_GROUPS.includes(group)) return false;
    const cur=wlGet();
    if (!cur[group].some(x=>wlSame(x,value))) return false;
    wlCommit({...cur,[group]:cur[group].filter(x=>!wlSame(x,value))});
    return true;
  }
  const wlHas=(group,value)=>wlGet()[group]?.some(x=>wlSame(x,value)) ?? false;
  const wlLabel=(group,value)=>group==="countries"?COUNTRY_NAMES[value]||value : group==="theatres"?THEATRE_NAMES[value]||value :
    group==="chokepoints"?CHOKE_NAMES[value]||value : value;
  const wlCount=()=>{ const w=wlGet(); return WL_GROUPS.reduce((n,g)=>n+w[g].length,0)+w.searches.length; };
  /* Free text -> {group,value}. Order: country (code or name), theatre, chokepoint, sector, keyword. */
  function wlParse(text,forceGroup) {
    const t=String(text??"").trim();
    if (!t) return null;
    const low=t.toLowerCase();
    const find=(names,fn)=>Object.keys(names).find(id=>fn(id,names[id]));
    const tests={
      countries:()=>{ const id=find(COUNTRY_NAMES,(k,n)=>k.toLowerCase()===low||n.toLowerCase()===low) ||
        find(COUNTRY_TERMS,(k,terms)=>terms.some(x=>x.toLowerCase()===low)); return id?{group:"countries",value:id}:null; },
      theatres:()=>{ const id=find(THEATRE_NAMES,(k,n)=>k===low||n.toLowerCase()===low); return id?{group:"theatres",value:id}:null; },
      chokepoints:()=>{ const id=find(CHOKE_NAMES,(k,n)=>k===low||n.toLowerCase()===low) ||
        find(CHOKE_TERMS,(k,terms)=>terms.some(x=>x.toLowerCase()===low)); return id?{group:"chokepoints",value:id}:null; },
      sectors:()=>{ const s=SECTORS.find(x=>x.toLowerCase()===low); return s?{group:"sectors",value:s}:null; },
      keywords:()=>wlValid.keywords(t)?{group:"keywords",value:t}:null,
    };
    if (forceGroup) return tests[forceGroup]?.() || (forceGroup==="keywords"?null:null);
    return tests.countries() || tests.theatres() || tests.chokepoints() || tests.sectors() || tests.keywords();
  }
  const reEsc=s=>s.replace(/[.*+?^${}()|[\]\\]/g,"\\$&");
  const wordRe=terms=>new RegExp("(?<![\\p{L}\\p{N}])(?:"+terms.map(reEsc).join("|")+")(?![\\p{L}\\p{N}])","iu");
  let matchCache={v:-1,rules:[]};
  function matchRules() {
    if (matchCache.v===wlVersion && matchCache.s===wlState) return matchCache.rules;
    const w=wlGet(), rules=[];
    for (const c of w.countries) rules.push({group:"countries",value:c,label:COUNTRY_NAMES[c],re:wordRe(COUNTRY_TERMS[c]||[COUNTRY_NAMES[c]])});
    for (const c of w.chokepoints) rules.push({group:"chokepoints",value:c,label:CHOKE_NAMES[c],re:wordRe(CHOKE_TERMS[c]||[CHOKE_NAMES[c]])});
    for (const k of w.keywords) rules.push({group:"keywords",value:k,label:k,re:wordRe([k])});
    matchCache={v:wlVersion,s:wlState,rules};
    return rules;
  }
  /* meta may carry {theatre, countries:[ISO2]} (feed items); text is searched for countries, chokepoints and keywords. */
  function wlMatch(text,meta={}) {
    const w=wlGet(), hits=[], t=String(text??"");
    if (meta.theatre && w.theatres.includes(meta.theatre)) hits.push({group:"theatres",value:meta.theatre,label:THEATRE_NAMES[meta.theatre]||meta.theatre});
    const iso=Array.isArray(meta.countries) ? meta.countries : [];
    for (const rule of matchRules()) {
      if (rule.group==="countries" && iso.includes(rule.value) || t && rule.re.test(t)) hits.push({group:rule.group,value:rule.value,label:rule.label});
    }
    for (const rule of searchRules()) if (searchHit(rule,t,meta)) hits.push({group:"searches",value:rule.name,label:rule.name});
    return hits;
  }
  /* ---------- saved searches as alert rules ---------- */
  let searchCache={s:null,rules:[]};
  function searchRules() {
    const w=wlGet();
    if (searchCache.s!==w) searchCache={s:w,rules:window.MenaNewsState?SS.compile(window.MenaNewsState,w.searches):[]};
    return searchCache.rules;
  }
  const searchHit=SS.hit, searchHref=SS.hrefOf;
  function saveSearch(name,query,alert=false) {
    const nm=SS.tidyName(name), q=String(query??"").replace(/^[#?]/,"");
    if (!nm) return {ok:false,reason:"Name the search first."};
    if (!SS.QUERY.test(q)) return {ok:false,reason:"That filter cannot be saved."};
    const cur=wlGet();
    if (cur.searches.some(x=>wlSame(x.name,nm))) return {ok:false,reason:`A search named "${nm}" already exists.`};
    if (cur.searches.length>=SS.MAX) return {ok:false,reason:`You can keep ${SS.MAX} saved searches. Remove one first.`};
    wlCommit({...cur,searches:[...cur.searches,{name:nm,query:q,alert:!!alert}]});
    return {ok:true,name:nm};
  }
  function removeSearch(name) {
    const cur=wlGet();
    if (!cur.searches.some(x=>wlSame(x.name,name))) return false;
    wlCommit({...cur,searches:cur.searches.filter(x=>!wlSame(x.name,name))});
    return true;
  }
  function setSearchAlert(name,on) {
    const cur=wlGet();
    if (!cur.searches.some(x=>wlSame(x.name,name))) return false;
    wlCommit({...cur,searches:cur.searches.map(x=>wlSame(x.name,name)?{...x,alert:!!on}:x)});
    return true;
  }
  window.MenaWatchlist={
    groups:WL_GROUPS, labels:WL_LABEL, names:{countries:COUNTRY_NAMES,theatres:THEATRE_NAMES,chokepoints:CHOKE_NAMES,sectors:SECTORS},
    get:()=>structuredClone(wlGet()), has:wlHas, add:wlAdd, remove:wlRemove, parse:wlParse, match:wlMatch,
    label:wlLabel, count:wlCount, isEmpty:()=>wlCount()===0,
    searches:()=>structuredClone(wlGet().searches), saveSearch, removeSearch, setSearchAlert, searchHref,
    toggle(group,value){ return wlHas(group,value) ? (wlRemove(group,value),false) : wlAdd(group,value); },
  };
  /* Where each watchlist rule leads in News: the same filter the rule matches on. Chokepoints and sectors have no News facet, so they search. */
  const wlFeedHref=(group,value)=>{
    const q=(k,v)=>"#wires?"+k+"="+encodeURIComponent(v);
    if (group==="theatres") return q("theatre",value);
    if (group==="countries") return q("country",value);
    if (group==="chokepoints") return q("q",CHOKE_NAMES[value]||value);
    return q("q",value);
  };
  window.MenaWatchlist.feedHref=wlFeedHref;
  /* Follow buttons in the story reader and cards: data-wl-follow="group|value". One delegated handler, state from the watchlist. */
  const syncFollow=()=>{
    for (const b of document.querySelectorAll("[data-wl-follow]")) {
      const [group,...rest]=b.dataset.wlFollow.split("|"), value=rest.join("|");
      const on=wlHas(group,value);
      b.setAttribute("aria-pressed",String(on));
      const label=b.dataset.wlLabel || (b.dataset.wlLabel=b.textContent.replace(/^(?:Following\s*\u2713?|Follow)\s+/,""));
      b.textContent=(on?"Following \u2713 ":"Follow ")+label;
    }
    /* The compact menu says how many of its rules are on, so the follow state is visible while it is closed. */
    for (const menu of document.querySelectorAll(".rd-fmenu")) {
      const n=menu.querySelectorAll('[data-wl-follow][aria-pressed="true"]').length;
      const summary=menu.querySelector("[data-follow-summary]");
      if (summary) summary.textContent=n?`Follow\u2026 (${n} followed \u2713)`:"Follow\u2026";
    }
  };
  document.addEventListener("click",event=>{
    const b=event.target.closest?.("[data-wl-follow]");
    if (!b) return;
    event.preventDefault();
    const [group,...rest]=b.dataset.wlFollow.split("|"), value=rest.join("|");
    const on=window.MenaWatchlist.toggle(group,value);
    syncFollow();
    document.dispatchEvent(new CustomEvent("mena:follow-toggled",{detail:{group,value,on,label:wlLabel(group,value)}}));
  });
  document.addEventListener("mena:watchlist",syncFollow);
  document.addEventListener("mena:event-actions",()=>setTimeout(syncFollow,0));
  window.MenaWatchlist.syncFollow=syncFollow;
  window.addEventListener("storage",event=>{
    if (event.key!==WL_KEY && event.key!==null) return;
    wlState=null; wlVersion++;
    document.dispatchEvent(new CustomEvent("mena:watchlist",{detail:wlGet()}));
  });
  function ensureCss() {
    if (document.querySelector('link[href^="changes.css"],link[href^="site.css"]')) return;
    const link=document.createElement("link");
    link.rel="stylesheet"; link.href="changes.css?v=1";
    link.onerror=()=>link.remove();
    document.head.append(link);
  }

  window.startMenaFollowing = ({esc,situation,toast})=>{
    const view=document.getElementById("followingView");
    const main=document.getElementById("followingContent");
    const notice=document.getElementById("followingNotice");
    const refresh=document.getElementById("followingRefresh");
    const eventActions=document.getElementById("eventFollowActions");
    const watchLink=document.querySelector('[data-view="overview"] .section-nav [data-v="following"]');
    const countBadge=document.createElement("span");
    countBadge.className="following-count";
    countBadge.hidden=true;
    watchLink?.append(countBadge);
    let state=storedState(), storageAvailable=true, currentEvent=null, refreshing=false;
    let unreadOnly=Object.values(state.topics).some(Boolean);
    const expanded=new Set();
    const active=()=>location.hash.split("/")[0]==="#following";
    const savedTab=()=>location.hash.split("/")[1]==="saved";
    const own=(obj,key)=>Object.hasOwn(obj,key);
    ensureCss();

    /* ---- Watchlist manager (countries, theatres, chokepoints, keywords) ---- */
    const manager=document.createElement("section");
    manager.id="watchlistManager";
    manager.className="card wl-manager";
    manager.setAttribute("aria-labelledby","wlTitle");
    manager.innerHTML=`<h2 class="watch-sr" id="wlTitle">My watchlist</h2>
      <div class="wl-body"><div id="wlChips" class="wl-chips"></div>
        <form class="wl-form" id="wlForm" autocomplete="off">
          <div class="wl-row"><label class="wl-label" for="wlInput">Follow</label>
            <input id="wlInput" class="wl-input" type="text" list="wlOptions" maxlength="60" placeholder="A country, strait or word, e.g. Kuwait" enterkeyhint="done">
            <select id="wlGroup" class="wl-select" aria-label="Type">
              <option value="">Any type</option><option value="countries">Country</option><option value="theatres">Theatre</option>
              <option value="chokepoints">Chokepoint</option><option value="keywords">Keyword</option><option value="sectors">Sector</option>
            </select>
            <button class="btn sm" type="submit">Add</button>
          </div>
          <datalist id="wlOptions"></datalist>
        </form>
        <p id="wlMsg" class="wl-msg" role="status" aria-live="polite"></p></div>`;
    (document.getElementById("watchMatches") || main).before(manager);
    const wlOptions=manager.querySelector("#wlOptions");
    const names=window.MenaWatchlist.names;
    wlOptions.innerHTML=[...Object.values(names.countries).map(n=>[n,"Country"]),...Object.values(names.theatres).map(n=>[n,"Theatre"]),
      ...Object.values(names.chokepoints).map(n=>[n,"Chokepoint"]),...names.sectors.map(n=>[n,"Sector"])]
      .map(([n,t])=>`<option value="${esc(n)}" label="${t}"></option>`).join("");
    function renderManager() {
      manager.hidden=!active() || savedTab();
      if (manager.hidden) return;
      const w=window.MenaWatchlist.get();
      const chips=window.MenaWatchlist.groups.filter(g=>w[g].length).map(g=>`<div class="wl-group"><span class="wl-group-name">${window.MenaWatchlist.labels[g]}</span>
        <ul class="wl-list">${w[g].map(v=>`<li class="wl-chip"><a class="wl-open" href="${esc(wlFeedHref(g,v))}" title="Open in News" aria-label="${esc("Open "+window.MenaWatchlist.label(g,v)+" in News")}">${esc(window.MenaWatchlist.label(g,v))}</a><button type="button" class="wl-x" data-wl-remove="${esc(g+"|"+v)}" aria-label="${esc("Remove "+window.MenaWatchlist.label(g,v)+" from watchlist")}">✕</button></li>`).join("")}</ul></div>`).join("");
      const searches=w.searches.length?`<div class="wl-group"><span class="wl-group-name">Saved search</span>
        <ul class="wl-list">${w.searches.map(x=>`<li class="wl-chip"><a class="wl-open" href="${esc(window.MenaWatchlist.searchHref(x))}" title="Open in News" aria-label="${esc("Open saved search "+x.name+" in News")}">${esc(x.name)}</a><button type="button" class="wl-alert" data-wl-search-alert="${esc(x.name)}" aria-pressed="${x.alert}" title="${x.alert?"Alert on: matching stories are watchlist hits. Select to turn off.":"Alert off. Select to flag matching stories as watchlist hits."}">${x.alert?"Alert on":"Alert off"}</button><button type="button" class="wl-x" data-wl-search-remove="${esc(x.name)}" aria-label="${esc("Remove saved search "+x.name)}">✕</button></li>`).join("")}</ul></div>`:"";
      const html=chips+searches;
      const box=manager.querySelector("#wlChips");
      if (box.innerHTML!==html) box.innerHTML=html;
    }
    const wlMsg=text=>{ manager.querySelector("#wlMsg").textContent=text; };
    manager.addEventListener("submit",event=>{
      event.preventDefault();
      const input=manager.querySelector("#wlInput"), group=manager.querySelector("#wlGroup").value;
      const text=input.value.trim();
      if (!text) { wlMsg("Enter a country, theatre, chokepoint or keyword."); return; }
      const W=window.MenaWatchlist;
      const hits=group ? [W.parse(text,group)] : [W.parse(text)];
      if (!group) {
        const theatre=W.parse(text,"theatres"), choke=W.parse(text,"chokepoints");
        if (theatre && choke) hits.splice(0,1,theatre,choke);
      }
      const targets=hits.filter(Boolean);
      if (!targets.length) { wlMsg(`Could not add "${text}" as a ${W.labels[group].toLowerCase()}.`); return; }
      const added=targets.filter(t=>W.add(t.group,t.value));
      if (added.length) { input.value=""; wlMsg("Added "+added.map(t=>`${W.label(t.group,t.value)} (${W.labels[t.group].toLowerCase()})`).join(" and ")+"."); }
      else wlMsg(`${text} is already on your watchlist.`);
      input.focus();
    });
    manager.addEventListener("click",event=>{
      const alertBtn=event.target.closest("[data-wl-search-alert]");
      if (alertBtn) { const name=alertBtn.dataset.wlSearchAlert; const on=alertBtn.getAttribute("aria-pressed")!=="true"; window.MenaWatchlist.setSearchAlert(name,on); wlMsg(`Alert ${on?"on":"off"} for ${name}.`); return; }
      const dropSearch=event.target.closest("[data-wl-search-remove]");
      if (dropSearch) { window.MenaWatchlist.removeSearch(dropSearch.dataset.wlSearchRemove); wlMsg(`Removed saved search ${dropSearch.dataset.wlSearchRemove}.`); manager.querySelector("#wlInput").focus(); return; }
      const button=event.target.closest("[data-wl-remove]");
      if (!button) return;
      const [group,...rest]=button.dataset.wlRemove.split("|"), value=rest.join("|");
      if (window.MenaWatchlist.remove(group,value)) wlMsg(`Removed ${window.MenaWatchlist.label(group,value)}.`);
      manager.querySelector("#wlInput").focus();
    });
    document.addEventListener("mena:watchlist",renderManager);

    function save(change) {
      if (storageAvailable) state=storedState();
      change(state);
      try {
        localStorage.setItem(KEY,JSON.stringify({version:1,...state}));
        storageAvailable=true;
      } catch { storageAvailable=false; }
      render();
      updateEvent();
      document.dispatchEvent(new Event("mena:following-changed"));
    }

    function followButton(id,label) {
      if (!isTopic(id)) return "";
      const selected=own(state.topics,id);
      const text=label || (selected?"Following":"Follow");
      return `<button type="button" class="btn sm follow-button" data-follow-topic="${id}" aria-pressed="${selected}" aria-label="${esc("Follow "+topics[id].name)}">${esc(text)}</button>`;
    }

    function updateEvent() {
      const saveMount=document.getElementById("eventSaveMount");
      const followMount=document.getElementById("eventFollowMount");
      if (!currentEvent) {
        eventActions.replaceChildren();
        saveMount?.replaceChildren();
        followMount?.replaceChildren();
        return;
      }
      const {href,topic}=currentEvent;
      if (location.hash!==href) return;
      const isSaved=state.saved.some(row=>row.href===href);
      const saveHtml=`<button class="btn sm" type="button" data-follow-save aria-pressed="${isSaved}" aria-label="Save briefing">${isSaved?"Saved briefing":"Save briefing"}</button>`;
      const followHtml=isTopic(topic)?followButton(topic):"";
      const set=(node,html,selector)=>{
        if (!node || html===node.innerHTML) return;
        const focused=node.contains(document.activeElement) && document.activeElement.matches(selector);
        node.innerHTML=html;
        if (focused) node.querySelector(selector)?.focus({preventScroll:true});
      };
      if (!saveMount) {
        // Fallback when the event page has no action row: keep both in the header cluster.
        set(eventActions,saveHtml+followHtml,"[data-follow-save],[data-follow-topic]");
        return;
      }
      eventActions.replaceChildren();
      set(saveMount,saveHtml,"[data-follow-save]");
      set(followMount,followHtml,"[data-follow-topic]");
    }

    function eventCard(row,reviewed) {
      const href=window.MenaBriefings.situationHref(row.id);
      const changed=reviewed && activityAt(row)>reviewed;
      const newEvent=stamp(row.firstSeenAt)>reviewed;
      const update=changed ? `<span class="following-update">${newEvent?"New event":"Evidence updated"}</span>` : "";
      const material=changed && !newEvent && row.material && row.material.title!==row.title ? row.material : null;
      const source=row.publisher ? `<span>${esc(row.publisher)}</span>` : "";
      return `<li><a href="${esc(href)}" dir="auto"${row.language==="ar"?' lang="ar"':''}>${esc(window.MenaAnswers?.notice(row.title,row.summary)?.title||row.title)}</a>
        <div class="following-meta">${row.evidence?`<span>${esc(row.evidence)}</span>`:""}${source}<span>${esc(row.timeLabel)} ${esc(row.time)}</span>${update}</div>
        ${material?`<p class="following-material">Latest material report · ${esc(material.publisher)} <span dir="auto"${material.language==="ar"?' lang="ar"':''}>${esc(window.MenaAnswers?.notice(material.title)?.title||material.title)}</span></p>`:""}</li>`;
    }

    function topicCard(id, reviewed) {
      const data=situation.following(id);
      const rows=data.events;
      const changes=reviewed ? rows.filter(row=>activityAt(row)>reviewed) : rows;
      const visible=unreadOnly ? [...changes].sort((a,b)=>activityAt(b)-activityAt(a)) : rows;
      const showAll=expanded.has(id);
      const message=data.checkedAt ?
        "No developments in the tracked window." :
        data.failed?"Source data is temporarily unavailable.":"Checking source coverage…";
      return `<section class="card following-topic" aria-labelledby="following-${id}">
        <header class="following-topic-head"><div><h2 id="following-${id}">${esc(topics[id].name)}</h2>
          <p class="following-meta" data-level="${data.limited?"limited":"normal"}">${data.failed&&!data.checkedAt?"Developments unavailable":""}</p></div>
          ${followButton(id)}</header>
        <p class="following-review">${reviewed?`<strong>${changes.length} ${changes.length===1?"update":"updates"}</strong> since ${esc(clockText(reviewed))}`:
          "First review · showing the last seven days"}</p>
        ${visible.length?`<ul class="following-events">${visible.slice(0,showAll?visible.length:5).map(row=>eventCard(row,reviewed)).join("")}</ul>`:
          `<p class="empty">${unreadOnly && reviewed && rows.length ? "No newer developments in the available coverage." : esc(message)}</p>`}
        <footer class="following-topic-actions">
          ${visible.length>5?`<button class="btn sm" type="button" data-follow-expand="${id}" aria-expanded="${showAll}">${showAll?"Show fewer":"Show all "+visible.length}</button>`:""}
          <a class="btn sm" href="${id==="sanctions"?"#wires?topic=Sanctions":"#wires?theatre="+id}">Open in News</a>
          <a class="btn sm" href="#situation/${id}/7d">Open the timeline</a>
          <button class="btn sm" type="button" data-follow-reviewed="${id}" ${!data.checkedAt || stamp(data.checkedAt)<=reviewed || !rows.length?"disabled":""}>Mark all reviewed</button>
        </footer>
      </section>`;
    }

    function render() {
      const changed=Object.entries(state.topics).reduce((total,[id,reviewed])=>total+(reviewed ?
        situation.following(id).events.filter(row=>activityAt(row)>reviewed).length : 0),0);
      countBadge.hidden=!changed;
      countBadge.textContent=changed ? String(changed) : "";
      if(changed) watchLink?.setAttribute("aria-label",`Following, ${changed} ${changed===1?"update":"updates"}`);
      else watchLink?.removeAttribute("aria-label");
      renderManager();
      if (!active()) return;
      refresh.hidden=savedTab();
      refresh.disabled=refreshing;
      refresh.textContent=refreshing?"Refreshing…":"Refresh";
      for (const [id,selected] of [["followingTopicsTab",!savedTab()],["followingSavedTab",savedTab()]]) {
        const tab=document.getElementById(id);
        if (selected) tab.setAttribute("aria-current","page"); else tab.removeAttribute("aria-current");
      }
      const title=document.getElementById("followingTitle"),sub=document.getElementById("followingSub"),n=state.saved.length;
      if (savedTab()) title.textContent=n?`${n} ${n===1?"briefing is":"briefings are"} saved in this browser.`:"No briefing is saved yet.";
      sub.textContent=savedTab()?"To keep a story here, open its full coverage and choose Save briefing.":"What you follow is kept in this browser only. The newest matches also show on Today.";
      const selected=Object.keys(topics).filter(id=>own(state.topics,id));
      const available=Object.keys(topics).filter(id=>!own(state.topics,id));
      const focused=main.contains(document.activeElement)?document.activeElement:null;
      const key=focused?.getAttribute("data-follow-reviewed") || focused?.getAttribute("data-follow-topic") ||
        focused?.getAttribute("data-follow-expand") || focused?.getAttribute("data-follow-remove");
      let html;
      if (savedTab()) {
        html=`<section class="card following-saved"><div class="ch"><h2>Saved briefings</h2><a class="more" href="#wires/saved">Saved headlines</a></div><div class="pad">
          ${state.saved.length?`<ul class="following-events">${state.saved.map(row=>`<li class="following-saved-row">
            <div><a href="${esc(row.href)}" dir="auto"${row.language==="ar"?' lang="ar"':''}>${esc(window.MenaAnswers?.notice(row.title,row.summary)?.title||row.title)}</a>
              <div class="following-meta"><span>${esc(row.scope)}</span><span>Saved ${esc(clockText(row.savedAt))}</span></div></div>
            <button class="btn sm" type="button" data-follow-remove="${esc(row.href)}" aria-label="${esc("Remove "+row.title+" from saved briefings")}">Remove</button>
          </li>`).join("")}</ul>`:
          '<p class="empty">Nothing saved yet.</p>'}
        </div></section>`;
      } else {
        html=`<div class="following-layout">
          ${selected.length?`<div class="following-stream">
          <div class="following-filter" role="group" aria-label="Show developments">
              <button type="button" class="btn sm" data-follow-filter="all" aria-pressed="${!unreadOnly}">Latest</button>
              <button type="button" class="btn sm" data-follow-filter="new" aria-pressed="${unreadOnly}">Since last review</button>
            </div>${selected.map(id=>topicCard(id,state.topics[id])).join("")}</div>`:""}
          ${available.length?`<section class="card following-discover"><div class="ch"><h2>${selected.length?"More timelines":"Timelines to follow"}</h2><small>Every dated event on one subject, besides your list above</small></div><div class="pad">
            <ul class="following-events">${available.map(id=>`<li class="following-saved-row"><div><strong>${esc(topics[id].name)}</strong>
              <div class="following-meta">${esc(topics[id].detail)}</div></div>${followButton(id)}</li>`).join("")}</ul></div></section>`:""}
          </div>`;
      }
      if (main.innerHTML===html) return;
      main.innerHTML=html;
      if (focused) {
        const attr=[...focused.attributes].find(a=>a.name.startsWith("data-follow-"));
        const target=attr && main.querySelector(`[${attr.name}="${CSS.escape(key ?? attr.value)}"]:not(:disabled)`);
        const href=focused.getAttribute("href");
        const link=href && [...main.querySelectorAll("a[href]")].find(anchor=>anchor.getAttribute("href")===href);
        (target || link || view.querySelector("h1"))?.focus({preventScroll:true});
      }
    }

    function recordNotice(text) {
      notice.textContent=text;
      if (!storageAvailable) toast("Browser storage is unavailable. This change applies to this visit.");
    }

    async function enter(force=false) {
      if (!active()) return;
      render();
      if (savedTab() || refreshing) return;
      refreshing=true;
      render();
      try { await (force ? situation.refresh() : situation.load()); }
      finally { refreshing=false; render(); }
    }

    document.addEventListener("click",event=>{
      const button=event.target.closest("button");
      if (!button) return;
      const {followTopic, followReviewed, followFilter, followExpand, followRemove}=button.dataset;
      if (isTopic(followTopic)) {
        let followed;
        save(value=>{
          followed=!own(value.topics,followTopic);
          if (followed) value.topics[followTopic]=0;
          else delete value.topics[followTopic];
        });
        recordNotice((followed?"Following ":"Unfollowed ")+topics[followTopic].name+".");
        if (followed && active()) enter();
      } else if (isTopic(followReviewed)) {
        const checked=stamp(situation.following(followReviewed).checkedAt);
        if (!checked || !validTime(checked)) return;
        save(value=>{
          if (own(value.topics,followReviewed)) value.topics[followReviewed]=Math.max(checked,value.topics[followReviewed]);
        });
        recordNotice(topics[followReviewed].name+" marked reviewed through "+clockText(checked)+".");
      } else if (followFilter!==undefined) {
        unreadOnly=followFilter==="new";
        render();
      } else if (isTopic(followExpand)) {
        if (expanded.has(followExpand)) expanded.delete(followExpand); else expanded.add(followExpand);
        render();
      } else if (followRemove!==undefined) {
        const item=state.saved.find(row=>row.href===followRemove);
        if (!item) return;
        save(value=>{value.saved=value.saved.filter(row=>row.href!==item.href);});
        recordNotice("Removed from saved briefings.");
      } else if (button.hasAttribute("data-follow-save") && currentEvent && location.hash===currentEvent.href) {
        let added;
        save(value=>{
          const exists=value.saved.some(row=>row.href===currentEvent.href);
          value.saved=value.saved.filter(row=>row.href!==currentEvent.href);
          added=!exists;
          if(added) value.saved=[{...currentEvent,savedAt:Date.now()},...value.saved].slice(0,100);
        });
        recordNotice(added?"Briefing saved.":"Briefing removed from saved.");
      }
    });

    refresh.addEventListener("click",()=>enter(true));
    document.addEventListener("mena:view",()=>enter());
    document.addEventListener("mena:event-actions",updateEvent);
    document.addEventListener("mena:situation-updated",render);
    window.addEventListener("storage",event=>{
      if (!storageAvailable || event.key!==KEY && event.key!==null) return;
      state=storedState();
      render();
      updateEvent();
      document.dispatchEvent(new Event("mena:following-changed"));
    });
    enter();
    return window.MenaFollowing={
      onEvent(info) {currentEvent=info && eventLink.test(info.href)?info:null;updateEvent();},
      topicButton:followButton,
      selectedTopics:()=>Object.keys(state.topics),
      topicEvents:id=>isTopic(id) ? situation.following(id).events : [],
    };
  };
})();
