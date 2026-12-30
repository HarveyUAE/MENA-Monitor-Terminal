/* Arrange panels: the reader's own order of the panels under the first screen of Today, and which of them show. The order itself is
   set by the short script beside those panels in index.html (window.MenaToday), before they are drawn. Kept in this browser only. */
(function () {
  "use strict";
  var T = window.MenaToday; if (!T) return;
  var NAMES = {deck: "Strait panels", prices: "Market prices", changes: "What changed", next: "Coming up",
    elsewhere: "Elsewhere in the region", sanctions: "New sanctions listings", brief: "Daily brief", watch: "Situations you follow"};
  var foot = document.getElementById("todayArrange"), dlg, undo = [], regret = false, from, seen;
  var HOLDS = {deck: "Getting through, who it reaches, ports, costs"};   // a name that no heading on the page carries says what it holds
  var words = function (names) { return names.length < 2 ? names.join("") : names.slice(0, -1).join(", ") + " and " + names[names.length - 1]; };
  var now = function () { return T.get() || {order: T.IDS.slice(), hidden: [], wide: T.WIDE.slice(), fresh: []}; };

  /* A hidden panel still speaks when it holds a breached rule or a level that rose in the last day. */
  var told = "", esc = function (v) { return String(v).replace(/[&<>"]/g, function (c) { return {"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"}[c]; }); };
  function urgent() {
    var own = T.get(), shown = T.visiting(), all = own && window.MenaTodayMore && window.MenaTodayMore.notices ? window.MenaTodayMore.notices() : [];
    return JSON.stringify(all.filter(function (n) { return own.hidden.indexOf(n.panel) >= 0 && n.panel !== shown; }));
  }
  /* The line under the panels says what is hidden, so that nobody takes an arranged page for the whole of it. It prints with the page. */
  function line() {
    if (!foot) return;
    var own = T.get(), shown = T.visiting(), hidden = own ? own.order.filter(function (id) { return id !== shown && own.hidden.indexOf(id) >= 0; }) : [];
    told = urgent();
    foot.innerHTML = JSON.parse(told).map(function (n) { return '<a href="' + esc(n.href) + '">' + esc(n.text) + "</a>"; }).join("") + "<span></span>" + (regret && undo.length ? '<button type="button" data-arrange="undo">Undo</button>' : "") + (own && own.hidden.length ? '<button type="button" data-arrange="all">Show all</button>' : own ? '<button type="button" data-arrange="reset">Reset</button>' : "") + '<button type="button" data-arrange="open" aria-haspopup="dialog">Arrange panels</button>';
    var text = (hidden.length ? "Hidden by you: " + words(hidden.map(function (id) { return NAMES[id]; })) + "." : "") + (shown ? (hidden.length ? " Also hidden" : "Hidden by you") + ", but shown for this visit because a link led here: " + NAMES[shown] + "." : "");
    foot.querySelector("span").textContent = text;
  }
  function save(next, said, keep, atFoot) {
    regret = !!atFoot;   // a slip on one of the links under the panels is taken back right there
    if (!keep) { undo.push(T.get()); if (undo.length > 30) undo.shift(); }
    var kept = T.set(next); seen = JSON.stringify(T.get()); line();
    if (dlg) { list(); tell(said + (kept ? "" : " This browser does not keep it for your next visit.")); }
  }
  function tell(text) { dlg.querySelector("[role=status]").textContent = text; }

  function list() {
    var state = now(), at = document.activeElement, row = at && at.closest && at.closest("[data-id]"), key = row && dlg.contains(row) && [row.dataset.id, at.dataset.do];
    dlg.querySelector("ol").innerHTML = state.order.map(function (id, i) {
      var name = NAMES[id], off = state.hidden.indexOf(id) >= 0, fresh = state.fresh.indexOf(id) >= 0;
      return '<li data-id="' + id + '"' + (off ? ' class="is-off"' : "") + '><span>' + name + (HOLDS[id] ? "<small>" + HOLDS[id] + "</small>" : "") + (off ? "<small>Hidden</small>" : id === "watch" && document.getElementById("todayWatchCard").hidden ? "<small>Shows once you follow one</small>" : fresh ? "<small>New</small>" : "") + "</span>" +
        '<button type="button" data-do="up" aria-label="Move ' + name + ' up"' + (i ? "" : ' aria-disabled="true"') + '>\u2191</button><button type="button" data-do="down" aria-label="Move ' + name + ' down"' + (i < state.order.length - 1 ? "" : ' aria-disabled="true"') + '>\u2193</button>' +
        (id === "deck" ? '<span class="arr-w"></span>' : '<button type="button" class="arr-w" data-do="width" aria-label="Make ' + name + (state.wide.indexOf(id) >= 0 ? ' half width">Half width' : ' full width">Full width') + '</button>') +
        '<button type="button" data-do="show" aria-label="' + (off ? "Show " : "Hide ") + name + '">' + (off ? "Show" : "Hide") + "</button></li>";
    }).join("");
    dlg.querySelector("[data-do=undo]").disabled = !undo.length; dlg.querySelector("[data-do=reset]").disabled = !T.get();
    if (key) { var back = dlg.querySelector('[data-id="' + key[0] + '"] [data-do="' + key[1] + '"]'); if (back) back.focus(); }
  }
  function act(e) {
    if (e.target === dlg) { dlg.close(); return; }
    var b = e.target.closest("[data-do]"); if (!b || b.getAttribute("aria-disabled") === "true") return;
    var what = b.dataset.do, state = now(), order = state.order.slice(), hidden = state.hidden.slice(), wide = state.wide.slice();
    if (what === "done") { dlg.close(); return; }
    if (what === "undo") { if (undo.length) { save(undo.pop(), "Last change undone.", true); if (!undo.length) dlg.querySelector("[data-do=done]").focus(); } return; }
    if (what === "reset") { save(null, "Back to the usual order and widths, with every panel showing."); dlg.querySelector("[data-do=done]").focus(); return; }
    var id = b.closest("[data-id]").dataset.id, i = order.indexOf(id), name = NAMES[id];
    if (what === "show") {
      var off = hidden.indexOf(id); if (off < 0) hidden.push(id); else hidden.splice(off, 1);
      save({order: order, hidden: hidden, wide: wide}, name + (off < 0 ? " hidden." : " shown."));
    } else if (what === "width") {
      var at = wide.indexOf(id); if (at < 0) wide.push(id); else wide.splice(at, 1);
      save({order: order, hidden: hidden, wide: wide}, name + (at < 0 ? " takes the full width." : " takes half the width. A half panel with no neighbor still fills its row."));
    } else {
      var to = i + (what === "up" ? -1 : 1); order.splice(i, 1); order.splice(to, 0, id);
      save({order: order, hidden: hidden, wide: wide}, name + " is now " + (to + 1) + " of " + order.length + ".");
    }
  }
  function open() {
    if (!dlg) {
      dlg = document.createElement("dialog"); dlg.className = "desk-dialog arrange"; dlg.setAttribute("aria-labelledby", "arrangeTitle");
      dlg.innerHTML = '<div class="overlay-head"><h2 id="arrangeTitle">Arrange panels</h2><button type="button" class="btn sm" data-do="done">Done</button></div>' +
        '<div class="overlay-body"><p>The headline, the map, the risk levels, the main developments and What could happen next stay first. Everything under them is yours to order<span class="arr-w">, size</span> or hide. Kept in this browser only.</p><ol></ol>' +
        '<div class="arrange-foot"><p role="status"></p><button type="button" class="btn sm" data-do="undo">Undo</button><button type="button" class="btn sm" data-do="reset">Reset</button></div></div>';
      document.body.appendChild(dlg); dlg.addEventListener("click", act);
      // Back to where the reader opened it: the link under the panels, which is drawn anew after a change, or the button at the top.
      dlg.addEventListener("close", function () { var b = from && from.isConnected ? from : foot && foot.querySelector("[data-arrange=open]"); if (b && b.getClientRects().length) b.focus(); });
    }
    from = document.activeElement; regret = false; list(); tell(""); if (!dlg.open) dlg.showModal();
  }
  var heard = document.createElement("span"); heard.className = "sr-only"; heard.setAttribute("role", "status"); if (foot) foot.after(heard);   // the links are drawn anew on each press
  if (foot) foot.addEventListener("click", function (e) {
    var b = e.target.closest("[data-arrange]"), what = b && b.dataset.arrange, own = T.get(); if (!what) return;
    if (what === "open") { open(); return; }
    if (what === "undo") save(undo.pop(), "", true); else save(what === "all" ? {order: own.order, hidden: [], wide: own.wide} : null, "", false, true);
    foot.querySelector("[data-arrange=open]").focus();
    heard.textContent = what === "undo" ? "Last change undone." : what === "all" ? "Every panel shows." : "Back to the usual order.";
  });
  // Another page, or another tab: what was undone here no longer fits a layout that changed there.
  document.addEventListener("mena:today-arranged", function () { var is = JSON.stringify(T.get()); if (is !== seen) undo = []; seen = is; regret = false; line(); });
  T.line = function () { if (urgent() !== told) line(); };   // called at each redraw of the page; nothing new leaves the keyboard where it is
  T.open = open; seen = JSON.stringify(T.get()); line();
})();
