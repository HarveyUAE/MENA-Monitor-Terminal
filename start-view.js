/* "Start with a view": first-visit chooser (idea borrowed from worldmonitor.app). Remembered in localStorage; reopen with the Views button. */
(function () {
  "use strict";
  var KEY = "menaStartView.v1";
  var VIEWS = [
    ["Today's developments", "What changed in the last 24 hours, the map and the Gulf briefing.", "#overview"],
    ["Breaking news", "Live wire from publishers across the region, graded and de-duplicated.", "#wires"],
    ["Open sources", "Check public posts and original reports against regional developments.", "#signals"],
    ["Crisis & security", "Conflict, maritime incidents and military layers on the live map.", "#map/24h/conflict"],
    ["Markets & macro", "Brent, LNG, FX, Gulf equities and the calendar.", "#markets"],
    ["Track a country", "Six-dimension risk scorecards for 20 economies.", "#scorecards"]
  ];
  var CHIPS = [["Iran", "IR"], ["Saudi Arabia", "SA"], ["UAE", "AE"], ["Israel", "IL"], ["Egypt", "EG"], ["Yemen", "YE"], ["Iraq", "IQ"]];
  var esc = function (s) { return String(s).replace(/[&<>"']/g, function (c) { return {"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]; }); };
  var get = function () { try { return localStorage.getItem(KEY); } catch (e) { return "x"; } };
  var set = function (v) { try { localStorage.setItem(KEY, v); } catch (e) {} };
  var SAVED = "menaSavedViews.v1", MAX_SAVED = 8;
  var saved = function () {
    try { var v = JSON.parse(localStorage.getItem(SAVED)); return Array.isArray(v) ? v.filter(function (x) { return x && typeof x.name === "string" && /^#[\w\-./,%]*$/.test(x.hash || ""); }).slice(0, MAX_SAVED) : []; } catch (e) { return []; }
  };
  var putSaved = function (list) { try { localStorage.setItem(SAVED, JSON.stringify(list.slice(0, MAX_SAVED))); } catch (e) {} };
  var savedHtml = function () {
    var list = saved();
    return (list.length ? '<ul class="sv-saved">' + list.map(function (v, i) {
      return '<li><a href="' + esc(v.hash) + '" data-sv="saved">' + esc(v.name) + '</a><button type="button" class="sv-del" data-del="' + i + '" aria-label="Delete saved view ' + esc(v.name) + '">✕</button></li>';
    }).join("") + "</ul>" : '<p class="sv-empty">No saved views yet. Open any page, map view or country, then save it here.</p>') +
      '<form class="sv-save" id="svSaveForm"><input id="svName" type="text" maxlength="40" placeholder="Name this view" aria-label="Name for the saved view" autocomplete="off"><button type="submit" class="btn sm"' + (list.length >= MAX_SAVED ? " disabled" : "") + '>Save current view</button></form>';
  };
  var dlg;
  function build() {
    if (dlg) return dlg;
    dlg = document.createElement("dialog");
    dlg.className = "sv-dialog";
    dlg.setAttribute("aria-labelledby", "svTitle");
    dlg.innerHTML = '<p class="sv-kicker">Start with a view</p><h2 id="svTitle">What do you want to watch?</h2><ul class="sv-list">' +
      VIEWS.map(function (v) { return '<li><a href="' + v[2] + '" data-sv="' + esc(v[0]) + '"><b>' + esc(v[0]) + '</b><span>' + esc(v[1]) + '</span></a></li>'; }).join("") +
      '</ul><p class="sv-kicker">Saved views</p><div id="svSaved"></div><p class="sv-kicker">Quick country brief</p><div class="sv-chips">' +
      CHIPS.map(function (c) { return '<a href="#scorecards/' + c[1] + '" data-sv="' + esc(c[0]) + '">' + esc(c[0]) + '</a>'; }).join("") +
      '</div><div class="sv-foot"><button type="button" class="btn sm" id="svArrange" title="Reorder, resize, add or remove the Today desk panels">Arrange panels</button><button type="button" class="btn sm" id="svKeep">Keep default view</button></div>';
    document.body.appendChild(dlg);
    var refresh = function () { dlg.querySelector("#svSaved").innerHTML = savedHtml(); };
    dlg.refreshSaved = refresh; refresh();
    dlg.addEventListener("submit", function (e) {
      if (e.target.id !== "svSaveForm") return;
      e.preventDefault();
      var name = dlg.querySelector("#svName").value.trim() || document.title.replace(/^\(\d+\)\s*/, "").replace(/\s*[·|\-–].*$/, "") || "Saved view";
      var list = saved().filter(function (v) { return v.hash !== location.hash; });
      list.unshift({name: name.slice(0, 40), hash: location.hash || "#overview"});
      putSaved(list); refresh();
    });
    dlg.addEventListener("click", function (e) {
      var d = e.target.closest("[data-del]"); if (!d) return;
      var list = saved(); list.splice(Number(d.dataset.del), 1); putSaved(list); refresh();
    });
    dlg.addEventListener("click", function (e) {
      if (e.target.closest("#svArrange")) {
        set("default"); dlg.close(); location.hash = "overview";
        setTimeout(function () {
          var d = document.getElementById("todayDesk"), b = document.getElementById("layoutBtn");
          if (d) { d.open = true; d.querySelector('[aria-controls="myPanels"]').click(); }
          if (b) { b.scrollIntoView({block: "center"}); if (b.getAttribute("aria-expanded") !== "true") b.click(); }
        }, 150);
        return;
      }
      if (e.target === dlg || e.target.closest("#svKeep")) { set("default"); dlg.close(); return; }
      var a = e.target.closest("[data-sv]");
      if (a) { if (a.dataset.sv !== "saved") set(a.getAttribute("href")); dlg.close(); }
    });
    return dlg;
  }
  function open() { var d = build(); if (d.refreshSaved) d.refreshSaved(); if (!d.open) d.showModal(); }
  function addButton() {
    var host = document.querySelector(".terminal-actions");
    if (!host || document.getElementById("openViews")) return;
    var b = document.createElement("button");
    b.type = "button"; b.className = "btn sm"; b.id = "openViews"; b.textContent = "Views";
    b.title = "Start with a view"; b.addEventListener("click", open);
    host.insertBefore(b, host.firstChild);
  }
  /* Focus mode: Today shows only the map and the Gulf briefing. Stored in the browser; Esc or the button turns it off. */
  var FOCUS = "menaFocus.v1";
  function setFocus(on) {
    document.documentElement.toggleAttribute("data-focus", on);
    try { localStorage.setItem(FOCUS, on ? "1" : "0"); } catch (e) {}
    var b = document.getElementById("toggleFocus");
    if (b) { b.setAttribute("aria-pressed", String(on)); b.textContent = on ? "Exit focus" : "Focus"; }
  }
  function addFocus() {
    var host = document.querySelector(".today-cta");
    if (!host || document.getElementById("toggleFocus")) return;
    var b = document.createElement("button");
    b.type = "button"; b.className = "btn sm"; b.id = "toggleFocus"; b.textContent = "Focus";
    b.setAttribute("aria-pressed", "false"); b.title = "Show only the map and the Gulf briefing on Today";
    b.addEventListener("click", function () { setFocus(!document.documentElement.hasAttribute("data-focus")); });
    host.insertBefore(b, host.firstChild);
    document.addEventListener("keydown", function (e) {
      if (e.key === "Escape" && document.documentElement.hasAttribute("data-focus") && !document.querySelector("dialog[open]")) setFocus(false);
    });
    var on = false; try { on = localStorage.getItem(FOCUS) === "1"; } catch (e) {}
    setFocus(on);
  }
  window.MenaStartView = {open: open};
  function init() {
    addButton();
    addFocus();
    var h = location.hash.slice(1);
    if (!navigator.webdriver && !get() && (!h || h === "overview") && innerWidth > 700) setTimeout(open, 1200);
  }
  document.readyState === "loading" ? document.addEventListener("DOMContentLoaded", init) : init();
})();
