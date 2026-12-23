/** The background service worker: glue between `chrome` and `DraftRelay`. */
import {
  DEV_BUILD_FILE,
  DEV_RELOAD_ALARM,
  DEV_RELOAD_KEY,
  DEV_RELOAD_MINUTES,
  DevReloader,
  DRAFT_PAGE_PATTERNS,
} from "./dev-reload";
import { BACKGROUND_ALARM, BackgroundLeagues, WAKE_MINUTES } from "./espn-background";
import {
  HISTORY_SENT,
  LeagueReader,
  WAIVERS_SENT,
  sendSnapshot,
  snapshotMessage,
  type SnapshotMessage,
} from "./espn-league";
import { callShare, shareMessage } from "./espn-share";
import { ESPN_PORT_NAME, EspnRelay, type Reply } from "./espn-relay";
import { hintForPage, PAGE_HINT_KEY, type PageHint } from "./page-hint";
import { PORT_NAME } from "./protocol";
import { DraftRelay } from "./relay";
import { SERVER_KEYS, loadServerSettings, serverFor } from "./settings";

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
// A first install opens the settings page with a welcome, so a new person starts there.
chrome.runtime.onInstalled.addListener((details) => {
  if (details.reason === "install") openSettingsWith("welcome");
});

const relay = new DraftRelay({
  loadSettings: () => loadServerSettings(chrome.storage.local),
  openSettings: () => void chrome.runtime.openOptionsPage(),
  log: (text) => console.warn(`OnTheClock: ${text}`),
  fetch: (url, init) => fetch(url, { ...init, credentials: "omit", cache: "no-store" }),
  fetchTags: (url, init) => fetch(url, { ...init, credentials: "omit", cache: "no-store" }),
  // Sleeper's picks are read here, from the person's own address, and handed to the
  // server, so the server's address is not what limits how many drafts can run.
  feed: {
    fetch: (url, init) => fetch(url, { ...init, credentials: "omit", cache: "no-store" }),
    setTimeout: (callback, ms) => setTimeout(callback, ms),
    clearTimeout: (handle) => clearTimeout(handle as ReturnType<typeof setTimeout>),
    now: () => Date.now(),
  },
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

/** The build id the build baked in: a string in a development build, null in a
 * store build (see dev-reload.ts and scripts/build-extension.mjs). */
declare const __OTC_DEV_BUILD__: string | null;

/** The draft pages connected now: a development build reloads only when there are none. */
const draftPages = new Set<chrome.runtime.Port>();

/** Whether a draft page is open in a tab. Without the `tabs` permission (a store build)
 * the query can't see pages; the links in `draftPages` are then all there is. */
async function draftTabOpen(): Promise<boolean> {
  try {
    return (await chrome.tabs.query({ url: DRAFT_PAGE_PATTERNS })).length > 0;
  } catch {
    return false;
  }
}

/** The server's address and token for a send, or why not. */
async function serverNow(): Promise<
  { ok: true; url: string; token: string } | { ok: false; problem: string }
> {
  const settings = await loadServerSettings(chrome.storage.local);
  const checked = serverFor(settings);
  return checked.ok ? { ...checked, token: settings.token } : checked;
}

// ESPN leagues opened once stay current by themselves (espn-background.ts). The worker
// reads them with the person's ESPN login, which Chrome adds to the request because of
// the host permission; no cookie is ever read here.
const background: BackgroundLeagues = new BackgroundLeagues({
  local: chrome.storage.local,
  session: chrome.storage.session,
  now: () => Date.now(),
  signedIn: async () => (await serverNow()).ok,
  draftOpen: async () => draftPages.size > 0 || (await draftTabOpen()),
  read: async (league, withHistory) => {
    const server = await serverNow();
    return new LeagueReader({
      href: () => "",
      cookies: () => "",
      fetch: async (url, init) => {
        await background.progress();
        return fetch(url, init);
      },
      send: (message: SnapshotMessage) =>
        sendSnapshot(server, message, (url, init) =>
          fetch(url, { ...init, credentials: "omit", cache: "no-store" }),
        ),
      setTimeout: (callback, ms) => setTimeout(callback, ms),
      clearTimeout: (handle) => clearTimeout(handle as ReturnType<typeof setTimeout>),
      setInterval: () => undefined,
      now: () => Date.now(),
      history: withHistory,
      knownTeam: league.teamId,
    }).readNow({ leagueId: league.leagueId, season: league.season });
  },
  log: (text) => console.info(`OnTheClock: ${text}`),
});

const devReload = new DevReloader({
  builtAs: __OTC_DEV_BUILD__,
  readBuildFile: async () => {
    const answer = await fetch(chrome.runtime.getURL(DEV_BUILD_FILE), { cache: "no-store" });
    return answer.ok ? answer.text() : null;
  },
  busy: async () =>
    draftPages.size > 0 ||
    (await chrome.tabs.query({ url: DRAFT_PAGE_PATTERNS })).length > 0 ||
    // not in the middle of reading a league in the background (for 3 minutes at most)
    (await background.isBusy()),
  lastReloadFor: async () => {
    const kept = await chrome.storage.local.get(DEV_RELOAD_KEY);
    const value: unknown = kept[DEV_RELOAD_KEY];
    return typeof value === "string" ? value : null;
  },
  rememberReloadFor: (buildId) => chrome.storage.local.set({ [DEV_RELOAD_KEY]: buildId }),
  reload: () => chrome.runtime.reload(),
  log: (text) => console.warn(`OnTheClock: ${text}`),
});

// Created only when it isn't there: creating an alarm again starts its period over, and
// a development build's worker restarts every half minute.
void chrome.alarms.get(BACKGROUND_ALARM).then((found) => {
  if (found === undefined)
    void chrome.alarms.create(BACKGROUND_ALARM, { periodInMinutes: WAKE_MINUTES });
});
chrome.alarms.onAlarm.addListener((alarm) => {
  if (alarm.name === BACKGROUND_ALARM) void background.wake();
});
void background.wake();

if (__OTC_DEV_BUILD__ !== null) {
  // The alarm wakes the worker to look even while no page needs it.
  void chrome.alarms.create(DEV_RELOAD_ALARM, { periodInMinutes: DEV_RELOAD_MINUTES });
  chrome.alarms.onAlarm.addListener((alarm) => {
    if (alarm.name === DEV_RELOAD_ALARM) void devReload.check();
  });
  void devReload.check();
}

/** Keep count of a draft page's link; once the last one closes, a waiting reload goes. */
function track(port: chrome.runtime.Port): void {
  draftPages.add(port);
  port.onDisconnect.addListener(() => {
    draftPages.delete(port);
    if (devReload.enabled && draftPages.size === 0) void devReload.check();
  });
}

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
    track(port);
    espn.connected(port);
    port.onMessage.addListener((message: unknown) => espn.received(port, message));
    port.onDisconnect.addListener(() => espn.disconnected(port));
    return;
  }
  if (port.name !== PORT_NAME) {
    port.disconnect();
    return;
  }
  track(port);
  relay.connected(port);
  port.onMessage.addListener((message: unknown) => relay.received(port, message));
  port.onDisconnect.addListener(() => relay.disconnected(port));
});

const ESPN_LEAGUE_PAGE = /^https:\/\/fantasy\.espn\.com\/football\/(?!draft)/;

// ESPN league pages: the waiver helper's snapshot goes to the server from here, where
// the token stays (see espn-league.ts).
chrome.runtime.onMessage.addListener((message: unknown, sender, reply) => {
  const snapshot = snapshotMessage(message);
  if (snapshot === null) return false;
  if (sender.id !== chrome.runtime.id || !ESPN_LEAGUE_PAGE.test(sender.tab?.url ?? "")) {
    return false;
  }
  void loadServerSettings(chrome.storage.local)
    .then((settings) => {
      const checked = serverFor(settings);
      const server = checked.ok ? { ...checked, token: settings.token } : checked;
      return sendSnapshot(server, snapshot, (url, init) =>
        fetch(url, { ...init, credentials: "omit", cache: "no-store" }),
      );
    })
    .catch(() => "waivers: the saved settings could not be read")
    .then(async (text) => {
      await remember(snapshot, text).catch(() => undefined);
      reply(text);
    });
  return true; // the answer comes later
});

/** A league page's send reached the server: keep the league for the background reads. */
async function remember(message: SnapshotMessage, result: string): Promise<void> {
  const route = message.route ?? "waivers";
  if (route === "transactions" && result === HISTORY_SENT) {
    await background.historySentFromTab(message.leagueId);
    return;
  }
  if (route !== "waivers" || result !== WAIVERS_SENT) return;
  const { season, teamId } = message.snapshot as { season?: unknown; teamId?: unknown };
  if (!Number.isInteger(season) || !Number.isInteger(teamId)) return;
  await background.visited({
    leagueId: message.leagueId,
    season: season as number,
    teamId: teamId as number,
  });
}

chrome.storage.onChanged.addListener((changes, area) => {
  // Signing out stops the background reads and forgets the leagues.
  if (area === "local" && "token" in changes && !changes.token?.newValue) void background.clear();
  if (area === "local" && SERVER_KEYS.some((key) => key in changes)) {
    relay.settingsChanged();
    espn.settingsChanged();
  }
});

/** Open the settings page, which says `hint` once (see page-hint.ts). The kind of page
 * is kept for the browser session only, never its address. */
function openSettingsWith(hint: PageHint): void {
  void chrome.storage.session
    .set({ [PAGE_HINT_KEY]: hint })
    .catch(() => undefined)
    .then(() => chrome.runtime.openOptionsPage());
}

// The toolbar button: the settings page, saying what the page the person is on is (a
// draft room, or where to find one). `activeTab` lets the browser name the page for
// this click only.
chrome.action.onClicked.addListener((tab) => openSettingsWith(hintForPage(tab.url)));

// "Share past drafts" on an ESPN league page (espn-share.ts): the person's own request,
// carried to the server from here, where the token stays.
chrome.runtime.onMessage.addListener((message: unknown, sender, reply) => {
  const request = shareMessage(message);
  if (request === null) return false;
  if (sender.id !== chrome.runtime.id || !ESPN_LEAGUE_PAGE.test(sender.tab?.url ?? "")) {
    return false;
  }
  void loadServerSettings(chrome.storage.local)
    .then((settings) => {
      const checked = serverFor(settings);
      const server = checked.ok ? { ...checked, token: settings.token } : checked;
      return callShare(server, request, (url, init) =>
        fetch(url, { ...init, credentials: "omit", cache: "no-store" }),
      );
    })
    .catch(() => ({ ok: false as const, problem: "The saved settings could not be read." }))
    .then(reply);
  return true; // the answer comes later
});
