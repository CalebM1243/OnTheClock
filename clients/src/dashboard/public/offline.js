/* global window, location, localStorage, sessionStorage, fetch, DOMParser, AbortController, setInterval */
// For offline.html, the screen sw.js shows when a page can't be fetched (#1190). Puts on
// the saved light or dark choice, and reloads when the phone is back online, when the app
// comes to the front, or on "Try again": at most once every 10 seconds by itself, and the
// address with its #part is kept. A phone that was online all along (a deploy, a server that
// was away) gets no such event, so while it shows, the screen also asks every 15 seconds
// whether the page is there again. Before the reload, the page asked for and its scripts are
// fetched past the browser's cache: Safari's engine can keep a half-loaded script (#1219).
(function () {
  var KEY = "otc-offline-reload";
  var APART = 10000;
  var LIMIT = 8000;
  var ASK = 15000;
  var busy = false;

  try {
    var choice = localStorage.getItem("ontheclock.theme.v1");
    if (choice === "light" || choice === "dark") {
      document.documentElement.setAttribute("data-theme", choice);
    }
  } catch {
    // Storage refused: the device's own choice stands.
  }

  /** A cheat sheet kept on this phone (#1985) gets its own button, with when it was made. */
  function offerSheet() {
    if (!window.caches) return;
    window.caches
      .open("otc-sheet-v1")
      .then(function (cache) {
        return cache.match("/app/kept-sheet.html");
      })
      .then(function (kept) {
        if (!kept) return;
        var made = new Date(kept.headers.get("x-otc-made") || "");
        if (!Number.isNaN(made.getTime())) {
          document.querySelector("[data-sheet-made]").textContent =
            "made " +
            made.toLocaleString("en-US", {
              month: "short",
              day: "numeric",
              hour: "numeric",
              minute: "2-digit",
            });
        }
        document.querySelector("[data-sheet]").hidden = false;
      })
      .catch(function () {});
  }
  window.addEventListener("load", offerSheet);

  function get(url) {
    return fetch(url, { cache: "reload", credentials: "same-origin" });
  }

  /** The page's scripts, asked for again. */
  function scripts(html) {
    var page = new DOMParser().parseFromString(html, "text/html");
    var found = page.querySelectorAll('script[src], link[rel="modulepreload"]');
    return Promise.all(
      Array.prototype.map.call(found, function (tag) {
        var ref = tag.getAttribute("src") || tag.getAttribute("href");
        return get(new URL(ref, location.href).href).then(function (answer) {
          return answer.arrayBuffer();
        });
      }),
    );
  }

  function reload() {
    if (busy) return;
    busy = true;
    var done = false;
    var go = function () {
      if (done) return;
      done = true;
      location.reload();
    };
    try {
      setTimeout(go, LIMIT);
      get(location.href)
        .then(function (answer) {
          return answer.text();
        })
        .then(scripts)
        .then(go, go);
    } catch {
      go();
    }
  }

  /** A reload nobody asked for: not within 10 seconds of the last one. */
  function retry() {
    try {
      var now = Date.now();
      if (now - Number(sessionStorage.getItem(KEY) || 0) < APART) return;
      sessionStorage.setItem(KEY, String(now));
    } catch {
      return; // Without a memory of the last one, a loop could not be ruled out.
    }
    reload();
  }

  /** Is the page there again? Only a real answer reloads; anything else is asked again later. */
  function ask() {
    if (busy || document.visibilityState !== "visible") return;
    var stop = new AbortController();
    var timer = setTimeout(function () {
      stop.abort();
    }, LIMIT);
    fetch(location.href, { cache: "no-store", credentials: "same-origin", signal: stop.signal })
      .then(
        function (answer) {
          if (answer.ok) retry();
        },
        function () {},
      )
      .then(function () {
        clearTimeout(timer);
      });
  }
  setInterval(ask, ASK);

  // The title in the app's headline font. Asked for only once the screen is up: in the
  // stylesheet it would hold the page back for as long as a silent server takes. The
  // browser keeps the file for a year, so it is usually there with no network; where it
  // is not, the body font stands in.
  window.addEventListener("load", function () {
    if (!window.FontFace) return;
    var face = new window.FontFace(
      "Barlow Condensed",
      'url(/app/fonts/barlow-condensed-700-v1.woff2) format("woff2")',
      { weight: "700" },
    );
    face.load().then(
      function (loaded) {
        document.fonts.add(loaded);
      },
      function () {},
    );
  });

  window.addEventListener("online", retry);
  document.addEventListener("visibilitychange", function () {
    if (document.visibilityState === "visible") retry();
  });
  document.addEventListener("click", function (event) {
    var target = event.target;
    var link = target && target.closest ? target.closest("[data-retry]") : null;
    if (link === null) return;
    event.preventDefault();
    // A silent server can take 20 seconds to give up on, so the tap is answered at once.
    link.textContent = "Trying…";
    reload();
  });
})();
