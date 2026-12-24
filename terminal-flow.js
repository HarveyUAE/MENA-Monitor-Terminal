(() => {
  "use strict";

  const routeLabels = {overview:"Today",wires:"News",situation:"Situation",following:"Watchlist",
    map:"Map",theatres:"Theatres",scorecards:"Country risk",countries:"Country data",brief:"Daily brief",reports:"Deep dives"};
  const rowSelector="[data-news-key]";
  const focusTargets=["[data-save]","[data-rd]","[data-follow-topic]","a[href]","button"];
  const listIds=["feed","rfeed","topNews","sitList","todayLead","todayLeadMore","todayEvents"];
  const listSelector=listIds.map(id=>"#"+id).join(",");
  const keyedRow=(list,key)=>[...list.querySelectorAll(rowSelector)].find(row=>row.dataset.newsKey===key);
  const routeView=()=>document.querySelector(".view:not([hidden])");
  const positions=new Map();
  const markup=new WeakMap();
  const pendingJson=new Map(), jsonBodies=new Map();
  const session=Date.now().toString(36);
  let sequence=0, current=null;
  if ("scrollRestoration" in history) history.scrollRestoration="manual";

  function focusKey(element,view) {
    if(!element || !view?.contains(element))return null;
    const row=element.closest(rowSelector);
    if(row) {
      const list=row.closest(listSelector);
      const action=focusTargets.find(selector=>element.matches(selector));
      if(list?.id && action) {
        return {list:list.id,key:row.dataset.newsKey,action,href:element.getAttribute("href")};
      }
    }
    if(element.id)return {id:element.id};
    const href=element.getAttribute("href");
    return href?{href}:null;
  }

  function findFocus(key,view) {
    if(!key || !view)return null;
    if(key.id) {
      const node=document.getElementById(key.id);
      return view.contains(node)?node:null;
    }
    if(key.key) {
      const list=document.getElementById(key.list);
      const row=list&&keyedRow(list,key.key);
      if(!row)return null;
      const actions=[...(row.matches(key.action)?[row]:[]),...row.querySelectorAll(key.action)];
      return actions.find(node=>!key.href || node.getAttribute("href")===key.href) || actions[0];
    }
    return [...view.querySelectorAll("a[href]")].find(node=>node.getAttribute("href")===key.href);
  }

  function listPosition(list, preferredRow) {
    const top=list.scrollTop, rect=list.getBoundingClientRect();
    const header=document.querySelector(".terminal-bar")?.getBoundingClientRect().bottom || 0;
    const pageAnchor=!top && list.scrollHeight<=list.clientHeight+1 && window.scrollY>0 &&
      rect.bottom>header && (rect.top<header || (preferredRow && rect.top<window.innerHeight));
    if(top<=0 && !pageAnchor)return {top};
    const edge=pageAnchor?header:rect.top;
    const bottom=pageAnchor?window.innerHeight:edge+list.clientHeight;
    const preferred=preferredRow && list.contains(preferredRow) &&
      preferredRow.getBoundingClientRect().bottom>edge && preferredRow.getBoundingClientRect().top<bottom;
    const row=preferred ? preferredRow :
      [...list.querySelectorAll(rowSelector)].find(child=>child.getBoundingClientRect().bottom>edge);
    return {top,pageAnchor,key:row?.dataset.newsKey,
      offset:row?row.getBoundingClientRect().top-(pageAnchor?0:rect.top):0};
  }

  function restoreList(list,saved) {
    // A list that was at its top still is: touching scrollTop here would force a layout for nothing.
    if(!saved.top && !saved.key)return;
    list.scrollTop=saved.top;
    const row=saved.key&&keyedRow(list,saved.key);
    if(!row)return;
    if(saved.pageAnchor)window.scrollBy(0,row.getBoundingClientRect().top-saved.offset);
    else list.scrollTop+=row.getBoundingClientRect().top-list.getBoundingClientRect().top-saved.offset;
  }

  function updateList(list,html,{reset=false,scrollReset=false}={}) {
    const same=markup.get(list)===html;
    if(same) {
      if(reset&&!scrollReset)list.scrollTop=0;
      return;
    }
    const active=document.activeElement;
    const hash=location.hash;
    const restoreFocus=list.contains(active);
    const state=reset||!markup.has(list)?{top:0}:listPosition(list,restoreFocus?active.closest(rowSelector):null);
    const view=routeView(), focus=focusKey(active,view);
    // Reset before replacing the rows. Writing scrollTop just after innerHTML
    // forces layout of the entire new feed before its ARIA updates finish.
    if(reset&&!scrollReset)list.scrollTop=0;
    list.innerHTML=html;
    markup.set(list,html);
    if(!reset)restoreList(list,state);
    if(restoreFocus) {
      const target=findFocus(focus,view) || list;
      if(target===list && !list.hasAttribute("tabindex"))list.tabIndex=-1;
      target.focus({preventScroll:true});
    }
    if(state.key) {
      const scroll=state.pageAnchor?window.scrollY:list.scrollTop;
      requestAnimationFrame(()=>{
        if(location.hash!==hash || markup.get(list)!==html ||
          Math.abs((state.pageAnchor?window.scrollY:list.scrollTop)-scroll)>1)return;
        restoreList(list,state);
      });
    }
  }

  function enter(hash,viewName,origin=document.activeElement) {
    const oldView=routeView();
    if(current && current.hash!==hash) {
      const lists=listIds.map(id=>document.getElementById(id)).filter(list=>oldView?.contains(list));
      const focus=focusKey(origin,oldView);
      const preferred=origin?.closest(rowSelector);
      const listPositions=lists.map(list=>[list.id,listPosition(list,list.id===focus?.list?preferred:null)]);
      const anchor=listPositions.find(([id,state])=>id===focus?.list && state.pageAnchor && state.key) ||
        listPositions.find(([,state])=>state.pageAnchor && state.key);
      positions.set(current.key,{y:window.scrollY,focus,
        lists:listPositions.filter(entry=>!entry[1].pageAnchor || entry===anchor)});
      if(positions.size>50)positions.delete(positions.keys().next().value);
    }
    const previous=current;
    const saved=history.state?.menaRoute;
    if(saved?.hash===hash && typeof saved.key==="string" && saved.key.startsWith(session+"-")) {
      current=saved;
    } else {
      let back=null;
      if(viewName==="signals" && previous && ["event","overview"].includes(previous.view)){
        back={hash:previous.hash||"#overview",label:previous.view==="event"?"coverage":"Today"};
      }
      if(viewName==="event" && previous) {
        if(previous.view==="event")back=previous.back;
        else if(Object.hasOwn(routeLabels,previous.view))back={hash:previous.hash||"#overview",label:routeLabels[previous.view]};
      }
      /* A story opened from the News list: remember the list entry so closing the reader goes Back to it. */
      if(viewName==="wires" && hash.startsWith("#wires/story/") && previous?.view==="wires" && !previous.hash?.startsWith("#wires/story/")) {
        back={hash:previous.hash,label:"News"};
      }
      if(viewName==="markets" && hash.startsWith("#markets/chart/") && previous?.view==="event") {
        back={hash:previous.hash,label:"Coverage"};
      }
      current={hash,view:viewName,key:session+"-"+(++sequence),back};
      history.replaceState({...history.state,menaRoute:current},"");
    }
    return positions.get(current.key);
  }

  function restore(position,view) {
    if(!position)return false;
    window.scrollTo(0,position.y);
    for(const [id,state] of position.lists) {
      const list=document.getElementById(id);
      if(list && view?.contains(list))restoreList(list,state);
    }
    const target=findFocus(position.focus,view);
    (target?.getClientRects().length?target:view?.querySelector("h1"))?.focus({preventScroll:true});
    return true;
  }

  function sourceReturn(){return current?.view==="signals"?current.back:null}
  function coverageReturn(){return current?.view==="event"?current.back:null}
  function storyReturn(){return current?.view==="wires" && current.hash?.startsWith("#wires/story/")?current.back:null}
  function isChartReturn(href){return current?.view==="markets" && current.back?.label==="Coverage" && current.back.hash===href}
  function replaceCurrent(hash){
    if(current)current={...current,hash};
    history.replaceState({...history.state,menaRoute:current},"",hash);
  }
  /* A new history entry for the same view (a filter change): the scroll of the entry being left is kept for Back. */
  function pushRoute(hash){
    if(!current){location.hash=hash;return}
    positions.set(current.key,{y:window.scrollY,focus:null,lists:[]});
    current={hash,view:current.view,key:session+"-"+(++sequence),back:current.back};
    history.pushState({...history.state,menaRoute:current},"",hash);
  }
  function replaceCoverage(hash){
    if(!current||current.view!=="event")return location.replace(hash);
    replaceCurrent(hash);
    window.dispatchEvent(new HashChangeEvent("hashchange"));
  }

  function json(url,revalidate=false) {
    if(pendingJson.has(url))return pendingJson.get(url);
    const pending=(async()=>{
      try {
        const initial=window.menaBootRequests?.get(url);
        if(initial)window.menaBootRequests.delete(url);
        const warm=initial&&Date.now()-initial.at<60000 ? await initial.response : null;
        const response=warm?.ok?warm:await fetch(url,{cache:revalidate?"no-cache":"default",signal:AbortSignal.timeout(45000)});
        if(!response.ok)return null;
        const raw=await response.text();
        const cached=jsonBodies.get(url);
        if(cached?.raw===raw)return cached.value;
        const value=JSON.parse(raw);
        if(!jsonBodies.has(url)&&jsonBodies.size>=24)jsonBodies.delete(jsonBodies.keys().next().value);
        jsonBodies.set(url,{raw,value});
        return value;
      } catch {return null}
    })().finally(()=>pendingJson.delete(url));
    pendingJson.set(url,pending);
    return pending;
  }

  window.MenaTerminalFlow={enter,restore,sourceReturn,coverageReturn,storyReturn,isChartReturn,replaceCurrent,pushRoute,replaceCoverage,updateList,json};
})();
