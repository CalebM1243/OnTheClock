/** The background worker itself (background.ts): who may speak to it, what it does with
 * the key, and what starts over when the settings change. The files it joins together
 * have tests of their own; this one starts the real worker on a made-up `chrome`. */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { CONSENT_KEY, CONSENT_VERSION } from "../src/extension/consent";
import { DEV_RELOAD_ALARM } from "../src/extension/dev-reload";
import { BACKGROUND_ALARM } from "../src/extension/espn-background";
import { LINEUP_ASK_ALARM } from "../src/extension/lineup-ask";
import { LEAGUES_KEY } from "../src/extension/espn-background-state";
import { LEAGUE_MESSAGE, WAIVERS_SENT } from "../src/extension/espn-league";
import {
  LEAGUE_PORT_NAME,
  NOTE_MESSAGE,
  SEEN_KEY,
  SIGN_IN_COUNT_KEY,
  SIGNED_IN,
} from "../src/extension/espn-league-note";
import { ESPN_PORT_NAME } from "../src/extension/espn-relay";
import { SHARE_MESSAGE } from "../src/extension/espn-share";
import { CHECK_MESSAGE, FRESHNESS_ALARM } from "../src/extension/freshness";
import { PAGE_HINT_KEY, PAGE_READ_KEY } from "../src/extension/page-hint";
import { PORT_NAME } from "../src/extension/protocol";

const SERVER = "https://helper.test";
const TOKEN = "otc_made_up_key";
const ME = "extension-id";
const HOME = `chrome-extension://${ME}/`;
const LEAGUE_PAGE = "https://fantasy.espn.com/football/team?leagueId=123&seasonId=2027&teamId=4";
const ESPN_DRAFT = "https://fantasy.espn.com/football/draft?leagueId=123&seasonId=2027&teamId=4";
const SLEEPER_DRAFT = "https://sleeper.com/draft/nfl/1234567890";
const FEED = `espn-${"a".repeat(32)}`;

type Listener = (...args: never[]) => unknown;

/** One of `chrome`'s events: the worker adds listeners, the test makes it happen. */
class Happening {
  readonly listeners: Listener[] = [];
  addListener = (listener: Listener): void => {
    this.listeners.push(listener);
  };
  emit(...args: unknown[]): unknown[] {
    return this.listeners.map((listener) => (listener as (...a: unknown[]) => unknown)(...args));
  }
}

/** A `chrome.storage` area that tells the worker about changes, as the browser does. */
class Area {
  readonly items: Record<string, unknown> = {};
  readonly setAccessLevel = vi.fn(() => Promise.resolve());

  constructor(
    private readonly name: string,
    private readonly changed: Happening,
  ) {}

  get = (keys: string | string[]): Promise<Record<string, unknown>> => {
    const asked = typeof keys === "string" ? [keys] : keys;
    return Promise.resolve(
      Object.fromEntries(asked.filter((k) => k in this.items).map((k) => [k, this.items[k]])),
    );
  };

  set = (items: Record<string, unknown>): Promise<void> => {
    const changes = Object.fromEntries(
      Object.entries(items).map(([key, newValue]) => [
        key,
        { oldValue: this.items[key], newValue },
      ]),
    );
    Object.assign(this.items, items);
    this.changed.emit(changes, this.name);
    return Promise.resolve();
  };
}

class Port {
  readonly said: unknown[] = [];
  readonly onMessage = new Happening();
  readonly onDisconnect = new Happening();
  readonly disconnect = vi.fn();
  postMessage = (message: unknown): void => {
    this.said.push(message);
  };

  constructor(
    readonly name: string,
    readonly sender: { id?: string; tab?: object; url?: string | undefined } | undefined,
  ) {}

  gone(): void {
    this.onDisconnect.emit(this);
  }
}

class Socket {
  static made: Socket[] = [];
  readyState = 0;
  readonly close = vi.fn();
  readonly send = vi.fn();
  constructor(readonly url: string) {
    Socket.made.push(this);
  }
}

function fakeChrome() {
  const changed = new Happening();
  return {
    storage: {
      local: new Area("local", changed),
      session: new Area("session", changed),
      onChanged: changed,
    },
    runtime: {
      id: ME,
      getURL: (path: string) => HOME + path,
      openOptionsPage: vi.fn(() => Promise.resolve()),
      reload: vi.fn(),
      onStartup: new Happening(),
      onInstalled: new Happening(),
      onConnect: new Happening(),
      onMessage: new Happening(),
      onMessageExternal: new Happening(),
    },
    permissions: {
      contains: vi.fn(() => Promise.resolve(true)),
      onAdded: new Happening(),
      onRemoved: new Happening(),
    },
    tabs: { query: vi.fn(() => Promise.resolve([])), create: vi.fn(() => Promise.resolve({})) },
    alarms: {
      get: vi.fn(() => Promise.resolve(undefined)),
      create: vi.fn(() => Promise.resolve()),
      onAlarm: new Happening(),
    },
    action: {
      setBadgeBackgroundColor: vi.fn(() => Promise.resolve()),
      setBadgeText: vi.fn(() => Promise.resolve()),
      onClicked: new Happening(),
    },
  };
}

interface Asked {
  url: string;
  init: { method?: string; headers?: Record<string, string>; body?: string } & Record<
    string,
    unknown
  >;
}

let browser: ReturnType<typeof fakeChrome>;
let asked: Asked[];
let answer: (url: string) => { status: number; body: unknown };

const settle = async (): Promise<void> => {
  for (let i = 0; i < 40; i += 1) await Promise.resolve();
};
const askedFor = (part: string): Asked[] => asked.filter(({ url }) => url.includes(part));

/** Start the worker (again), with these settings saved. */
async function start(
  saved: Record<string, unknown> = { serverUrl: SERVER, token: TOKEN },
  devBuild: string | null = null,
): Promise<void> {
  // Agreed already, as anyone using it has (consent.test.ts covers the others).
  Object.assign(
    browser.storage.local.items,
    { [CONSENT_KEY]: { version: CONSENT_VERSION } },
    saved,
  );
  vi.stubGlobal("chrome", browser);
  vi.stubGlobal("__OTC_DEV_BUILD__", devBuild);
  vi.stubGlobal("__OTC_SOURCE__", null);
  vi.stubGlobal("__OTC_EXT__", null);
  vi.resetModules();
  await import("../src/extension/background");
  await settle();
}

const inTab = (url: string) => ({ id: ME, tab: { url }, url });

/** The ports of this test: closed after it, so its worker asks nothing in the next one. */
let open: Port[] = [];

function connect(name: string, sender: Port["sender"]): Port {
  const port = new Port(name, sender);
  open.push(port);
  browser.runtime.onConnect.emit(port);
  return port;
}

/** Say something to the worker as `sender`; whether it will answer, and its answers. As in
 * Chrome, an answer that comes later is lost unless a listener said one would. */
async function say(
  message: unknown,
  sender: object,
): Promise<{ willAnswer: boolean; replies: unknown[] }> {
  const replies: unknown[] = [];
  const returned = browser.runtime.onMessage.emit(message, sender, (reply: unknown) =>
    replies.push(reply),
  );
  const atOnce = replies.length;
  await vi.waitFor(() => {
    if (returned.includes(true)) expect(replies).toHaveLength(1);
  });
  await settle();
  const heard = returned.includes(true) ? replies : replies.slice(0, atOnce);
  return { willAnswer: returned.includes(true), replies: heard };
}

const waivers = {
  kind: LEAGUE_MESSAGE,
  leagueId: "123",
  snapshot: { season: 2027, teamId: 4 },
  visit: true,
};
const espnStart = {
  kind: "espnStart",
  room: { leagueId: "123", season: "2027", teamId: 4 },
  league: { id: 123 },
  players: [],
};

beforeEach(() => {
  browser = fakeChrome();
  asked = [];
  answer = () => ({ status: 200, body: {} });
  Socket.made = [];
  vi.stubGlobal("WebSocket", Socket);
  vi.stubGlobal("fetch", (url: string, init: Asked["init"] = {}) => {
    asked.push({ url, init });
    const { status, body } = answer(url);
    return Promise.resolve({
      status,
      ok: status === 200,
      headers: { get: () => null },
      json: () => Promise.resolve(body),
      text: () => Promise.resolve(typeof body === "string" ? body : JSON.stringify(body)),
    });
  });
  vi.spyOn(console, "info").mockImplementation(() => undefined);
  vi.spyOn(console, "warn").mockImplementation(() => undefined);
});

afterEach(async () => {
  for (const port of open) port.gone();
  open = [];
  await settle();
  vi.unstubAllGlobals();
});

describe("the saved key", () => {
  it("is closed to web pages' scripts each time the worker starts", async () => {
    await start();
    expect(browser.storage.local.setAccessLevel).toHaveBeenCalledWith({
      accessLevel: "TRUSTED_CONTEXTS",
    });
    expect(browser.storage.session.setAccessLevel).not.toHaveBeenCalled();
  });
});

describe("who may open a port", () => {
  const others: [string, Port["sender"]][] = [
    ["another extension", { id: "someone-else", tab: {}, url: ESPN_DRAFT }],
    ["one of our own pages that is not in a tab", { id: ME, url: ESPN_DRAFT }],
    ["nobody we know", undefined],
  ];
  it.each(others)("turns away %s, whatever the port is called", async (_who, sender) => {
    await start();
    for (const name of [PORT_NAME, ESPN_PORT_NAME, LEAGUE_PORT_NAME]) {
      const port = connect(name, sender);
      expect(port.disconnect).toHaveBeenCalledTimes(1);
      expect(port.onMessage.listeners).toHaveLength(0);
      await settle();
      expect(port.said).toEqual([]);
    }
  });

  it("turns away a port with a name it doesn't know", async () => {
    await start();
    const port = connect("something-else", inTab(SLEEPER_DRAFT));
    expect(port.disconnect).toHaveBeenCalledTimes(1);
    expect(port.onMessage.listeners).toHaveLength(0);
  });

  it.each([
    LEAGUE_PAGE,
    "https://fantasy.espn.com.evil.test/football/draft?leagueId=1",
    "http://fantasy.espn.com/football/draft?leagueId=1",
    "https://evil.test/?https://fantasy.espn.com/football/draft",
    undefined,
  ])("takes an ESPN draft only from ESPN's draft room, not from %s", async (url) => {
    await start();
    const port = connect(ESPN_PORT_NAME, { id: ME, tab: {}, url });
    expect(port.disconnect).toHaveBeenCalledTimes(1);
    port.onMessage.emit(espnStart);
    await settle();
    expect(askedFor("/espn/")).toEqual([]);
  });

  it.each([
    ESPN_DRAFT,
    SLEEPER_DRAFT,
    "https://fantasy.espn.com.evil.test/football/team?leagueId=1",
    "https://fantasy.espn.com/basketball/team?leagueId=1",
    undefined,
  ])("says sign-ins only to ESPN league pages, not to %s", async (url) => {
    await start();
    const port = connect(LEAGUE_PORT_NAME, { id: ME, tab: {}, url });
    expect(port.disconnect).toHaveBeenCalledTimes(1);
    await settle();
    await browser.storage.local.set({ token: "otc_another_key" });
    await settle();
    expect(port.said).toEqual([]);
  });
});

describe("a draft page", () => {
  const watch = { kind: "watch", draftId: "1234567890", slot: 3 };

  it("gets its draft followed, and let go when the page closes", async () => {
    await start();
    const port = connect(PORT_NAME, inTab(SLEEPER_DRAFT));
    expect(port.disconnect).not.toHaveBeenCalled();
    port.onMessage.emit(watch);
    await vi.waitFor(() => expect(Socket.made).toHaveLength(1));
    expect(Socket.made[0]?.url).toContain("helper.test");
    expect(Socket.made[0]?.url).toContain("1234567890");
    expect(JSON.stringify(port.said)).not.toContain(TOKEN);
    port.gone();
    expect(Socket.made[0]?.close).toHaveBeenCalled();
  });

  it("starts over on the new server when another is saved", async () => {
    await start();
    const port = connect(PORT_NAME, inTab(SLEEPER_DRAFT));
    port.onMessage.emit(watch);
    await vi.waitFor(() => expect(Socket.made).toHaveLength(1));
    await browser.storage.local.set({ serverUrl: "https://other.test" });
    await vi.waitFor(() => expect(Socket.made).toHaveLength(2));
    expect(Socket.made[0]?.close).toHaveBeenCalled();
    expect(Socket.made[1]?.url).toContain("other.test");
  });

  it("starts over with a new key, and not for anything else that is saved", async () => {
    await start();
    const port = connect(PORT_NAME, inTab(SLEEPER_DRAFT));
    port.onMessage.emit(watch);
    await vi.waitFor(() => expect(Socket.made).toHaveLength(1));
    await browser.storage.local.set({ somethingElse: 1 });
    await browser.storage.session.set({ token: "not where the key is" });
    await settle();
    expect(Socket.made).toHaveLength(1);
    await browser.storage.local.set({ token: "otc_another_key" });
    await vi.waitFor(() => expect(Socket.made).toHaveLength(2));
  });

  it("goes on in Practice in a new tab, from the same draft and team", async () => {
    await start();
    const port = connect(PORT_NAME, inTab(SLEEPER_DRAFT));
    port.onMessage.emit({ kind: "openPractice", draftId: "1234567890", slot: 3 });
    await settle();
    expect(browser.tabs.create).toHaveBeenCalledWith({
      url: `${SERVER}/app/practice/?from=1234567890&slot=3`,
    });
    expect(browser.runtime.openOptionsPage).not.toHaveBeenCalled();
  });

  it("opens the settings instead when no server can be used", async () => {
    await start({ serverUrl: "", token: "" });
    const port = connect(PORT_NAME, inTab(SLEEPER_DRAFT));
    port.onMessage.emit({ kind: "openPractice", draftId: "1234567890", slot: 3 });
    await settle();
    expect(browser.tabs.create).not.toHaveBeenCalled();
    expect(browser.runtime.openOptionsPage).toHaveBeenCalledTimes(1);
  });
});

describe("an ESPN draft room", () => {
  const started = {
    feedId: FEED,
    writeKey: "k".repeat(32),
    context: { managers: [{ platformId: "4", draftSlot: 7 }] },
  };

  it("has its league sent with the key, is told its team's seat, and never sees a key", async () => {
    await start();
    answer = () => ({ status: 201, body: started });
    const port = connect(ESPN_PORT_NAME, inTab(ESPN_DRAFT));
    port.onMessage.emit(espnStart);
    await vi.waitFor(() =>
      expect(port.said).toContainEqual({ kind: "espnFeed", feedId: FEED, slot: 7 }),
    );
    const [post] = askedFor("/api/v1/espn/feeds");
    expect(post?.url.startsWith(SERVER)).toBe(true);
    expect(post?.init.headers?.Authorization).toBe(`Bearer ${TOKEN}`);
    expect(JSON.stringify(port.said)).not.toMatch(/otc_|kkkk/);
  });

  it("says goodbye to the server when the tab closes", async () => {
    await start();
    answer = () => ({ status: 201, body: started });
    const port = connect(ESPN_PORT_NAME, inTab(ESPN_DRAFT));
    port.onMessage.emit(espnStart);
    await vi.waitFor(() => expect(port.said).not.toEqual([]));
    port.gone();
    await vi.waitFor(() => expect(askedFor(`${FEED}/goodbye`)).toHaveLength(1));
  });

  it("starts its feed again on the new server when another is saved", async () => {
    await start();
    answer = () => ({ status: 201, body: started });
    const port = connect(ESPN_PORT_NAME, inTab(ESPN_DRAFT));
    port.onMessage.emit(espnStart);
    await vi.waitFor(() => expect(port.said).not.toEqual([]));
    await browser.storage.local.set({ serverUrl: "https://other.test" });
    await settle(); // at once, not at the feed's next try
    expect(askedFor("https://other.test/api/v1/espn/feeds")).not.toEqual([]);
  });
});

describe("what an ESPN league page may ask", () => {
  const requests: [string, object][] = [
    ["to send a league", waivers],
    ["to share past drafts", { kind: SHARE_MESSAGE, action: "status", leagueId: "123" }],
    [
      "whether a note is new",
      { kind: NOTE_MESSAGE, action: "first-time", leagueId: "123", season: 2027 },
    ],
    [
      "to open the league",
      { kind: NOTE_MESSAGE, action: "open-league", leagueId: "123", season: 2027 },
    ],
    [
      "to open the settings",
      { kind: NOTE_MESSAGE, action: "open-settings", leagueId: "123", season: 2027 },
    ],
  ];
  const strangers: [string, object][] = [
    ["another extension", { id: "someone-else", tab: { url: LEAGUE_PAGE }, url: LEAGUE_PAGE }],
    ["another site", { id: ME, tab: { url: "https://evil.test/football/" } }],
    [
      "a site named almost like ESPN",
      { id: ME, tab: { url: "https://fantasy.espn.com.evil.test/football/team" } },
    ],
    ["the draft room", { id: ME, tab: { url: ESPN_DRAFT }, url: ESPN_DRAFT }],
    ["no tab at all", { id: ME, url: LEAGUE_PAGE }],
  ];
  const cases = requests.flatMap(([what, message]) =>
    strangers.map(([who, sender]): [string, string, object, object] => [
      what,
      who,
      message,
      sender,
    ]),
  );

  it.each(cases)("%s: not for %s", async (_what, _who, message, sender) => {
    await start();
    asked.length = 0;
    const { willAnswer, replies } = await say(message, sender);
    expect(willAnswer).toBe(false);
    expect(replies).toEqual([]);
    expect(asked).toEqual([]);
    expect(browser.tabs.create).not.toHaveBeenCalled();
    expect(browser.runtime.openOptionsPage).not.toHaveBeenCalled();
    expect(browser.storage.local.items[SEEN_KEY]).toBeUndefined();
  });

  it("sends the league with the key, answers, and keeps it for the background reads", async () => {
    await start();
    const { replies } = await say(waivers, inTab(LEAGUE_PAGE));
    expect(replies).toEqual([WAIVERS_SENT]);
    const [post] = askedFor("/api/v1/espn/leagues/123/waivers");
    expect(post?.url.startsWith(SERVER)).toBe(true);
    expect(post?.init.headers?.Authorization).toBe(`Bearer ${TOKEN}`);
    expect(browser.storage.local.items[LEAGUES_KEY]).toEqual([
      expect.objectContaining({ leagueId: "123", season: 2027, teamId: 4 }),
    ]);
  });

  it("doesn't keep a league the server refused, or one sent before a sign-out", async () => {
    await start();
    answer = () => ({ status: 401, body: {} });
    const { replies } = await say(waivers, inTab(LEAGUE_PAGE));
    expect(replies).toEqual(["waivers: the server answered 401"]);
    expect(browser.storage.local.items[LEAGUES_KEY] ?? []).toEqual([]);

    // The person signs out while the league is on its way.
    answer = (url) => {
      if (url.includes("/waivers")) void browser.storage.local.set({ token: "" });
      return { status: 200, body: {} };
    };
    await say(waivers, inTab(LEAGUE_PAGE));
    expect(browser.storage.local.items[LEAGUES_KEY] ?? []).toEqual([]);
  });

  it("carries a share to the server with the key", async () => {
    await start();
    answer = () => ({ status: 200, body: { shared: true, seasons: ["2026"], notes: [] } });
    const { replies } = await say(
      { kind: SHARE_MESSAGE, action: "status", leagueId: "123" },
      inTab(LEAGUE_PAGE),
    );
    expect(replies).toEqual([expect.objectContaining({ ok: true, shared: true })]);
    const [ask] = askedFor("/123/");
    expect(ask?.init.headers?.Authorization).toBe(`Bearer ${TOKEN}`);
  });

  it("says once that a league is new, and opens that league's lineup or the settings", async () => {
    await start();
    const ask = (action: string) =>
      say({ kind: NOTE_MESSAGE, action, leagueId: "123", season: 2027 }, inTab(LEAGUE_PAGE));
    expect((await ask("first-time")).replies).toEqual([{ first: true, away: true, offer: false }]);
    expect((await ask("first-time")).replies).toEqual([{ first: false, away: true, offer: false }]);
    await ask("open-league");
    expect(browser.tabs.create).toHaveBeenCalledWith({
      url: `${SERVER}/app/league/#lineup/espn/123`,
    });
    expect(browser.runtime.openOptionsPage).not.toHaveBeenCalled();
    expect((await ask("open-settings")).replies).toEqual([{ first: false }]);
    expect(browser.runtime.openOptionsPage).toHaveBeenCalledTimes(1);
    // Signed out meanwhile: there is no league to open, so the settings say what to do.
    await browser.storage.local.set({ token: "", serverUrl: "nonsense" });
    await ask("open-league");
    expect(browser.runtime.openOptionsPage).toHaveBeenCalledTimes(2);
    expect(browser.tabs.create).toHaveBeenCalledTimes(1);
  });
});

describe("no cookies go to our server", () => {
  it("leaves them out of every request that carries the key", async () => {
    await start();
    await say(waivers, inTab(LEAGUE_PAGE));
    await say({ kind: SHARE_MESSAGE, action: "status", leagueId: "123" }, inTab(LEAGUE_PAGE));
    const port = connect(PORT_NAME, inTab(SLEEPER_DRAFT));
    port.onMessage.emit({ kind: "watch", draftId: "1234567890", slot: 3 });
    await vi.waitFor(() => expect(Socket.made).toHaveLength(1));
    // An ESPN draft's feed is the one request that says nothing about them (its fetch
    // can't: `EspnRelay` makes the request, and the server sets no cookie for it).
    const withKey = asked.filter(({ init }) => init.headers?.Authorization !== undefined);
    expect(withKey.length).toBeGreaterThanOrEqual(3);
    for (const { url, init } of withKey) {
      expect(init, url).toMatchObject({ credentials: "omit", cache: "no-store" });
    }
  });
});

describe("signing in and out", () => {
  it("tells the league pages that are open, and one that connects later", async () => {
    await start({ serverUrl: SERVER, token: "" });
    const open = connect(LEAGUE_PORT_NAME, inTab(LEAGUE_PAGE));
    const closed = connect(LEAGUE_PORT_NAME, inTab(LEAGUE_PAGE));
    await settle();
    expect(open.said).toEqual([{ kind: SIGNED_IN, count: 0 }]);
    closed.gone();
    await browser.storage.local.set({ token: TOKEN });
    await settle();
    expect(open.said.at(-1)).toEqual({ kind: SIGNED_IN, count: 1 });
    expect(closed.said).toEqual([{ kind: SIGNED_IN, count: 0 }]);
    expect(browser.storage.session.items[SIGN_IN_COUNT_KEY]).toBe(1);
    const late = connect(LEAGUE_PORT_NAME, inTab(LEAGUE_PAGE));
    await settle();
    expect(late.said).toEqual([{ kind: SIGNED_IN, count: 1 }]);
  });

  it("forgets the leagues and which notes were shown when the person signs out", async () => {
    await start();
    await say(waivers, inTab(LEAGUE_PAGE));
    await say(
      { kind: NOTE_MESSAGE, action: "first-time", leagueId: "123", season: 2027 },
      inTab(LEAGUE_PAGE),
    );
    expect(browser.storage.local.items[LEAGUES_KEY]).toHaveLength(1);
    expect(browser.storage.local.items[SEEN_KEY]).toEqual(["123:2027"]);
    await browser.storage.local.set({ token: "" });
    await settle();
    expect(browser.storage.local.items[LEAGUES_KEY]).toEqual([]);
    expect(browser.storage.local.items[SEEN_KEY]).toEqual([]);
  });
});

describe("the settings page", () => {
  it("opens with a welcome after a first install, not after an update", async () => {
    await start();
    browser.runtime.onInstalled.emit({ reason: "update" });
    await settle();
    expect(browser.runtime.openOptionsPage).not.toHaveBeenCalled();
    browser.runtime.onInstalled.emit({ reason: "install" });
    await settle();
    expect(browser.runtime.openOptionsPage).toHaveBeenCalledTimes(1);
    expect(browser.storage.session.items[PAGE_HINT_KEY]).toBe("welcome");
  });

  it("opens from the toolbar button knowing the page and when its league was read", async () => {
    const league = { leagueId: "123", season: 2027, teamId: 4, lastSentAt: 1_800_000_000_000 };
    await start({ serverUrl: SERVER, token: TOKEN, [LEAGUES_KEY]: [league] });
    browser.action.onClicked.emit({ url: LEAGUE_PAGE });
    await settle();
    expect(browser.storage.session.items).toMatchObject({
      [PAGE_HINT_KEY]: "espn-league",
      [PAGE_READ_KEY]: 1_800_000_000_000,
    });
    browser.action.onClicked.emit({ url: LEAGUE_PAGE.replace("123", "999") });
    await settle();
    expect(browser.storage.session.items[PAGE_READ_KEY]).toBe("never");
  });

  it("is the only page that may ask for a fresh look at the server", async () => {
    await start();
    const look = { kind: CHECK_MESSAGE };
    asked.length = 0;
    for (const sender of [
      inTab(LEAGUE_PAGE),
      { id: "someone-else", url: `${HOME}options.html` },
      { id: ME },
    ]) {
      expect((await say(look, sender)).willAnswer).toBe(false);
    }
    expect(asked).toEqual([]);
    const { replies } = await say(look, { id: ME, url: `${HOME}options.html` });
    expect(replies).toEqual(["checked"]);
    expect(askedFor("/api/v1/access")).toHaveLength(1);
  });
});

describe("the alarms", () => {
  it("are set once: the background reads and the look at the server", async () => {
    await start();
    const names = browser.alarms.create.mock.calls.map((call: unknown[]) => call[0]);
    expect(names.sort()).toEqual([BACKGROUND_ALARM, FRESHNESS_ALARM].sort());
  });

  it("read the kept leagues when it is time, unless a draft page is open", async () => {
    const league = {
      leagueId: "123",
      season: new Date().getFullYear() + 1,
      teamId: 4,
      lastVisitAt: Date.now(),
      lastSentAt: null,
      lastHistoryAt: null,
      problem: null,
    };
    await start({ serverUrl: SERVER, token: TOKEN, [LEAGUES_KEY]: [league] });
    const draft = connect(PORT_NAME, inTab(SLEEPER_DRAFT));
    browser.alarms.onAlarm.emit({ name: BACKGROUND_ALARM });
    await settle();
    expect(askedFor("espn.com")).toEqual([]);
    draft.gone();
    browser.alarms.onAlarm.emit({ name: "someone else's alarm" });
    await settle();
    expect(askedFor("espn.com")).toEqual([]);
    browser.alarms.onAlarm.emit({ name: BACKGROUND_ALARM });
    await vi.waitFor(() => expect(askedFor("espn.com")).not.toEqual([]));
  });
});

describe("a development build", () => {
  const newer = (url: string) =>
    url.startsWith(HOME) ? { status: 200, body: "newer" } : { status: 200, body: {} };

  it("never reloads itself under an open draft page, and does once it has closed", async () => {
    await start(undefined, "older");
    const draft = connect(PORT_NAME, inTab(SLEEPER_DRAFT));
    answer = newer;
    browser.alarms.onAlarm.emit({ name: DEV_RELOAD_ALARM });
    await settle();
    expect(browser.runtime.reload).not.toHaveBeenCalled();
    draft.gone();
    await vi.waitFor(() => expect(browser.runtime.reload).toHaveBeenCalledTimes(1));
  });

  it("is the only kind that looks for a newer build of itself", async () => {
    answer = newer;
    await start();
    browser.alarms.onAlarm.emit({ name: DEV_RELOAD_ALARM });
    await settle();
    expect(askedFor(HOME)).toEqual([]);
    expect(browser.runtime.reload).not.toHaveBeenCalled();
  });
});

describe("a change ordered from a phone (#2011)", () => {
  const league = { leagueId: "123", season: 2026, teamId: 3, lastSentAt: Date.now() };
  const asks = () => askedFor("/lineup-orders/next");

  it("is asked for on the five-minute alarm and its own, and not on another", async () => {
    await start({ serverUrl: SERVER, token: TOKEN, [LEAGUES_KEY]: [league] });
    browser.alarms.onAlarm.emit({ name: "someone else's alarm" });
    await settle();
    expect(asks()).toHaveLength(0);
    browser.alarms.onAlarm.emit({ name: BACKGROUND_ALARM });
    await vi.waitFor(() => expect(asks()).toHaveLength(1));
    await settle();
    answer = () => ({ status: 200, body: { order: null, again: 60 } });
    browser.alarms.onAlarm.emit({ name: LINEUP_ASK_ALARM });
    await vi.waitFor(() =>
      expect(browser.alarms.create).toHaveBeenCalledWith(LINEUP_ASK_ALARM, { delayInMinutes: 1 }),
    );
    expect(asks()).toHaveLength(2);
  });

  it("is not asked for once the box is off", async () => {
    await start({
      serverUrl: SERVER,
      token: TOKEN,
      [LEAGUES_KEY]: [league],
      espnBackgroundOn: false,
    });
    browser.alarms.onAlarm.emit({ name: LINEUP_ASK_ALARM });
    await settle();
    expect(asks()).toHaveLength(0);
  });
});

describe("our own Lineup page (#2010)", () => {
  const page = { url: `${SERVER}/app/league/`, origin: SERVER, frameId: 0, tab: {} };
  const hello = { kind: "handcuff-espn-lineup", action: "hello" };
  const order = { ...hello, action: "set", leagueId: "123", order: "a".repeat(32) };
  async function ask(message: object, sender: object): Promise<unknown> {
    const reply = vi.fn();
    browser.runtime.onMessageExternal.emit(message, sender, reply);
    await vi.waitFor(() => expect(reply).toHaveBeenCalledTimes(1));
    return reply.mock.calls[0]?.[0] as unknown;
  }

  it("is told whether a lineup may be set, and can open the box for it", async () => {
    await start();
    expect(await ask(hello, page)).toEqual({ signedIn: true, allowed: true });
    await browser.storage.local.set({ espnBackgroundOn: false });
    expect(await ask(hello, page)).toEqual({ signedIn: true, allowed: false });
    expect(await ask(order, page)).toEqual({ state: "not-allowed" });
    await ask({ ...hello, action: "allow" }, page);
    await vi.waitFor(() => expect(browser.runtime.openOptionsPage).toHaveBeenCalled());
  });

  it("is the only one answered, and nothing is asked for another site", async () => {
    await start();
    asked.length = 0;
    const evil = { ...page, url: "https://evil.test/app/", origin: "https://evil.test" };
    expect(await ask(order, evil)).toBeUndefined();
    expect(asked).toEqual([]);
  });

  it("gets nothing changed once the agreement is taken back", async () => {
    await start();
    await browser.storage.local.set({ [CONSENT_KEY]: undefined });
    asked.length = 0;
    expect(await ask(order, page)).toEqual({ state: "signed-out" });
    expect(asked).toEqual([]);
  });
});
