/* global window, navigator */
// Loaded by boot-guard.js when the app is opened from the home screen (or a worker already
// looks after it). Registers the service worker (sw.js), so that with no signal the app
// shows its own screen instead of the browser's error. It sits beside sw.js.
(function () {
  var workers = navigator.serviceWorker;
  var me = document.currentScript;
  if (!workers || !me) return;
  var standalone =
    navigator.standalone === true || window.matchMedia("(display-mode: standalone)").matches;
  if (!standalone) return; // In a browser tab the worker comes only with phone alerts.
  workers
    .register(new URL("sw.js", me.src).href, { scope: new URL(".", me.src).href })
    .catch(function () {
      // Refused (a private window): the app works without it.
    });
})();
