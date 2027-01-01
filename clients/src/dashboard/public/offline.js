/* global window, location, localStorage, sessionStorage, fetch, DOMParser, AbortController, setInterval */
// For offline.html, the screen sw.js shows when a page can't be fetched (#1190). Puts on
// the saved light or dark choice, and reloads when the phone is back online, when the app
// comes to the front, or on "Try again": at most once every 10 seconds by itself, and the
// address with its #part is kept. A phone that was online all along (a deploy, a server that
// was away) gets no such event, so while it shows, the screen also asks every 15 seconds
// whether the page is there again. Before the reload, the page asked for and its scripts are
// fetched past the browser's cache: Safari's engine can keep a half-loaded script (#1219).
// It also lists the lineup the League pages last read (#2981), from this device's own
// storage: nothing is added to the worker's cache, and nothing is asked of the network.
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

  // The lineup as it was last set (#2981), from the League pages' kept answers
  // (league/last-answer.ts). The team only: no swaps, points or chances, which would be old
  // advice. Anything that isn't what the app wrote draws nothing.
  var WEEK = 7 * 24 * 60 * 60 * 1000;
  var A_TUESDAY = Date.UTC(2026, 0, 6, 8); // as league/stale-lineup.ts: the week of games
  var MOST = 3;
  var SHORT = { SUPER_FLEX: "SFLX", WRRB_FLEX: "W/R", REC_FLEX: "W/T", IDP_FLEX: "IDP" };

  function stored(key) {
    try {
      return JSON.parse(localStorage.getItem(key) || "null");
    } catch {
      return null;
    }
  }

  function object(value) {
    return typeof value === "object" && value !== null && !Array.isArray(value);
  }

  function text(value) {
    return typeof value === "string" ? value.trim().slice(0, 100) : "";
  }

  /** The short mark of an access key, as seenMark (league/choice.ts). */
  function markOf(token) {
    var hash = 5381;
    for (var i = 0; i < token.length; i += 1) hash = ((hash * 33) ^ token.charCodeAt(i)) >>> 0;
    return hash.toString(36);
  }

  /** Whose answers may be shown: this phone's access key, else the Google account the server
   * last said is signed in here. Null for nobody, or a sign-in that ran out. */
  function whose() {
    var saved = (stored("ontheclock.dashboard.v1") || {}).token;
    if (typeof saved === "string" && saved !== "") return markOf(saved);
    try {
      if (localStorage.getItem("ontheclock.front.signedin.v1") !== "1") return null;
      return localStorage.getItem("ontheclock.account.mark.v1") || null;
    } catch {
      return null;
    }
  }

  function weekOf(at) {
    return Math.floor((at - A_TUESDAY) / WEEK);
  }

  /** A kept Lineup answer of this person's, from this week of games. */
  function current(entry, who, username, now) {
    if (!object(entry) || entry.what !== "lineup" || entry.who !== who) return false;
    if (entry.platform !== "espn" && (entry.platform !== "sleeper" || entry.username !== username))
      return false;
    var age = now - entry.savedAt;
    return (
      typeof entry.savedAt === "number" &&
      age >= 0 &&
      age <= WEEK &&
      weekOf(entry.savedAt) === weekOf(now)
    );
  }

  function seatOk(seat) {
    if (!object(seat) || text(seat.slot) === "") return false;
    return seat.player === null || (object(seat.player) && text(seat.player.name) !== "");
  }

  /** The starters as set; null where the answer doesn't say who they are. */
  function starters(body) {
    if (!object(body) || typeof body.week !== "number") return null;
    if (body.startersKnown !== true || body.bestBall === true || body.knockedOut) return null;
    // The server leaves setSeats out when the set lineup holds the same players as best.
    var seats = Array.isArray(body.setSeats) && body.setSeats.length ? body.setSeats : body.best;
    return Array.isArray(seats) && seats.length && seats.every(seatOk) ? seats : null;
  }

  function leagueName(entry) {
    var chosen = stored("ontheclock.league.v1");
    var espn = stored("ontheclock.league.espn.names.v1");
    if (text(entry.name) !== "") return text(entry.name);
    if (entry.platform === "sleeper")
      return object(chosen) && chosen.leagueId === entry.league ? text(chosen.name) : "";
    var found = Array.isArray(espn)
      ? espn.filter(function (one) {
          return object(one) && one.id === entry.league;
        })[0]
      : null;
    return found ? text(found.name) : "";
  }

  /** "at 11:20 AM", with the day when it isn't today. */
  function asItWas(at, now) {
    var then = new Date(at);
    var time = then.toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" });
    if (then.toDateString() === new Date(now).toDateString()) return "at " + time;
    return then.toLocaleDateString("en-US", { weekday: "long" }) + " at " + time;
  }

  function add(parent, tag, words, name) {
    var made = document.createElement(tag);
    if (words) made.textContent = words; // never HTML: other people type these names
    if (name) made.className = name;
    parent.appendChild(made);
    return made;
  }

  function row(list, slot, player, when) {
    var item = add(list, "li");
    add(item, "b", slot);
    var who = add(item, "span", player ? text(player.name) : "Empty");
    if (!player) return;
    var club = [text(player.position), text(player.team)].filter(Boolean).join(" · ");
    if (club) add(who, "small", club);
    if (text(player.injury)) add(who, "em", text(player.injury) + ", as of " + when);
  }

  function card(parent, entry, now) {
    var seats = starters(entry.body);
    if (!seats) return false;
    var when = asItWas(entry.savedAt, now);
    var box = add(parent, "section");
    add(box, "h2", leagueName(entry) || text(entry.body.team) || "Your lineup");
    add(box, "p", "Week " + entry.body.week + " · As it was " + when);
    var list = add(box, "ul");
    seats.forEach(function (seat) {
      var slot = SHORT[seat.slot] || text(seat.slot).replace("_", " ");
      row(list, slot, seat.player, when.replace(/^at /, ""));
    });
    var bench = Array.isArray(entry.body.bench) ? entry.body.bench : [];
    bench
      .filter(function (player) {
        return object(player) && text(player.name) !== "";
      })
      .forEach(function (player) {
        row(list, "Bench", player, when.replace(/^at /, ""));
      });
    return true;
  }

  function showLineups() {
    try {
      var into = document.querySelector("[data-lineups]");
      var all = stored("ontheclock.league.last.v1");
      var who = whose();
      if (!into || !who || !Array.isArray(all)) return;
      var choice = stored("ontheclock.league.v1");
      var username = object(choice) ? choice.username : undefined;
      var now = Date.now();
      var shown = 0;
      all
        .filter(function (entry) {
          return current(entry, who, username, now);
        })
        .sort(function (a, b) {
          return b.savedAt - a.savedAt;
        })
        .forEach(function (entry) {
          if (shown < MOST && card(into, entry, now)) shown += 1;
        });
    } catch {
      // Storage refused, or something unexpected: the screen stays as it was.
    }
  }
  document.addEventListener("DOMContentLoaded", showLineups);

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
