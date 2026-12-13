/* "Start with a view": first-visit chooser (idea borrowed from worldmonitor.app). Remembered in localStorage; reopen with the Views button. */
(function () {
  "use strict";
  var KEY = "menaStartView.v1";
  var VIEWS = [
    ["Today's developments", "What changed in the last 24 hours, the map and the Gulf in 60 seconds.", "#overview"],
    ["Breaking news", "Live wire from publishers across the region, graded and de-duplicated.", "#wires"],
    ["Crisis & security", "Conflict, maritime incidents and military layers on the live map.", "#map/24h/conflict"],
    ["Markets & macro", "Brent, LNG, FX, Gulf equities and the calendar.", "#markets"],
    ["Track a country", "Six-dimension risk scorecards for 20 economies.", "#scorecards"]
  ];
  var CHIPS = [["Iran", "IR"], ["Saudi Arabia", "SA"], ["UAE", "AE"], ["Israel", "IL"], ["Egypt", "EG"], ["Yemen", "YE"], ["Iraq", "IQ"]];
  var esc = function (s) { return String(s).replace(/[&<>"']/g, function (c) { return {"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]; }); };
  var get = function () { try { return localStorage.getItem(KEY); } catch (e) { return "x"; } };
  var set = function (v) { try { localStorage.setItem(KEY, v); } catch (e) {} };
  var dlg;
  function build() {
    if (dlg) return dlg;
    dlg = document.createElement("dialog");
    dlg.className = "sv-dialog";
    dlg.setAttribute("aria-labelledby", "svTitle");
    dlg.innerHTML = '<p class="sv-kicker">Start with a view</p><h2 id="svTitle">What do you want to watch?</h2><ul class="sv-list">' +
      VIEWS.map(function (v) { return '<li><a href="' + v[2] + '" data-sv="' + esc(v[0]) + '"><b>' + esc(v[0]) + '</b><span>' + esc(v[1]) + '</span></a></li>'; }).join("") +
      '</ul><p class="sv-kicker">Quick country brief</p><div class="sv-chips">' +
      CHIPS.map(function (c) { return '<a href="#scorecards/' + c[1] + '" data-sv="' + esc(c[0]) + '">' + esc(c[0]) + '</a>'; }).join("") +
      '</div><div class="sv-foot"><button type="button" class="btn sm" id="svArrange" title="Reorder, resize, add or remove the Today desk panels">Arrange panels</button><button type="button" class="btn sm" id="svKeep">Keep default view</button></div>';
    document.body.appendChild(dlg);
    dlg.addEventListener("click", function (e) {
      if (e.target.closest("#svArrange")) {
        set("default"); dlg.close(); location.hash = "overview";
        setTimeout(function () {
          var d = document.getElementById("todayDesk"), b = document.getElementById("layoutBtn");
          if (d) d.open = true;
          if (b) { b.scrollIntoView({block: "center"}); if (b.getAttribute("aria-expanded") !== "true") b.click(); }
        }, 150);
        return;
      }
      if (e.target === dlg || e.target.closest("#svKeep")) { set("default"); dlg.close(); return; }
      var a = e.target.closest("[data-sv]");
      if (a) { set(a.getAttribute("href")); dlg.close(); }
    });
    return dlg;
  }
  function open() { var d = build(); if (!d.open) d.showModal(); }
  function addButton() {
    var host = document.querySelector(".terminal-actions");
    if (!host || document.getElementById("openViews")) return;
    var b = document.createElement("button");
    b.type = "button"; b.className = "btn sm"; b.id = "openViews"; b.textContent = "Views";
    b.title = "Start with a view"; b.addEventListener("click", open);
    host.insertBefore(b, host.firstChild);
  }
  window.MenaStartView = {open: open};
  function init() {
    addButton();
    var h = location.hash.slice(1);
    if (!navigator.webdriver && !get() && (!h || h === "overview") && innerWidth > 700) setTimeout(open, 1200);
  }
  document.readyState === "loading" ? document.addEventListener("DOMContentLoaded", init) : init();
})();
