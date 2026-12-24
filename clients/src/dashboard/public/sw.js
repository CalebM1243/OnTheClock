// The service worker for phone alerts (docs/ALERTS.md). It shows what the server
// pushes and opens the page a tap asks for. It caches nothing and answers no request,
// so a deploy still reaches phones at once.

const HOME = "league/";

/** A page of this dashboard, whatever the message says: never another site. */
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
  return asked.href.startsWith(scope.href) ? asked.href : fallback;
}

function read(data) {
  try {
    const told = data.json();
    return typeof told === "object" && told !== null ? told : {};
  } catch {
    return {};
  }
}

self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (event) => event.waitUntil(self.clients.claim()));

self.addEventListener("push", (event) => {
  // A push must always show something, or the phone stops accepting them.
  const told = read(event.data);
  const title = typeof told.title === "string" ? told.title : "Handcuff";
  event.waitUntil(
    self.registration.showNotification(title, {
      body: typeof told.body === "string" ? told.body : "Open your lineup.",
      tag: typeof told.tag === "string" ? told.tag : "ontheclock",
      icon: new URL("icons/icon-192.png", self.registration.scope).href,
      // Android's status bar draws only this shape; without it, a white square.
      badge: new URL("icons/badge-96.png", self.registration.scope).href,
      data: { url: page(told.url) },
    }),
  );
});

async function open(url) {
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
