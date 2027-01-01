/* global window, location, sessionStorage, navigator, fetch */
// Runs before the page's own scripts (scripts/boot-guard-plugin.mjs puts it first in every
// page). On a weak signal one script can be lost, and the page would stay blank. While the
// "Opening Handcuff…" text is still on screen (the app replaces it when it starts), a
// script that fails to load reloads the page: after 3 seconds or when the phone is back
// online, at most twice in a minute, keeping the address (and its #part). After that the text
// and its Reload link stay. Before every reload, the page's own scripts are asked for again
// past the browser's cache: Safari's engine otherwise keeps a half-loaded one for good.
(function () {
  var KEY = "otc-boot-reloads";
  var MINUTE = 60000;
  var WAIT = 3000;
  var MOST = 2;
  // A piece the entry script is fetching (data-pending): the load event doesn't wait for it,
  // so a slow download gets this long before it is taken for lost. A failed fetch says so at
  // once (the "otc-boot-lost" event).
  var PENDING_WAIT = 60000;
  var LIMIT = 8000;
  var failed = false;
  var reloading = false;
  // A second tap reloads plainly: the reload that is being prepared then leaves it alone.
  var hurried = false;

  function pending() {
    return document.querySelector("#app > [data-boot][data-pending]") !== null;
  }

  function waiting() {
    // Still the only thing in the app's place: an app that started and left it (hidden by
    // the page's style) is a running app, which must never be reloaded.
    return document.querySelector("#app > [data-boot]:only-child") !== null;
  }

  /** Counts this reload; false when two were already made this minute (or can't be counted). */
  function allowed() {
    var now = Date.now();
    try {
      var made = JSON.parse(sessionStorage.getItem(KEY) || "[]").filter(function (at) {
        return now - at < MINUTE;
      });
      if (made.length >= MOST) return false;
      made.push(now);
      sessionStorage.setItem(KEY, JSON.stringify(made));
    } catch {
      return false;
    }
    return true;
  }

  /** Asks the network for every script of this page again, then calls `go`. After 8
   * seconds, or on any failure, `go` is called all the same, and never twice. */
  function fresh(go) {
    var done = false;
    var once = function () {
      if (done) return;
      done = true;
      go();
    };
    try {
      var found = document.querySelectorAll('script[src], link[rel="modulepreload"]');
      var asked = Array.prototype.map.call(found, function (tag) {
        return fetch(tag.src || tag.href, { cache: "reload" }).then(function (answer) {
          return answer.arrayBuffer();
        });
      });
      setTimeout(once, LIMIT);
      Promise.all(asked).then(once, once);
    } catch {
      once(); // no `fetch` here: a plain reload
    }
  }

  function lost() {
    if (failed || !waiting()) return;
    failed = true;
    var gone = false;
    var reload = function () {
      // The app may have started meanwhile (a script asked for again): never reload that.
      if (gone || !waiting()) return;
      gone = true;
      // Counted when it happens: a reload that waited for the signal is not one made.
      if (reloading || !allowed()) return;
      reloading = true;
      fresh(function () {
        if (waiting() && !hurried) location.reload();
      });
    };
    window.addEventListener("online", reload);
    // Offline, a reload would swap our words for the browser's error page: wait for `online`.
    setTimeout(function () {
      if (navigator.onLine !== false) reload();
    }, WAIT);
  }

  window.addEventListener(
    "error",
    function (event) {
      var target = event.target;
      // A script or preload that didn't load, or a script that arrived cut off.
      if (target === window || target === null) return lost();
      var tag = target.tagName;
      if (tag === "SCRIPT" || (tag === "LINK" && target.rel === "modulepreload")) lost();
    },
    true,
  );

  window.addEventListener("otc-boot-lost", lost);

  document.addEventListener("click", function (event) {
    var target = event.target;
    var link = target && target.closest ? target.closest("[data-boot-reload]") : null;
    if (link === null) return;
    event.preventDefault();
    if (reloading) {
      hurried = true;
      location.reload();
      return;
    }
    reloading = true;
    // Asking for the scripts can take 8 seconds on a weak signal: say the tap was heard.
    link.textContent = "Reloading…";
    fresh(function () {
      if (!hurried) location.reload();
    });
  });

  // The front page's box and buttons are drawn before any code listens to them: what is
  // pressed is marked, and the page does it once it is here (front/early.ts).
  function mark(event) {
    var target = event.target;
    var part = target && target.closest ? target.closest("[data-boot] :is(button,input)") : null;
    if (
      part !== null &&
      (event.type === "click" ? part.tagName === "BUTTON" : event.key === "Enter")
    )
      part.setAttribute("data-pressed", "");
  }
  document.addEventListener("click", mark);
  document.addEventListener("keydown", mark);

  // Opened from the home screen (or a worker is already in place): app-mode.js, beside this
  // file, after the page has drawn. A browser tab without either loads nothing more.
  var me = document.currentScript;
  function appMode() {
    var workers = navigator.serviceWorker;
    if (!workers || !me) return;
    var standalone =
      navigator.standalone === true ||
      (window.matchMedia && window.matchMedia("(display-mode: standalone)").matches);
    if (!standalone && !workers.controller) return;
    var script = document.createElement("script");
    script.src = new URL("app-mode.js", me.src).href;
    document.head.appendChild(script);
  }
  if (document.readyState === "complete") appMode();
  else window.addEventListener("load", appMode);

  // This script is loaded `async`, so it can arrive after a script has already failed (the
  // errors were missed) or after the page finished: the text still on screen then means the
  // app never started.
  var judge = function () {
    if (pending()) setTimeout(lost, PENDING_WAIT);
    else lost();
  };
  if (document.readyState === "complete") judge();
  else window.addEventListener("load", judge);
})();
