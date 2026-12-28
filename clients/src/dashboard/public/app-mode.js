/* global window, navigator, location, caches, Response */
// Loaded by boot-guard.js when the app is opened from the home screen, or when the service
// worker (sw.js) already looks after the page. From the home screen it registers the worker
// (so that with no signal the app shows its own screen), and the League page notes that the
// app is installed. It tells the worker which windows are the app, so a tapped alert opens
// there, and, when the app comes to the front, puts the number of jobs waiting on the icon
// and has the worker clear old alerts. It sits
// beside sw.js.
(function () {
  var workers = navigator.serviceWorker;
  var me = document.currentScript;
  if (!workers || !me) return;
  var standalone =
    navigator.standalone === true || window.matchMedia("(display-mode: standalone)").matches;
  var root = new URL(".", me.src).href;
  var quiet = function () {
    // Refused (a private window, no storage): the app works without it.
  };

  workers.addEventListener("message", function (event) {
    var data = event.data;
    if (!data || data.type !== "ontheclock-mode" || !event.ports[0]) return;
    event.ports[0].postMessage(standalone ? "standalone" : "browser");
  });
  workers.startMessages();

  // The jobs still waiting, as the pages left them (site/app-badge.ts).
  function waiting() {
    var count = 0;
    try {
      var kept = JSON.parse(window.localStorage.getItem("ontheclock.badge.v1") || "{}");
      if (kept.off) return 0;
      Object.keys(kept.leagues || {}).forEach(function (key) {
        var league = kept.leagues[key];
        league.dues.forEach(function (due) {
          if (due === null || due <= league.at || due > Date.now()) count += 1;
        });
      });
    } catch {
      return 0; // blocked or damaged
    }
    return count;
  }

  function front() {
    if (document.visibilityState !== "visible") return;
    var count = waiting();
    if (count && navigator.setAppBadge) navigator.setAppBadge(count).catch(quiet);
    else if (navigator.clearAppBadge) navigator.clearAppBadge().catch(quiet);
    // Alerts whose time has passed come down (sw.js).
    if (workers.controller) workers.controller.postMessage({ type: "ontheclock-tidy" });
  }
  document.addEventListener("visibilitychange", front);
  front();

  if (!standalone) return; // In a browser tab the worker comes only with phone alerts.
  workers.register(new URL("sw.js", me.src).href, { scope: root }).catch(quiet);
  if (location.href.indexOf(new URL("league/", root).href) === 0 && window.caches) {
    caches
      .open("otc-installed")
      .then(function (cache) {
        return cache.put(new URL("installed", root).href, new Response("installed"));
      })
      .catch(quiet);
  }
})();
