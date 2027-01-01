/** The background service worker: glue between `chrome` and `DraftRelay`. */
import { CARD_FONT_MESSAGE, readCardFonts } from "./card-font";
import {
  DEV_BUILD_FILE,
  DEV_RELOAD_ALARM,
  DEV_RELOAD_KEY,
  DEV_RELOAD_MINUTES,
  DevReloader,
  DRAFT_PAGE_PATTERNS,
} from "./dev-reload";
import { agreed, CONSENT_KEY, CONSENT_VERSION, consentMessage } from "./consent";
import { AFTER_DRAFT_ALARM, BACKGROUND_ALARM, BackgroundLeagues } from "./espn-background";
import {
  DraftPages,
  ensureAlarm,
  onStorageChange,
  readInBackground,
  reloadBusy,
  rememberFromSend,
  sameSignIn,
} from "./espn-background-wiring";
import { reopenAfterReload } from "./worker-check";
import { sendSnapshot, snapshotMessage } from "./espn-league";
import {
  CHECK_MESSAGE,
  Freshness,
  ensureFreshnessAlarm,
  fetchAccessStatus,
  fetchBuildId,
  onFreshnessAlarm,
  onFreshnessStorage,
} from "./freshness";
import { callShare, shareMessage } from "./espn-share";
import { ESPN_PORT_NAME, EspnRelay, type Reply } from "./espn-relay";
import {
  firstTime,
  LEAGUE_PORT_NAME,
  noteMessage,
  type NoteAnswer,
  SIGN_IN_COUNT_KEY,
  SIGNED_IN,
  forgetSeen,
  signedInChange,
} from "./espn-league-note";
import { LEAGUES_KEY, readLeagues, type RememberedLeague } from "./espn-background-state";
import { espnAccess } from "./espn-access";
import { isOn } from "./keep-running";
import { leaguePageFromUrl } from "../core/espn-waivers";
import { LINEUP_ASK_ALARM, LineupAsker } from "./lineup-ask";
import { LineupRuns } from "./lineup-run";
import { answerSite, lineupAccess } from "./lineup-site";
import { hintForPage, PAGE_HINT_KEY, PAGE_READ_KEY, type PageHint } from "./page-hint";
import { tellServer } from "./tell-server";
import { PORT_NAME } from "./protocol";
import { DraftRelay } from "./relay";
import { SERVER_KEYS, loadServerSettings, serverFor } from "./settings";

// The token is kept in `chrome.storage.local`, which content scripts can read unless
// told otherwise. Close it to them, every time the worker starts: the settings page
// (which does the same before it saves) and this worker are then its only readers.
void chrome.storage.local
  .setAccessLevel({ accessLevel: "TRUSTED_CONTEXTS" })
  .catch((error: unknown) => {
    console.warn("Handcuff: could not close the settings to pages", error);
  });
// Listening for these makes the browser start the worker (and so run the lines
// above) when the browser starts and when the extension is installed or updated,
// not only when a draft page first asks for it.
chrome.runtime.onStartup.addListener(() => undefined);
// A first install opens the settings page with a welcome, so a new person starts there.
// Someone who already had the extension sees the step they must agree to, once.
chrome.runtime.onInstalled.addListener((details) => {
  if (details.reason === "install") openSettingsWith("welcome");
  else if (details.reason === "update") void askToAgree();
});

void reopenAfterReload(__OTC_EXT__, chrome.storage.local)
  .then((open) => (open ? chrome.runtime.openOptionsPage() : undefined))
  .catch(() => undefined);

async function askToAgree(): Promise<void> {
  if (await agreed(chrome.storage.local)) return;
  if (await firstTime(chrome.storage.local, "consent", CONSENT_VERSION))
    await chrome.runtime.openOptionsPage();
}

// A page asks whether it may read yet, or for the settings page to be opened.
chrome.runtime.onMessage.addListener((message: unknown, sender, reply) => {
  const request = consentMessage(message);
  if (request === null || sender.id !== chrome.runtime.id) return false;
  if (request.action === "open") {
    void chrome.runtime.openOptionsPage();
    reply({ agreed: false });
    return false;
  }
  // The build goes along so the settings page can tell an old worker (worker-check.ts).
  const answer = (yes: boolean) =>
    reply(__OTC_EXT__ === null ? { agreed: yes } : { agreed: yes, build: __OTC_EXT__ });
  void agreed(chrome.storage.local).then(
    (yes) => answer(yes),
    () => answer(false),
  );
  return true;
});

/** The draft pages connected now: a development build reloads only when there are none,
 * and the background reads wait while one of their drafts is going. */
const draftPages = new DraftPages<chrome.runtime.Port>();

/** A draft page's link says its draft ended, or goes on after all. */
function draftOver(port: chrome.runtime.Port, over: boolean): void {
  draftPages.over(port, over);
  if (over && !draftPages.drafting) void background.lookAgain();
}

const relay = new DraftRelay({
  loadSettings: () => loadServerSettings(chrome.storage.local),
  openSettings: () => void chrome.runtime.openOptionsPage(),
  openPractice: (draftId, slot) =>
    void serverNow().then((server) => {
      if (!server.ok) void chrome.runtime.openOptionsPage();
      else {
        const ask = new URLSearchParams({ from: draftId, slot: String(slot) });
        void chrome.tabs.create({ url: `${server.url}/app/practice/?${ask.toString()}` });
      }
    }),
  log: (text) => console.warn(`Handcuff: ${text}`),
  tell: (message) =>
    void tellServer(message, {
      storage: chrome.storage.local,
      server: serverNow,
      version: chrome.runtime.getManifest().version,
      fetch: (url, init) => fetch(url, { ...init, credentials: "omit", cache: "no-store" }),
    }),
  over: (port, over) => draftOver(port as chrome.runtime.Port, over),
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
  over: (port, over, room) => {
    draftOver(port as chrome.runtime.Port, over);
    if (room === null) return;
    if (!over) void background.draftResumed(room.leagueId);
    else if (room.teamId !== null)
      void background.afterDraft(room.leagueId, Number(room.season), room.teamId);
  },
  loadSettings: () => loadServerSettings(chrome.storage.local),
  fetch: (url, init): Promise<Reply> => fetch(url, init),
  timers: {
    set: (callback, ms) => setTimeout(callback, ms),
    clear: (handle) => clearTimeout(handle as ReturnType<typeof setTimeout>),
    now: () => performance.now(),
  },
  log: (text) => console.warn(`Handcuff: ${text}`),
});

const ESPN_LEAGUE_PAGE = /^https:\/\/fantasy\.espn\.com\/football\/(?!draft)/;
const ESPN_DRAFT_PAGE = /^https:\/\/fantasy\.espn\.com\/football\/draft/;

/** The build id the build baked in: a string in a development build, null in a
 * store build (see dev-reload.ts and scripts/build-extension.mjs). */
declare const __OTC_DEV_BUILD__: string | null;
/** The fingerprint of the client source this build was made from (null in a store build;
 * see freshness.ts). */
declare const __OTC_SOURCE__: string | null;
/** The fingerprint of the extension's own code, in a build made to install by hand (the zip
 * from /app/extension/); null in every other build. */
declare const __OTC_EXT__: string | null;

const draftTabs = () => chrome.tabs.query({ url: DRAFT_PAGE_PATTERNS });

/** The server's address and token for a send, or why not. */
async function serverNow(): Promise<
  { ok: true; url: string; token: string } | { ok: false; problem: string }
> {
  const settings = await loadServerSettings(chrome.storage.local);
  const checked = serverFor(settings);
  return checked.ok ? { ...checked, token: settings.token } : checked;
}

/** Read a league the person has opened and send it to the server, with no tab. */
function readLeagueNow(league: RememberedLeague, withHistory: boolean) {
  return readInBackground(
    {
      server: serverNow,
      progress: () => background.progress(),
      espnFetch: (url, init) => fetch(url, init),
      post: (url, init) => fetch(url, { ...init, credentials: "omit", cache: "no-store" }),
    },
    league,
    withHistory,
  );
}

// ESPN leagues opened once stay current by themselves (espn-background.ts). The worker
// reads them with the person's ESPN login, which Chrome adds to the request because of
// the host permission; no cookie is ever read here.
const background: BackgroundLeagues = new BackgroundLeagues({
  local: chrome.storage.local,
  session: chrome.storage.session,
  now: () => Date.now(),
  mayRead: () => isOn(espnAccess),
  signedIn: async () => (await serverNow()).ok,
  draftOpen: () => Promise.resolve(draftPages.drafting),
  read: (league, withHistory) => readLeagueNow(league, withHistory),
  log: (text) => console.info(`Handcuff: ${text}`),
  alarm: (when) => void chrome.alarms.create(AFTER_DRAFT_ALARM, { when }),
});

// "!" on the toolbar button when the extension needs something from the person.
const freshness = new Freshness({
  local: chrome.storage.local,
  agreed: () => agreed(chrome.storage.local),
  now: () => Date.now(),
  builtSource: __OTC_EXT__ ?? __OTC_SOURCE__,
  kind: __OTC_EXT__ === null ? "home" : "hand",
  fetchRemote: async () =>
    fetchBuildId(
      await serverNow(),
      (url, init) => fetch(url, { ...init, credentials: "omit", cache: "no-store" }),
      __OTC_EXT__ === null ? "source" : "extension",
    ),
  accessStatus: async () =>
    fetchAccessStatus(await serverNow(), (url, init) =>
      fetch(url, { ...init, credentials: "omit", cache: "no-store" }),
    ),
  setBadge: async (text) => {
    await chrome.action.setBadgeBackgroundColor({ color: "#d93025" });
    await chrome.action.setBadgeText({ text });
  },
});
void ensureFreshnessAlarm(chrome.alarms).catch(() => undefined);
// The worker restarts with Chrome and every so often: put the mark back at once.
void freshness.show().catch(() => undefined);
chrome.alarms.onAlarm.addListener((alarm) => {
  onFreshnessAlarm(alarm.name, freshness);
});
// The panel asks for its headings' font (see card-font.ts).
chrome.runtime.onMessage.addListener((message: unknown, sender, reply) => {
  if (sender.id !== chrome.runtime.id) return false;
  if ((message as { kind?: unknown } | null)?.kind !== CARD_FONT_MESSAGE) return false;
  void readCardFonts((path) => chrome.runtime.getURL(path)).then(reply, () => reply(null));
  return true; // the answer comes later
});

// The settings page asks for a look when it opens.
chrome.runtime.onMessage.addListener((message: unknown, sender, reply) => {
  // Only the extension's own settings page (which opens in a tab), not a content script.
  if (
    sender.id !== chrome.runtime.id ||
    !(sender.url ?? "").startsWith(chrome.runtime.getURL("options.html"))
  ) {
    return false;
  }
  if ((message as { kind?: unknown } | null)?.kind !== CHECK_MESSAGE) return false;
  void freshness.check().then(() => reply("checked"));
  return true;
});

const devReload = new DevReloader({
  builtAs: __OTC_DEV_BUILD__,
  readBuildFile: async () => {
    const answer = await fetch(chrome.runtime.getURL(DEV_BUILD_FILE), { cache: "no-store" });
    return answer.ok ? answer.text() : null;
  },
  busy: () => reloadBusy(draftPages.size, draftTabs, background),
  lastReloadFor: async () => {
    const kept = await chrome.storage.local.get(DEV_RELOAD_KEY);
    const value: unknown = kept[DEV_RELOAD_KEY];
    return typeof value === "string" ? value : null;
  },
  rememberReloadFor: (buildId) => chrome.storage.local.set({ [DEV_RELOAD_KEY]: buildId }),
  reload: () => chrome.runtime.reload(),
  log: (text) => console.warn(`Handcuff: ${text}`),
});

// The alarm wakes the worker every few minutes (see ensureAlarm for why it is only
// created when missing). No wake at start-up: a page speaking to the worker starts it too,
// before the draft page's link is known.
void ensureAlarm(chrome.alarms);
chrome.alarms.onAlarm.addListener((alarm) => {
  if (alarm.name === BACKGROUND_ALARM || alarm.name === AFTER_DRAFT_ALARM) void background.wake();
});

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

/** How many sign-ins this browser session has seen (in `chrome.storage.session`). */
async function signInCount(): Promise<number> {
  try {
    const kept = await chrome.storage.session.get(SIGN_IN_COUNT_KEY);
    const count = kept[SIGN_IN_COUNT_KEY];
    return typeof count === "number" ? count : 0;
  } catch {
    return 0;
  }
}

/** Count a sign-in and tell the league pages that hold a port (each reads at most once). */
async function announceSignIn(): Promise<void> {
  const count = (await signInCount()) + 1;
  await chrome.storage.session.set({ [SIGN_IN_COUNT_KEY]: count }).catch(() => undefined);
  for (const port of leaguePages) {
    try {
      port.postMessage({ kind: SIGNED_IN, count });
    } catch {
      leaguePages.delete(port);
    }
  }
}

/** The ESPN league pages open now, to tell them when the person signs in. */
const leaguePages = new Set<chrome.runtime.Port>();

chrome.runtime.onConnect.addListener((port) => {
  // Only this extension's own content scripts, running in a tab.
  if (port.sender?.id !== chrome.runtime.id || !port.sender.tab) {
    port.disconnect();
    return;
  }
  if (port.name === LEAGUE_PORT_NAME) {
    if (!ESPN_LEAGUE_PAGE.test(port.sender.url ?? "")) {
      port.disconnect();
      return;
    }
    leaguePages.add(port);
    port.onDisconnect.addListener(() => leaguePages.delete(port));
    // The count on every connection: a page that was away when someone signed in sees it.
    void signInCount().then((count) => {
      try {
        port.postMessage({ kind: SIGNED_IN, count });
      } catch {
        leaguePages.delete(port);
      }
    });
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

// ESPN league pages: the waiver helper's snapshot goes to the server from here, where
// the token stays (see espn-league.ts).
chrome.runtime.onMessage.addListener((message: unknown, sender, reply) => {
  const snapshot = snapshotMessage(message);
  if (snapshot === null) return false;
  if (sender.id !== chrome.runtime.id || !ESPN_LEAGUE_PAGE.test(sender.tab?.url ?? "")) {
    return false;
  }
  // The sign-in this send is made under: a league is remembered only if it is still the
  // saved one when the answer comes (a sign-out or a new key meanwhile forgets it).
  let usedWith: { serverUrl: string; token: string } | null = null;
  const stillTheSame = () => sameSignIn(usedWith, () => loadServerSettings(chrome.storage.local));
  void loadServerSettings(chrome.storage.local)
    .then((settings) => {
      usedWith = { serverUrl: settings.serverUrl, token: settings.token };
      const checked = serverFor(settings);
      const server = checked.ok ? { ...checked, token: settings.token } : checked;
      return sendSnapshot(server, snapshot, (url, init) =>
        fetch(url, { ...init, credentials: "omit", cache: "no-store" }),
      );
    })
    .catch(() => "waivers: the saved settings could not be read")
    .then(async (text) => {
      await rememberFromSend(background, snapshot, text, stillTheSame).catch(() => undefined);
      reply(text);
    });
  return true; // the answer comes later
});

chrome.storage.onChanged.addListener((changes, area) => {
  // Signing out, or someone else signing in, stops the background reads and forgets the leagues.
  const signedInAs = async () => (await loadServerSettings(chrome.storage.local)).signedInAs ?? "";
  void onStorageChange(changes, area, background, signedInAs).then((forgot) =>
    forgot ? forgetSeen(chrome.storage.local) : undefined,
  );
  onFreshnessStorage(changes, area, freshness);
  if (signedInChange(changes, area)) void announceSignIn();
  if (area === "local" && [...SERVER_KEYS, CONSENT_KEY].some((key) => key in changes)) {
    relay.settingsChanged();
    espn.settingsChanged();
  }
});

/** When the league on an ESPN league page was last read, for the toolbar hint. */
async function leagueReadAt(hint: PageHint, href: string | undefined): Promise<number | "never"> {
  const page = hint === "espn-league" && href !== undefined ? leaguePageFromUrl(href) : null;
  if (page === null) return "never";
  try {
    const kept = await chrome.storage.local.get(LEAGUES_KEY);
    const found = readLeagues(kept[LEAGUES_KEY]).find((l) => l.leagueId === page.leagueId);
    return found?.lastSentAt ?? "never";
  } catch {
    return "never";
  }
}

/** Open the settings page, which says `hint` once (see page-hint.ts). The kind of page
 * is kept for the browser session only, never its address. */
function openSettingsWith(hint: PageHint, href?: string): void {
  void leagueReadAt(hint, href)
    .then((read) => chrome.storage.session.set({ [PAGE_HINT_KEY]: hint, [PAGE_READ_KEY]: read }))
    .catch(() => undefined)
    .then(() => chrome.runtime.openOptionsPage());
}

// The toolbar button: the settings page, saying what the page the person is on is (a
// draft room, or where to find one). `activeTab` lets the browser name the page for
// this click only.
chrome.action.onClicked.addListener((tab) => openSettingsWith(hintForPage(tab.url), tab.url));

/** What the first "sent" note of a league may say: whether Handcuff also reads it with no
 * tab open, and, once in all, whether to offer that. */
async function firstNote(leagueId: string, season: number): Promise<NoteAnswer> {
  try {
    const first = await firstTime(chrome.storage.local, leagueId, season);
    const away = await isOn(espnAccess);
    const offer =
      first &&
      !away &&
      (await background.enabled()) &&
      (await firstTime(chrome.storage.local, "offer", 0));
    return { first, away, offer };
  } catch {
    return { first: false };
  }
}

// The note on an ESPN league page (espn-league-note.ts): whether it is the first time this
// league shows "sent", and the two buttons, which open pages from here.
chrome.runtime.onMessage.addListener((message: unknown, sender, reply) => {
  const request = noteMessage(message);
  if (request === null) return false;
  if (sender.id !== chrome.runtime.id || !ESPN_LEAGUE_PAGE.test(sender.tab?.url ?? "")) {
    return false;
  }
  if (request.action === "first-time") {
    void firstNote(request.leagueId, request.season).then(reply);
    return true;
  }
  if (request.action === "keep-current") {
    openSettingsWith("keep-espn");
    reply({ first: false });
    return false;
  }
  if (request.action === "sign-in") {
    openSettingsWith("sign-in");
    reply({ first: false });
    return false;
  }
  if (request.action === "open-settings") {
    void chrome.runtime.openOptionsPage();
    reply({ first: false });
    return false;
  }
  void serverNow().then((server) => {
    if (!server.ok) {
      void chrome.runtime.openOptionsPage();
    } else {
      const link =
        request.action === "open-board"
          ? `${server.url}/app/board/`
          : `${server.url}/app/league/#lineup/espn/${request.leagueId}`;
      void chrome.tabs.create({ url: link });
    }
    reply({ first: false });
  });
  return true;
});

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

// Changing an ESPN lineup (issue #2010): only a change the person confirmed on our own site,
// here or on their phone, and the server gives leave for (lineup-run.ts, lineup-ask.ts).
const maySetLineups = async () => (await background.enabled()) && (await isOn(lineupAccess));
const lineupRuns = new LineupRuns({
  server: serverNow,
  allowed: maySetLineups,
  leagues: () => background.leagues(),
  serverFetch: (url, init) => fetch(url, { ...init, credentials: "omit", cache: "no-store" }),
  espnRead: (url, init) => fetch(url, init),
  espnWrite: (url, init) => fetch(url, init),
  progress: () => background.progress(),
  rest: () => background.rest(),
  wait: (ms) => new Promise((resolve) => setTimeout(resolve, ms)),
  refresh: (league) => readLeagueNow(league, false),
});
const lineupAsker = new LineupAsker({
  server: serverNow,
  allowed: maySetLineups,
  leagues: () => background.leagues(),
  fetch: (url, init) => fetch(url, { ...init, credentials: "omit", cache: "no-store" }),
  busy: () => lineupRuns.busy,
  set: (leagueId, order, taker) => lineupRuns.set(leagueId, order, taker),
  alarm: (seconds) => void chrome.alarms.create(LINEUP_ASK_ALARM, { delayInMinutes: seconds / 60 }),
});
chrome.alarms.onAlarm.addListener((alarm) => {
  if (alarm.name === BACKGROUND_ALARM || alarm.name === LINEUP_ASK_ALARM) void lineupAsker.ask();
});
chrome.runtime.onMessageExternal.addListener((message: unknown, sender, reply) => {
  void answerSite(message, sender, {
    serverUrl: async () => (await loadServerSettings(chrome.storage.local)).serverUrl,
    signedIn: async () => {
      const server = await serverNow();
      return server.ok && server.token !== "";
    },
    allowed: maySetLineups,
    openAllow: () => openSettingsWith("set-lineup"),
    set: (leagueId, order) => lineupRuns.set(leagueId, order),
  }).then(reply, () => reply(undefined));
  return true; // the answer comes later
});
