/* global caches, fetch, Request, Response, MessageChannel */
// The service worker (docs/ALERTS.md). It shows what the server pushes, opens the page a
// tap asks for, and shows our own "No signal" screen when a page can't be fetched. A page
// is always asked of the network first, and the cache holds only that screen and its script
// (and, apart, the word "installed", which app-mode.js writes once the app is on the home
// screen), so a deploy still reaches phones at once. One personal page can be kept, only
// when the person asks: their cheat sheet (#1985), in a cache of its own, answered at one
// address and never asked of the network. Signing out removes it.
// To switch the screen off, ship this file without its `fetch` listener.

const HOME = "league/";
// The name carries a hash of the two files (tests/offline.test.ts works it out).
const CACHE = "otc-offline-20d35f345e91";
const PREFIX = "otc-offline-";
const SCREEN = "offline.html";
const FILES = [SCREEN, "offline.js"];
const PATIENCE = 12_000;
const AWAY = [502, 503, 504]; // the server is restarting (a deploy)
const RECORD = "otc-installed"; // app-mode.js writes it; see there
// The kept cheat sheet (site/kept-sheet-store.ts). Not under PREFIX: an update keeps it.
const SHEETS = "otc-sheet-v1";
const SHEET = "kept-sheet.html";
// It is a page of words: it may load and run nothing.
const SHEET_RULES = "default-src 'none'; style-src 'unsafe-inline'";
// A browser allows a window to be opened only shortly after the tap.
const ANSWER = 300;
const LOOKUP = 200;

const at = (file) => new URL(file, self.registration.scope).href;

/** Keeps the screen and its script; never fails, so the worker (and alerts) still install. */
async function fill() {
  try {
    const cache = await caches.open(CACHE);
    if ((await cache.match(at(SCREEN))) && (await cache.match(at(FILES[1])))) return;
    await cache.addAll(FILES.map((file) => new Request(at(file), { cache: "reload" })));
  } catch {
    // Tried again after the next page that does open.
  }
}

/** The one page outside the app a tap may open: the owner's usage page. */
function usagePage() {
  return new URL("/admin/usage", self.registration.scope).href;
}

/** A page of this dashboard (or the usage page), whatever the message says: never another site. */
function page(url) {
  const scope = new URL(self.registration.scope);
  const fallback = new URL(HOME, scope).href;
  if (typeof url !== "string") return fallback;
  let asked;
  try {
    asked = new URL(url, scope);
  } catch {
    return fallback;
  }
  const allowed = asked.href.startsWith(scope.href) || asked.href === usagePage();
  return allowed ? asked.href : fallback;
}

const object = (value) => (typeof value === "object" && value !== null ? value : {});

/** What was pushed. Safari, given a message in the standard form (webpush.py), hands over
 * no data but the notification it would show itself: read it from there. */
function read(event) {
  try {
    if (event.data) return object(event.data.json());
    const given = object(event.notification);
    const data = object(given.data);
    const { title, body, tag, navigate } = given;
    return { ...data, title, body, tag, url: navigate || data.url };
  } catch {
    return {};
  }
}

/** Takes down our alerts whose time has passed, and those `told` repeats. A worker can't
 * wake at a set time, so this runs at a push and when the app comes to the front. */
async function tidy(told = {}) {
  const shown = await self.registration.getNotifications();
  const now = Date.now() / 1000;
  for (const alert of shown) {
    if (told.tag !== undefined && alert.tag === told.tag) continue; // the one just shown
    const data = object(alert.data);
    const past = typeof data.until === "number" && data.until <= now;
    const repeated = told.replaces === true && !!told.thread && data.thread === told.thread;
    if (past || repeated) alert.close();
  }
}

/** Tells our open pages that the test alert got here. */
async function arrived() {
  const windows = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
  for (const client of windows) {
    if (client.url.startsWith(self.registration.scope)) {
      client.postMessage({ type: "ontheclock-test-arrived" });
    }
  }
}

self.addEventListener("install", (event) => {
  self.skipWaiting();
  event.waitUntil(fill());
});

async function takeOver() {
  // The page is asked for while the worker still starts, so opening is no slower.
  await self.registration.navigationPreload?.enable().catch(() => undefined);
  const names = await caches.keys().catch(() => []);
  await Promise.all(
    names
      .filter((name) => name.startsWith(PREFIX) && name !== CACHE)
      .map((name) => caches.delete(name).catch(() => false)),
  );
  await self.clients.claim();
}
self.addEventListener("activate", (event) => event.waitUntil(takeOver()));

async function kept(file) {
  try {
    const cache = await caches.open(CACHE);
    return await cache.match(at(file));
  } catch {
    return undefined;
  }
}

/** A page of ours being opened: the network's answer, or our screen when there is none. */
async function opened(event) {
  const network = (async () => (await event.preloadResponse) || fetch(event.request))();
  let timer;
  const late = new Promise((resolve) => (timer = setTimeout(resolve, PATIENCE, null)));
  let answer = null;
  try {
    answer = await Promise.race([network, late]);
  } catch {
    // No network.
  }
  clearTimeout(timer);
  if (answer && !AWAY.includes(answer.status)) return answer;
  return (await kept(SCREEN)) || network;
}

/** The kept sheet; with none, the No signal screen (as "not found", so it doesn't reload
 * itself for ever at an address the server has nothing at). */
async function sheet() {
  let copy;
  try {
    copy = await (await caches.open(SHEETS)).match(at(SHEET));
  } catch {
    // No storage: as with none kept.
  }
  if (copy) {
    return new Response(copy.body, {
      headers: {
        "Content-Type": "text/html; charset=utf-8",
        "Content-Security-Policy": SHEET_RULES,
      },
    });
  }
  const screen = await kept(SCREEN);
  return new Response(screen ? screen.body : "No cheat sheet is kept on this phone.", {
    status: 404,
    headers: { "Content-Type": `text/${screen ? "html" : "plain"}; charset=utf-8` },
  });
}

self.addEventListener("fetch", (event) => {
  const request = event.request;
  // Anything else (the API, sign-in, scripts, pictures) goes past the worker untouched.
  if (request.method !== "GET") return;
  if (request.url.split(/[?#]/)[0] === at(SHEET)) {
    event.respondWith(sheet());
    return;
  }
  if (request.url === at(FILES[1])) {
    // The screen waits for its script, so the kept copy comes first: asked of the network,
    // a silent server leaves the screen blank and a 503 leaves it without the script. The
    // cache's name follows the file, so the copy is never the wrong one.
    event.respondWith(kept(FILES[1]).then((copy) => copy || fetch(request)));
    return;
  }
  if (request.mode !== "navigate" || !request.url.startsWith(self.registration.scope)) return;
  // Whatever goes wrong here, the plain network answer is what the page gets.
  event.respondWith(opened(event).catch(() => fetch(request)));
  event.waitUntil?.(fill());
});

self.addEventListener("push", (event) => {
  // A push must always show something, or the phone stops accepting them.
  const told = read(event);
  const title = typeof told.title === "string" ? told.title : "Handcuff";
  const tag = typeof told.tag === "string" ? told.tag : "ontheclock";
  const shown = self.registration.showNotification(title, {
    body: typeof told.body === "string" ? told.body : "Open your lineup.",
    tag,
    icon: new URL("icons/icon-192.png", self.registration.scope).href,
    // Android's status bar draws only this shape; without it, a white square.
    badge: new URL("icons/badge-96.png", self.registration.scope).href,
    data: { url: page(told.url), until: told.until, thread: told.thread },
  });
  // All that follows is extra: whatever goes wrong with it, the alert has been shown.
  const tidied = shown.then(() => tidy({ ...told, tag })).catch(() => undefined);
  const after =
    tag === "test"
      ? shown.then(arrived).catch(() => undefined)
      : tidied.then(() => number(tag)).catch(() => undefined);
  event.waitUntil(Promise.all([shown, tidied, after]));
});

/** app-mode.js asks when the app comes to the front. It sets the icon's number there,
 * so none is set here. */
self.addEventListener("message", (event) => {
  if (event.data?.type === "ontheclock-tidy") {
    event.waitUntil(tidy().catch(() => undefined));
  }
});

/** The number on the app's icon: the alerts still shown that name a job, at least one.
 * The pages put the true number there when they open (site/app-badge.ts). */
const JOBS = /^(kickoff|saturday|evening|midweek|waivers)-/;
async function number(tag) {
  if (!self.navigator?.setAppBadge || !JOBS.test(tag)) return;
  const off = caches.open(RECORD).then((cache) => cache.match(at("no-badge")));
  if (await off.catch(() => undefined)) return; // switched off on the account page
  const still = await self.registration.getNotifications();
  await self.navigator.setAppBadge(Math.max(1, still.filter((n) => JOBS.test(n.tag)).length));
}

/** Whether a window is the home-screen app: its page answers (app-mode.js). No answer
 * in time counts as a browser tab. */
function standalone(client) {
  return new Promise((resolve) => {
    let timer;
    try {
      const channel = new MessageChannel();
      const done = (mode) => {
        clearTimeout(timer);
        channel.port1.close();
        resolve(mode === "standalone");
      };
      timer = setTimeout(done, ANSWER);
      channel.port1.onmessage = (event) => done(event.data);
      client.postMessage({ type: "ontheclock-mode" }, [channel.port2]);
    } catch {
      clearTimeout(timer);
      resolve(false);
    }
  });
}

/** Whether the app has been on this phone's home screen, as far as we know. */
async function installed() {
  const read = (async () => {
    const cache = await caches.open(RECORD);
    return (await cache.match(at("installed"))) !== undefined;
  })().catch(() => false);
  let timer;
  const late = new Promise((resolve) => (timer = setTimeout(resolve, LOOKUP, false)));
  const known = await Promise.race([read, late]);
  clearTimeout(timer);
  return known;
}

/** Tells an open League page where to go, and brings it to the front. */
async function send(client, url) {
  client.postMessage({ type: "ontheclock-open", url });
  // Refused where the browser doesn't count the tap for this; the page still changed.
  await client.focus().catch(() => undefined);
}

/** The home-screen app if it is open, else the app if it is installed, else a League
 * page in a browser tab, else a new window. */
async function open(url) {
  if (url === usagePage()) {
    // An open League page can't show it, so it gets a window of its own.
    await self.clients.openWindow(url);
    return;
  }
  const league = new URL(HOME, self.registration.scope).href;
  const windows = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
  const ours = windows.filter((client) => client.url.startsWith(self.registration.scope));
  const apps = await Promise.all(ours.map(standalone));
  const app = ours.filter((_, i) => apps[i]);
  // A League page can only show League links itself: a draft reminder's opens as a page.
  const showsIt = (client) => url.startsWith(league) && client.url.startsWith(league);
  const onLeague = app.find(showsIt);
  if (onLeague !== undefined) return send(onLeague, url);
  if (app[0] !== undefined) {
    let moved = null;
    try {
      moved = (await app[0].navigate(url)) ?? app[0];
    } catch {
      // Refused (a page this worker doesn't control): a new window instead.
    }
    // A refused focus leaves the moved page where it is: never a second window for it.
    if (moved !== null) return void (await moved.focus().catch(() => undefined));
  } else if (!(await installed())) {
    const tab = ours.find(showsIt);
    if (tab !== undefined) return send(tab, url);
  }
  await self.clients.openWindow(url);
}

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  self.navigator?.clearAppBadge?.().catch(() => undefined);
  event.waitUntil(open(page(event.notification.data?.url)));
});
