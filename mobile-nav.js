/* Mobile quick-navigation bar (Today / Map / Search / Ask AI / Alerts / More), after worldmonitor.app's phone layout.
   Phones only; the top navigation stays, so no route depends on this bar. */
(function () {
  "use strict";
  var ITEMS = [
    ["Today", "#overview", "overview", "◉"],
    ["Map", "#map", "map", "◎"],
    ["Search", "", "search", "⌕"],
    ["Ask AI", "#ask", "ask", "✦"],
    ["Alerts", "#alerts", "alerts", "△"],
    ["More", "", "more", "⋯"]
  ];
  function build() {
    if (document.getElementById("mobileNav")) return;
    var nav = document.createElement("nav");
    nav.id = "mobileNav"; nav.className = "mobile-nav"; nav.setAttribute("aria-label", "Quick navigation");
    nav.innerHTML = ITEMS.map(function (i) {
      return i[1]
        ? '<a href="' + i[1] + '" data-mn="' + i[2] + '"><span aria-hidden="true">' + i[3] + "</span>" + i[0] + "</a>"
        : '<button type="button" data-mn="' + i[2] + '"><span aria-hidden="true">' + i[3] + "</span>" + i[0] + "</button>";
    }).join("");
    document.body.appendChild(nav);
    nav.addEventListener("click", function (e) {
      var b = e.target.closest("button[data-mn]"); if (!b) return;
      if (b.dataset.mn === "search") { var s = document.getElementById("openCmd"); if (s) s.click(); }
      else {
        var m = document.getElementById("deskMenu"); if (!m) return;
        m.open = !m.open; if (m.open) m.scrollIntoView({block: "start"});
      }
    });
    sync();
  }
  function sync() {
    var h = location.hash.slice(1).split("/")[0] || "overview";
    document.querySelectorAll("#mobileNav [data-mn]").forEach(function (el) {
      var on = el.dataset.mn === h; el.classList.toggle("on", on);
      if (el.tagName === "A") { on ? el.setAttribute("aria-current", "page") : el.removeAttribute("aria-current"); }
    });
  }
  window.addEventListener("hashchange", sync);
  document.readyState === "loading" ? document.addEventListener("DOMContentLoaded", build) : build();
})();
