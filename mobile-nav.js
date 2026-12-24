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
  const primary=document.getElementById("mtabs");
  const header=primary.closest("header");
  for(const [name,id,path] of items){
    const search=id==="search";
    const el=document.createElement(search?"button":"a");
    el.dataset.mn=id;
    if(search){
      el.type="button";
      el.setAttribute("aria-haspopup","dialog");
      el.addEventListener("click",()=>{
        el.focus({preventScroll:true});
        document.getElementById("openCmd").click();
      });
    }
    else el.href=id==="map"?"#overview/map":"#"+id;
    el.innerHTML=`<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${path}"/></svg>${name}`;
    nav.append(el);
  }
  header.after(nav);
  document.documentElement.classList.add("has-mnav");
  const links=nav.querySelectorAll("a");
  const sync=()=>{
    const current=primary.querySelector("[aria-current]");
    const route=location.hash.slice(1).split("?")[0];
    const map=route==="map"||route.startsWith("map/")||route==="overview/map";
    for(const link of links){
      const state=map
        ? link.dataset.mn==="map" && "page"
        : link.dataset.mn===current?.dataset.v && current.getAttribute("aria-current");
      link.classList.toggle("on",Boolean(state));
      if(state)link.setAttribute("aria-current",state);
      else link.removeAttribute("aria-current");
    }
  };
  new MutationObserver(sync).observe(primary,{subtree:true,attributes:true,attributeFilter:["aria-current"]});
  window.addEventListener("hashchange",sync);
  sync();

  // Escape closes the innermost disclosure and returns focus to its summary.
  for(const panel of header.querySelectorAll("#myMenu, #deskMenu .dispBox")){
    panel.addEventListener("keydown",event=>{
      if(event.key!=="Escape"||!panel.open)return;
      event.preventDefault();
      event.stopPropagation();
      panel.open=false;
      panel.querySelector("summary").focus();
    });
  }
})();
