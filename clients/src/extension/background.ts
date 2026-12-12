/** The background service worker: glue between `chrome` and `DraftRelay`. */
import { ESPN_PORT_NAME, EspnRelay, type Reply } from "./espn-relay";
import { PORT_NAME } from "./protocol";
import { DraftRelay } from "./relay";
import { SERVER_KEYS, loadServerSettings } from "./settings";

// The token is kept in `chrome.storage.local`, which content scripts can read unless
// told otherwise. Close it to them, every time the worker starts: the settings page
// (which does the same before it saves) and this worker are then its only readers.
void chrome.storage.local
  .setAccessLevel({ accessLevel: "TRUSTED_CONTEXTS" })
  .catch((error: unknown) => {
    console.warn("OnTheClock: could not close the settings to pages", error);
  });
// Listening for these makes the browser start the worker (and so run the lines
// above) when the browser starts and when the extension is installed or updated,
// not only when a draft page first asks for it.
chrome.runtime.onStartup.addListener(() => undefined);
chrome.runtime.onInstalled.addListener(() => undefined);

const relay = new DraftRelay({
  loadSettings: () => loadServerSettings(chrome.storage.local),
  openSettings: () => void chrome.runtime.openOptionsPage(),
  log: (text) => console.warn(`OnTheClock: ${text}`),
  fetch: (url, init) => fetch(url, { ...init, credentials: "omit", cache: "no-store" }),
});

// ESPN draft rooms: the league and the room's lines go to the server from here, where
// the token and each feed's write key stay.
const espn = new EspnRelay({
  loadSettings: () => loadServerSettings(chrome.storage.local),
  fetch: (url, init): Promise<Reply> => fetch(url, init),
  timers: {
    set: (callback, ms) => setTimeout(callback, ms),
    clear: (handle) => clearTimeout(handle as ReturnType<typeof setTimeout>),
    now: () => performance.now(),
  },
  log: (text) => console.warn(`OnTheClock: ${text}`),
});

const ESPN_DRAFT_PAGE = /^https:\/\/fantasy\.espn\.com\/football\/draft/;

chrome.runtime.onConnect.addListener((port) => {
  // Only this extension's own content scripts, running in a tab.
  if (port.sender?.id !== chrome.runtime.id || !port.sender.tab) {
    port.disconnect();
    return;
  }
  if (port.name === ESPN_PORT_NAME) {
    // Only from an ESPN draft room.
    if (!ESPN_DRAFT_PAGE.test(port.sender.url ?? "")) {
      port.disconnect();
      return;
    }
    espn.connected(port);
    port.onMessage.addListener((message: unknown) => espn.received(port, message));
    port.onDisconnect.addListener(() => espn.disconnected(port));
    return;
  }
  if (port.name !== PORT_NAME) {
    port.disconnect();
    return;
  }
  relay.connected(port);
  port.onMessage.addListener((message: unknown) => relay.received(port, message));
  port.onDisconnect.addListener(() => relay.disconnected(port));
});

chrome.storage.onChanged.addListener((changes, area) => {
  if (area === "local" && SERVER_KEYS.some((key) => key in changes)) {
    relay.settingsChanged();
    espn.settingsChanged();
  }
});

chrome.action.onClicked.addListener(() => void chrome.runtime.openOptionsPage());
