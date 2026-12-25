/* global caches, fetch, Request */
// The service worker (docs/ALERTS.md). It shows what the server pushes, opens the page a
// tap asks for, and shows our own "No signal" screen when a page can't be fetched. A page
// is always asked of the network first, and the cache holds only that screen and its
// script, so a deploy still reaches phones at once and nothing personal is kept here.
// To switch the screen off, ship this file without its `fetch` listener.

const HOME = "league/";
// The name carries a hash of the two files (tests/offline.test.ts works it out).
const CACHE = "otc-offline-2c0eff8f7348";
const PREFIX = "otc-offline-";
const SCREEN = "offline.html";
const FILES = [SCREEN, "offline.js"];
const PATIENCE = 12_000;
const AWAY = [502, 503, 504]; // the server is restarting (a deploy)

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

function read(data) {
  try {
    const told = data.json();
    return typeof told === "object" && told !== null ? told : {};
  } catch {
    return {};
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

self.addEventListener("fetch", (event) => {
  const request = event.request;
  // Anything else (the API, sign-in, scripts, pictures) goes past the worker untouched.
  if (request.method !== "GET") return;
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
  const told = read(event.data);
  const title = typeof told.title === "string" ? told.title : "Handcuff";
  event.waitUntil(
    self.registration.showNotification(title, {
      body: typeof told.body === "string" ? told.body : "Open your lineup.",
      tag: typeof told.tag === "string" ? told.tag : "ontheclock",
      icon: new URL("icons/icon-192.png", self.registration.scope).href,
      data: { url: page(told.url) },
    }),
  );
});

async function open(url) {
  if (url === usagePage()) {
    // An open League page can't show it, so it gets a window of its own.
    await self.clients.openWindow(url);
    return;
  }
  const league = new URL(HOME, self.registration.scope).href;
  const windows = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
  const shown = windows.find((client) => client.url.startsWith(league));
  if (shown === undefined) {
    await self.clients.openWindow(url);
    return;
  }
  shown.postMessage({ type: "ontheclock-open", url });
  // Refused where the browser doesn't count the tap for this; the page still changed.
  await shown.focus().catch(() => undefined);
}

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  event.waitUntil(open(page(event.notification.data?.url)));
});
