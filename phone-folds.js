/* Phones, compact density: long sections start closed and long lists start short, each with a clear toggle.
   This file only marks sections and lists; compact-pages.css hides them, on phone screens alone, so wider screens,
   print and the roomier densities always show everything. */
(() => {
  "use strict";
  // Sections that fold. `open` lists the positions that start open, `first` the one that does, wherever it stands.
  const SECTIONS = [
    { sel: "#todayMore > .gn-p", first: "#lwChanges" },
    { sel: "#bBody > .bsec", open: [0] },
    { sel: '[data-view="brief"] .side > .card:not(.dcard)' },
    { sel: "#scCases > .case", open: [0] },
    { sel: '[data-view="scenarios"] > .grid > div.card' },
    { sel: '[data-view="scorecards"] > .grid > div.card:not(:first-child, #profCard, #cmpCard)', open: [0] },
    { sel: '#exposureMount .ex-sec:not([data-desk="scores"], .ex-path)' },
    { sel: "#marketFinance > .grid > .card:not(#mkBreakevenCard)" },
    { sel: "#chokepointDetails > .card, #freightCard", open: [0] },
    { sel: "#methodStandards > .card:not(.dcard)", open: [0] },
  ];
  // Lists that start short: how many rows show.
  const LISTS = { osRows: 12, mapList: 8, sitList: 14 };
  const chosen = new Map();   // the reader's own choices, kept when a panel is redrawn
  const $ = id => document.getElementById(id);
  const make = (tag, props) => Object.assign(document.createElement(tag), props);

  function headOf(section) {
    return [...section.children].find(el => el.matches(".ch, .top, h2, h3"));
  }
  function setSection(section, open) {
    section.dataset.pf = open ? "open" : "closed";
    section.querySelector(".pf-btn")?.setAttribute("aria-expanded", String(open));
  }
  function markSections() {
    for (const { sel, open = [], first } of SECTIONS) document.querySelectorAll(sel).forEach((section, i) => {
      const head = headOf(section);
      if (!head) return;
      const heading = head.matches("h2, h3") ? head : head.querySelector("h2, h3");
      const title = (heading?.firstChild?.textContent || "").trim();
      if (!title) return;
      const identity = section.closest('[data-view="brief"]')
        ? [$("bDate").dateTime, title] : section.dataset.caseKey || section.id || title;
      const key = JSON.stringify([sel, identity]);
      const changed = section.dataset.pfKey !== key;
      section.dataset.pfKey = key;
      head.dataset.pfHead = "";
      let button = section.querySelector(".pf-btn");
      if (!button) {
        button = make("button", { type: "button", className: "pf-btn" });
        head.after(button);
      }
      if (button.getAttribute("aria-label") !== title) button.setAttribute("aria-label", title);
      if (changed) setSection(section, chosen.get(key) ?? (open.includes(i) || !!first && section.matches(first) || !!section.dataset.lower && location.hash === "#overview/" + section.dataset.lower));   // a direct link opens its section
    });
  }
  function markLists() {
    for (const [id, shown] of Object.entries(LISTS)) {
      const list = $(id);
      if (!list) continue;
      const more = list.children.length > shown;
      if (!list.dataset.pfList) list.dataset.pfList = "short";
      let button = $(id + "More");
      if (!button) {
        button = make("button", { type: "button", id: id + "More", className: "btn pf-more" });
        button.setAttribute("aria-controls", id);
        button.addEventListener("click", () => {
          showAll(list);
          const row = list.children[shown];
          if (!row) return;
          if (row.tabIndex < 0) row.tabIndex = -1;
          row.focus();
        });
        list.after(button);
      }
      button.hidden = !more || list.dataset.pfList === "all";
      const label = "Show all " + list.querySelectorAll(":scope > :not(h3)").length;
      if (button.textContent !== label) button.textContent = label;
    }
  }
  function showAll(list) {
    list.dataset.pfList = "all";
    const button = $(list.id + "More");
    if (button) button.hidden = true;
  }
  /* A link, a jump menu or a script that points inside a closed section or a short list opens it first. Hidden elements
     receive no event, so the two calls that every such jump ends in are where this has to happen. */
  function reveal(el) {
    const section = el.closest?.('[data-pf="closed"]');
    if (section && !el.matches(".pf-btn")) {
      chosen.set(section.dataset.pfKey, true);
      setSection(section, true);
    }
    const list = el.closest?.('[data-pf-list="short"]');
    if (list && el !== list && !el.checkVisibility?.()) showAll(list);
  }
  for (const name of ["focus", "scrollIntoView"]) {
    const owner = name === "focus" ? HTMLElement.prototype : Element.prototype, native = owner[name];
    owner[name] = function (...args) { reveal(this); return native.apply(this, args); };
  }

  document.addEventListener("click", event => {
    const head = event.target.closest?.(".pf-btn, [data-pf-head]");
    const section = head?.closest("[data-pf]");
    if (!section || !matchMedia("(max-width: 599px)").matches || document.documentElement.dataset.density !== "compact") return;
    if (!head.matches(".pf-btn") && event.target.closest("a, select, input, button, label, details")) return;
    const open = section.dataset.pf !== "open";
    chosen.set(section.dataset.pfKey, open);
    setSection(section, open);
  });

  let queued = false;
  const mark = () => { queued = false; markSections(); markLists(); };
  const queue = () => { if (!queued) { queued = true; requestAnimationFrame(mark); } };
  const watcher = new MutationObserver(queue);
  for (const id of ["bBody", "scCases", "exposureMount", "chokepointDetails", ...Object.keys(LISTS)])
    if ($(id)) watcher.observe($(id), { childList: true, subtree: id === "exposureMount" });
  document.addEventListener("DOMContentLoaded", queue);
  mark();
})();
