/* Replace the second header row only after quick navigation is available. */
(() => {
  const items = [
    ["Today","overview","M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z"],
    ["News","wires","M4 4h16v16H4zM8 8h8M8 12h8M8 16h4"],
    ["Map","map","M9 4L3 6v14l6-2 6 2 6-2V4l-6 2-6-2zM9 4v14M15 6v14"],
    ["Analysis","scenarios","M4 20V9M12 20V4M20 20v-7"],
    ["Markets","markets","M3 18l7-8 4 4 7-9M15 5h6v6"],
    ["Search","search","M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0M15 15l6 6"]
  ];
  const nav=document.createElement("nav");
  nav.id="mobileNav";
  nav.className="mobile-nav";
  nav.setAttribute("aria-label","Quick navigation");
  for(const [name,id,path] of items){
    const search=id==="search";
    const el=document.createElement(search?"button":"a");
    el.dataset.mn=id;
    if(search) el.onclick=()=>document.getElementById("openCmd").click();
    else el.href=id==="map"?"#overview/map":"#"+id;
    el.innerHTML=`<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><path d="${path}"/></svg>${name}`;
    nav.append(el);
  }
  document.body.append(nav);
  const sync=()=>{
    const current=document.querySelector("#mtabs [aria-current]");
    for(const el of nav.querySelectorAll("a")){
      const active=el.dataset.mn===(location.hash==="#overview/map"?"map":current?.dataset.v);
      el.classList.toggle("on",active);
      if(active)el.setAttribute("aria-current",current.getAttribute("aria-current"));
      else el.removeAttribute("aria-current");
    }
  };
  new MutationObserver(sync).observe(document.getElementById("mtabs"),{subtree:true,attributes:true,attributeFilter:["aria-current"]});
  window.addEventListener("hashchange",sync);
  sync();
})();
