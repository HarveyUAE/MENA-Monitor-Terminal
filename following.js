(() => {
  "use strict";

  const KEY = "menaFollowing";
  const topics = {
    hormuz: {name:"Strait of Hormuz", detail:"Vessel incidents, passage and maritime advisories."},
    redsea: {name:"Red Sea and Suez", detail:"Shipping incidents, disruption and rerouting."},
    sanctions: {name:"Gulf sanctions", detail:"Designations and restrictions affecting the Gulf."},
  };
  const eventLink = /^#event\/(?:situation\/[a-f0-9]{20}|wire\/https%3A%2F%2F[^/]{1,5990})$/i;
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

    function save(change) {
      if (storageAvailable) state=storedState();
      change(state);
      try {
        localStorage.setItem(KEY,JSON.stringify({version:1,...state}));
        storageAvailable=true;
      } catch { storageAvailable=false; }
      render();
      updateEvent();
    }

    function followButton(id) {
      const selected=own(state.topics,id);
      return `<button type="button" class="btn sm follow-button" data-follow-topic="${id}" aria-pressed="${selected}" aria-label="${esc("Follow "+topics[id].name)}">${selected?"Following":"Follow"}</button>`;
    }

    function updateEvent() {
      if (!currentEvent) {
        eventActions.replaceChildren();
        return;
      }
      const {href,topic}=currentEvent;
      if (location.hash!==href) return;
      const isSaved=state.saved.some(row=>row.href===href);
      const html=`<button class="btn sm" type="button" data-follow-save aria-pressed="${isSaved}" aria-label="Save briefing">${isSaved?"Saved":"Save briefing"}</button>
        ${isTopic(topic)?followButton(topic):""}`;
      if(html!==eventActions.innerHTML) {
        const focused=eventActions.contains(document.activeElement);
        const isFollow=focused && document.activeElement.hasAttribute("data-follow-topic");
        eventActions.innerHTML=html;
        if (focused) eventActions.querySelector(isFollow?"[data-follow-topic]":"[data-follow-save]")?.focus({preventScroll:true});
      }
    }

    function eventCard(row,reviewed) {
      const href=window.MenaBriefings.situationHref(row.id);
      const changed=reviewed && activityAt(row)>reviewed;
      const newEvent=stamp(row.firstSeenAt)>reviewed;
      const update=changed ? `<span class="following-update">${newEvent?"New event":"Evidence updated"}</span>` : "";
      const material=changed && !newEvent && row.material && row.material.title!==row.title ? row.material : null;
      const source=row.publisher ? `<span>${esc(row.publisher)}</span>` : "";
      return `<li><a href="${esc(href)}" dir="auto"${row.language==="ar"?' lang="ar"':''}>${esc(row.title)}</a>
        <div class="following-meta"><span>${esc(row.evidence)}</span>${source}<span>${esc(row.timeLabel)} ${esc(row.time)}</span>${update}</div>
        ${material?`<p class="following-material">Latest material report · ${esc(material.publisher)} <span dir="auto"${material.language==="ar"?' lang="ar"':''}>${esc(material.title)}</span></p>`:""}</li>`;
    }

    function topicCard(id, reviewed) {
      const data=situation.following(id);
      const rows=data.events;
      const changes=reviewed ? rows.filter(row=>activityAt(row)>reviewed) : rows;
      const visible=unreadOnly ? [...changes].sort((a,b)=>activityAt(b)-activityAt(a)) : rows;
      const showAll=expanded.has(id);
      const message=data.checkedAt ?
        data.limited?"Recent results reflect limited source coverage.":"No developments in the tracked window." :
        data.failed?"Source data is temporarily unavailable.":"Checking source coverage…";
      return `<section class="card following-topic" aria-labelledby="following-${id}">
        <header class="following-topic-head"><div><h2 id="following-${id}">${esc(topics[id].name)}</h2>
          <p class="following-meta" data-level="${data.limited?"limited":"normal"}">${esc(data.coverage)}</p></div>
          ${followButton(id)}</header>
        <p class="following-review">${reviewed?`<strong>${changes.length} ${changes.length===1?"update":"updates"}</strong> since ${esc(clockText(reviewed))}`:
          "First review · showing the last seven days"}</p>
        ${visible.length?`<ul class="following-events">${visible.slice(0,showAll?visible.length:5).map(row=>eventCard(row,reviewed)).join("")}</ul>`:
          `<p class="empty">${unreadOnly && reviewed && rows.length ? "No newer developments in the available coverage." : esc(message)}</p>`}
        <footer class="following-topic-actions">
          ${visible.length>5?`<button class="btn sm" type="button" data-follow-expand="${id}" aria-expanded="${showAll}">${showAll?"Show fewer":"Show all "+visible.length}</button>`:""}
          <a class="btn sm" href="#situation/${id}/7d">Open Situation</a>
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
      if (!active()) return;
      refresh.hidden=savedTab();
      refresh.disabled=refreshing;
      refresh.textContent=refreshing?"Refreshing…":"Refresh";
      for (const [id,selected] of [["followingTopicsTab",!savedTab()],["followingSavedTab",savedTab()]]) {
        const tab=document.getElementById(id);
        if (selected) tab.setAttribute("aria-current","page"); else tab.removeAttribute("aria-current");
      }
      const selected=Object.keys(topics).filter(id=>own(state.topics,id));
      const available=Object.keys(topics).filter(id=>!own(state.topics,id));
      const focused=main.contains(document.activeElement)?document.activeElement:null;
      const key=focused?.getAttribute("data-follow-reviewed") || focused?.getAttribute("data-follow-topic") ||
        focused?.getAttribute("data-follow-expand") || focused?.getAttribute("data-follow-remove");
      let html;
      if (savedTab()) {
        html=`<section class="card following-saved"><div class="pad">
          <h2>Saved briefings</h2><p class="note">Saved on this browser. Coverage links are available while the underlying event is retained.</p>
          ${state.saved.length?`<ul class="following-events">${state.saved.map(row=>`<li class="following-saved-row">
            <div><a href="${esc(row.href)}" dir="auto"${row.language==="ar"?' lang="ar"':''}>${esc(row.title)}</a>
              <div class="following-meta"><span>${esc(row.scope)}</span><span>Saved ${esc(clockText(row.savedAt))}</span></div></div>
            <button class="btn sm" type="button" data-follow-remove="${esc(row.href)}" aria-label="${esc("Remove "+row.title+" from saved briefings")}">Remove</button>
          </li>`).join("")}</ul>`:
          '<p class="empty">Open a Full coverage page and choose Save briefing to keep it here.</p>'}
          <a href="#wires/saved">Saved News headlines</a>
        </div></section>`;
      } else {
        html=`<div class="following-layout">
          <div class="following-stream">
          ${selected.length?`<div class="following-filter" role="group" aria-label="Show developments">
              <button type="button" class="btn sm" data-follow-filter="all" aria-pressed="${!unreadOnly}">Latest</button>
              <button type="button" class="btn sm" data-follow-filter="new" aria-pressed="${unreadOnly}">Since last review</button>
            </div>${selected.map(id=>topicCard(id,state.topics[id])).join("")}`:
            '<p class="empty">Follow a topic to see its recent developments and track changes between visits.</p>'}
          </div>
          ${available.length?`<section class="card following-discover"><div class="pad"><h2>${selected.length?"More topics":"Topics to follow"}</h2>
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
    document.addEventListener("mena:situation-updated",render);
    window.addEventListener("storage",event=>{
      if (!storageAvailable || event.key!==KEY && event.key!==null) return;
      state=storedState();
      render();
      updateEvent();
    });
    enter();
    return {onEvent(info) {currentEvent=info && eventLink.test(info.href)?info:null;updateEvent();}};
  };
})();
