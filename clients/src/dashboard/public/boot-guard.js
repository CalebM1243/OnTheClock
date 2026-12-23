/* global window, location, sessionStorage */
// Runs before the page's own scripts (scripts/boot-guard-plugin.mjs puts it first in every
// page). On a weak signal one script can be lost, and the page would stay blank. While the
// "Opening OnTheClock…" text is still on screen (the app replaces it when it starts), a
// script that fails to load reloads the page: after 3 seconds or when the phone is back
// online, at most twice in a minute, keeping the address (and its #part). After that the text
// and its Reload link stay. No service worker, no cache: a reload asks the network again.
(function () {
  var KEY = "otc-boot-reloads";
  var MINUTE = 60000;
  var WAIT = 3000;
  var MOST = 2;
  var failed = false;

  function waiting() {
    return document.querySelector("[data-boot]") !== null;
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

  function lost() {
    if (failed || !waiting()) return;
    failed = true;
    if (!allowed()) return;
    var gone = false;
    var reload = function () {
      if (gone) return;
      gone = true;
      location.reload();
    };
    window.addEventListener("online", reload);
    setTimeout(reload, WAIT);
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

  document.addEventListener("click", function (event) {
    var target = event.target;
    var link = target && target.closest ? target.closest("[data-boot-reload]") : null;
    if (link === null) return;
    event.preventDefault();
    location.reload();
  });
})();
