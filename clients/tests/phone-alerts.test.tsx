import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import { chooseLinked, pageLinks, parseDeepLink } from "../src/league/deep-link";
import { ESPN_CHOICE_KEY, loadChoice, loadPlatform, type LeagueFetch } from "../src/league/load";
import {
  ARRIVAL_MS,
  ARRIVED,
  BLOCKED,
  BLOCKED_ON_A_COMPUTER,
  NOT_ARRIVED,
  watchTest,
  keyBytes,
  pushBrowser,
  sendAlerts,
  TEST_SENT,
  withTimeout,
  type AlertsWindow,
  type Device,
  type PushBrowser,
  droppedWords,
} from "../src/league/phone-alerts";
import {
  ALMOST,
  ALMOST_UNREAD,
  CHECK_FAILED,
  ESPN_NOTE,
  NO_LEAGUE,
  UNSURE_PHONE,
  UNSURE_SAVED,
  PhoneAlerts,
  SATURDAY_NOTE,
  SETTINGS_HREF,
  SETTINGS_LINK,
} from "../src/league/PhoneAlerts";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

const KEY = "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORc";
const DEVICE: Device = {
  endpoint: "https://web.push.apple.com/abc",
  keys: { p256dh: "p", auth: "a" },
};
const ON = {
  available: true,
  reason: null,
  publicKey: KEY,
  devices: 0,
  leagues: [],
  allLeagues: null,
  allWaivers: false,
  leftOut: [],
};

/** A league as the server lists it. */
const LEAGUE = {
  platform: "sleeper",
  leagueId: "123456",
  waivers: false,
  recap: false,
  kickoff: true,
  muted: false,
};

interface Sent {
  path: string;
  body: unknown;
}

function server(status: unknown, answers: Record<string, [number, unknown]> = {}) {
  const sent: Sent[] = [];
  const fetch: LeagueFetch = (url, init) => {
    const path = url.replace("https://s/api/v1/alerts", "");
    if (init.method === "POST") sent.push({ path, body: JSON.parse(init.body ?? "null") });
    const [code, body] =
      answers[path] ??
      (path === "/devices/check" ? [200, { kept: true }] : [200, path === "" ? status : {}]);
    return Promise.resolve({ status: code, json: () => Promise.resolve(body) });
  };
  return { fetch, sent };
}

function browser(over: Partial<PushBrowser> = {}): PushBrowser {
  return {
    ios: false,
    installed: false,
    supported: true,
    blocked: () => false,
    current: () => Promise.resolve(null),
    subscribe: () => Promise.resolve(DEVICE),
    onTestArrived: () => () => undefined,
    unsubscribe: () => Promise.resolve(),
    ...over,
  };
}

function card(
  fetch: LeagueFetch,
  push: PushBrowser,
  platform: "sleeper" | "espn" = "sleeper",
  token = "t",
) {
  return render(
    <PhoneAlerts
      serverUrl="https://s"
      fetch={fetch}
      token={token}
      browser={push}
      platform={platform}
      leagueId="123456"
      username="me"
    />,
  );
}

describe("the phone alerts card", () => {
  it("turns this phone on, sends a test and turns it off", async () => {
    const { fetch, sent } = server(ON);
    let held: Device | null = null;
    const unsubscribe = vi.fn(() => {
      held = null;
      return Promise.resolve();
    });
    card(
      fetch,
      browser({
        current: () => Promise.resolve(held),
        subscribe: () => {
          held = DEVICE;
          return Promise.resolve(DEVICE);
        },
        unsubscribe,
      }),
    );
    const press = async (words: string): Promise<void> => {
      const button = await screen.findByText(words);
      button.focus();
      fireEvent.click(button);
    };
    // Each goes away once it has worked: the keyboard goes on from the card's heading.
    const onHeading = () =>
      waitFor(() => expect(document.activeElement?.textContent).toBe("Phone alerts"));
    await press("Turn on alerts");
    const testButton = await screen.findByText<HTMLButtonElement>("Send a test alert");
    await onHeading();
    await waitFor(() => expect(testButton.disabled).toBe(false));
    fireEvent.click(testButton);
    await screen.findByText(TEST_SENT);
    await press("Turn off");
    await screen.findByText("Turn on alerts");
    await onHeading();
    expect(unsubscribe).toHaveBeenCalled();
    // One tap on "Turn on alerts" also switches on alerts for every league.
    expect(sent.map((s) => s.path)).toEqual([
      "/devices",
      "/devices/check",
      "/all",
      "/devices/check",
      "/test",
      "/devices/remove",
    ]);
    expect(sent[2]?.body).toMatchObject({ on: true, waivers: false });
    expect(sent[0]?.body).toEqual(DEVICE);
  });

  it("says when a phone was dropped, on the phone that is off and one still on", async () => {
    const words = droppedWords(1_800_000_000);
    expect(words).toMatch(/^Alerts to one of your phones stopped on Jan 1\d\. Turn them on/);
    const off = card(server({ ...ON, droppedAt: 1_800_000_000 }).fetch, browser());
    await screen.findByText("Turn on alerts");
    expect(screen.getByText(words)).toBeTruthy();
    off.unmount();
    const { fetch } = server({ ...ON, droppedAt: 1_800_000_000, leagues: [LEAGUE] });
    card(fetch, browser({ current: () => Promise.resolve(DEVICE) }));
    await screen.findByText("Send a test alert");
    expect(screen.getByText(words)).toBeTruthy();
  });

  it("offers to turn on again when the test finds the phone was dropped", async () => {
    const said = "This phone stopped accepting alerts. Turn them on again.";
    const answers: Record<string, [number, unknown]> = { "/test": [404, { detail: said }] };
    const { fetch } = server(ON, answers);
    const subscribe = vi.fn(() => Promise.resolve(DEVICE));
    card(fetch, browser({ current: () => Promise.resolve(DEVICE), subscribe }));
    const test = await screen.findByText("Send a test alert");
    answers["/devices/check"] = [200, { kept: false }];
    fireEvent.click(test);
    const again = await screen.findByText("Turn on alerts");
    expect(screen.getByText(said)).toBeTruthy();
    fireEvent.click(again);
    await waitFor(() => expect(subscribe).toHaveBeenCalledWith(KEY, true));
  });

  it("shows the Home Screen steps on an iPhone that hasn't installed the page", async () => {
    card(server(ON).fetch, browser({ ios: true, supported: false }));
    await screen.findByText(/Add to Home Screen/);
    expect(screen.queryByText("Turn on alerts")).toBeNull();
  });

  it.each([
    ["", "If it asks, sign in once there."],
    ["t", "Enter your key once more in the app."],
  ])(
    "tells an iPhone what to do in the app (key %j), and puts no key in a cookie",
    async (key, words) => {
      const written: string[] = [];
      vi.spyOn(document, "cookie", "set").mockImplementation((line) => void written.push(line));
      card(server(ON).fetch, browser({ ios: true, supported: false }), "espn", key);
      await screen.findByText(/only sends alerts to apps on your Home Screen/);
      expect(document.body.textContent).toContain("Sign in first, then add it");
      expect(document.body.textContent).toContain(words);
      await waitFor(() => expect(written).toHaveLength(1));
      expect(written[0]).toContain("otc_carry=lineup%2Fespn%2F123456;");
    },
  );

  it("keeps no league where there are no steps to show", async () => {
    const written = vi.spyOn(document, "cookie", "set");
    card(server(ON).fetch, browser({ ios: true, installed: true }));
    await screen.findByRole("button", { name: "Turn on alerts" });
    card(server(ON).fetch, browser());
    expect(written).not.toHaveBeenCalled();
  });

  it("offers the switch once the iPhone page is installed", async () => {
    card(server(ON).fetch, browser({ ios: true, installed: true }));
    await screen.findByText("Turn on alerts");
  });

  it("says why when the server or the browser can't", async () => {
    const off = { available: false, reason: "Sign in first.", publicKey: null, devices: 0 };
    card(server(off).fetch, browser());
    await screen.findByText("Sign in first.");
    cleanup();
    card(server(ON).fetch, browser({ supported: false }));
    await screen.findByText(/can't receive alerts/);
  });

  it("shows nothing while the server won't say", async () => {
    const answered = vi.fn(() => Promise.resolve({ status: 401, json: () => Promise.resolve({}) }));
    const { container } = card(answered, browser());
    await waitFor(() => expect(answered).toHaveBeenCalled());
    await new Promise((done) => setTimeout(done, 0));
    expect(container.textContent).toBe("");
  });

  it.each([
    ["a phone", true, BLOCKED],
    ["a computer", false, BLOCKED_ON_A_COMPUTER],
  ])("says how to unblock when permission is refused on %s", async (_name, touch, words) => {
    vi.stubGlobal("matchMedia", () => ({
      matches: touch,
      addEventListener: () => {},
      removeEventListener: () => {},
    }));
    card(
      server(ON).fetch,
      browser({ subscribe: () => Promise.resolve(null), blocked: () => true }),
    );
    fireEvent.click(await screen.findByText("Turn on alerts"));
    await screen.findByText(words);
    vi.unstubAllGlobals();
  });

  it("shows the server's words when it refuses, and stays off", async () => {
    const { fetch } = server(ON, { "/devices": [422, { detail: "Not a push address." }] });
    card(fetch, browser());
    fireEvent.click(await screen.findByText("Turn on alerts"));
    await screen.findByText("Not a push address.");
    expect(screen.getByText("Turn on alerts")).toBeTruthy();
  });

  it("reports a browser that fails, and keeps the phone on when removing fails", async () => {
    card(server(ON).fetch, browser({ subscribe: () => Promise.reject(new Error("no")) }));
    fireEvent.click(await screen.findByText("Turn on alerts"));
    await screen.findByText(/couldn't turn alerts on/);
    cleanup();
    const { fetch } = server(ON, { "/devices/remove": [503, { detail: "Later." }] });
    card(fetch, browser({ current: () => Promise.resolve(DEVICE) }));
    fireEvent.click(await screen.findByText("Turn off"));
    await screen.findByText("Later.");
    expect(screen.getByText("Send a test alert")).toBeTruthy();
  });
});

/** The `n`th league change has been sent and the box is free again (not busy). */
async function saved(sent: { path: string }[], n: number, box: HTMLElement): Promise<void> {
  await waitFor(() => expect(sent.filter((p) => p.path === "/leagues")).toHaveLength(n));
  await screen.findByText("Saved.");
  await waitFor(() => expect(box.getAttribute("aria-disabled")).toBeNull());
}

describe("alerts before kickoff for the league shown", () => {
  const held = browser({ current: () => Promise.resolve(DEVICE) });
  const box = () => screen.findByRole<HTMLInputElement>("checkbox", { name: /before kickoff/ });

  it("turns them on and off", async () => {
    const { timeZone } = Intl.DateTimeFormat().resolvedOptions();
    const { fetch, sent } = server(ON);
    card(fetch, held);
    const check = await box();
    expect(check.checked).toBe(false);
    fireEvent.click(check);
    await saved(sent, 1, check);
    expect(check.checked).toBe(true);
    fireEvent.click(check);
    await saved(sent, 2, check);
    expect(sent.filter((s) => s.path === "/leagues").map((s) => s.body)).toEqual([
      {
        platform: "sleeper",
        leagueId: "123456",
        username: "me",
        timeZone,
        on: true,
        kickoff: true,
      },
      {
        platform: "sleeper",
        leagueId: "123456",
        username: "me",
        timeZone,
        on: false,
        kickoff: false,
      },
    ]);
  });

  it("keeps the league's other alerts when the kickoff ones go", async () => {
    for (const other of ["waivers", "recap"] as const) {
      const { fetch, sent } = server({ ...ON, leagues: [{ ...LEAGUE, [other]: true }] });
      card(fetch, held);
      const check = await box();
      fireEvent.click(check);
      await saved(sent, 1, check);
      // The server keeps waivers and the recap: they aren't named.
      expect(sent.at(-1)?.body).toEqual({
        platform: "sleeper",
        leagueId: "123456",
        username: "me",
        timeZone: expect.any(String),
        on: true,
        kickoff: false,
      });
      expect(screen.queryByText(NO_LEAGUE)).toBeNull();
      cleanup();
    }
  });

  it("shows a league left out, or with kickoff alerts off, as unticked", async () => {
    for (const off of [{ muted: true }, { kickoff: false }]) {
      card(server({ ...ON, leagues: [{ ...LEAGUE, ...off }] }).fetch, held);
      expect((await box()).checked).toBe(false);
      cleanup();
    }
  });

  it("links to the other choices on the account page", async () => {
    card(server(ON).fetch, held);
    const link = await screen.findByRole("link", { name: SETTINGS_LINK });
    expect(link.getAttribute("href")).toBe(SETTINGS_HREF);
  });

  it("shows a league that is on, and stays as it was when the server refuses", async () => {
    const on = { ...ON, leagues: [LEAGUE] };
    const { fetch } = server(on, { "/leagues": [409, { detail: "Too many." }] });
    card(fetch, held);
    const check = await screen.findByRole<HTMLInputElement>("checkbox", {
      name: /before kickoff/,
    });
    expect(check.checked).toBe(true);
    fireEvent.click(check);
    await screen.findByText("Too many.");
    const kickoffs = screen.getByRole<HTMLInputElement>("checkbox", { name: /before kickoff/ });
    expect(kickoffs.checked).toBe(true);
  });

  it("says a Saturday evening message comes too, only for a league that is on", async () => {
    const on = { ...ON, leagues: [LEAGUE] };
    card(server(on).fetch, held);
    await screen.findByRole("checkbox", { name: /before kickoff/ });
    expect(screen.getByText(SATURDAY_NOTE)).toBeTruthy();
    cleanup();
    card(server(ON).fetch, held);
    expect((await box()).checked).toBe(false);
    expect(screen.queryByText(SATURDAY_NOTE)).toBeNull();
  });

  it("says it too when the one switch for all leagues is on, and not when it is off", async () => {
    card(server({ ...ON, allLeagues: true }).fetch, held);
    await box();
    expect(screen.getByText(SATURDAY_NOTE)).toBeTruthy();
    cleanup();
    card(server({ ...ON, allLeagues: false }).fetch, held);
    await box();
    expect(screen.queryByText(SATURDAY_NOTE)).toBeNull();
  });

  it("says what ESPN alerts are checked against", async () => {
    card(server(ON).fetch, held, "espn");
    expect((await box()).checked).toBe(false);
    expect(screen.getByText(ESPN_NOTE)).toBeTruthy();
  });
});

describe("the calls", () => {
  it("give up on a browser or a server that never answers", async () => {
    await expect(withTimeout(new Promise(() => undefined), 5)).rejects.toThrow();
    const never: LeagueFetch = () => new Promise(() => undefined);
    expect(await sendAlerts(never, "https://s", "", "test", {}, 5)).toMatch(/We can't connect/);
  });
});

function fakeWindow(userAgent: string, over: Record<string, unknown> = {}) {
  const key = keyBytes(KEY).buffer;
  let subscription: unknown = null;
  const unsubscribed = vi.fn(() => {
    subscription = null;
    return Promise.resolve(true);
  });
  const made = (applicationServerKey: ArrayBuffer) => ({
    options: { applicationServerKey },
    toJSON: () => DEVICE,
    unsubscribe: unsubscribed,
  });
  const registration = {
    pushManager: {
      getSubscription: () => Promise.resolve(subscription),
      subscribe: (options: { applicationServerKey: Uint8Array<ArrayBuffer> }) => {
        subscription = made(options.applicationServerKey.buffer);
        return Promise.resolve(subscription);
      },
    },
  };
  const serviceWorker = {
    register: vi.fn(() => Promise.resolve(registration)),
    ready: Promise.resolve(registration),
    getRegistration: () => Promise.resolve(registration),
  };
  const notification = {
    permission: "default" as NotificationPermission,
    requestPermission: () => Promise.resolve("granted" as NotificationPermission),
  };
  const win = {
    navigator: { userAgent, maxTouchPoints: 0, serviceWorker },
    Notification: notification,
    PushManager: {},
    matchMedia: () => ({ matches: false }),
    ...over,
  } as unknown as AlertsWindow;
  return {
    win,
    serviceWorker,
    notification,
    unsubscribed,
    hold: (other: ArrayBuffer = key) => {
      subscription = made(other);
    },
  };
}

describe("the browser", () => {
  it("knows an iPhone and an iPad, and an installed page", () => {
    expect(pushBrowser(fakeWindow("Mozilla (iPhone)").win).ios).toBe(true);
    const ipad = fakeWindow("Mozilla (Macintosh)").win;
    expect(pushBrowser(ipad).ios).toBe(false);
    (ipad.navigator as { maxTouchPoints: number }).maxTouchPoints = 5;
    expect(pushBrowser(ipad).ios).toBe(true);
    const installed = fakeWindow("x", { matchMedia: () => ({ matches: true }) }).win;
    expect(pushBrowser(installed).installed).toBe(true);
    expect(pushBrowser(fakeWindow("x").win).installed).toBe(false);
    expect(pushBrowser(fakeWindow("x", { PushManager: undefined }).win).supported).toBe(false);
  });

  it("subscribes under the server's key and replaces one made under another", async () => {
    const fake = fakeWindow("x");
    const push = pushBrowser(fake.win);
    expect(await push.current(KEY)).toBeNull();
    fake.hold(new Uint8Array([1, 2, 3]).buffer);
    expect(await push.current(KEY)).toBeNull();
    expect(await push.subscribe(KEY)).toEqual(DEVICE);
    expect(fake.unsubscribed).toHaveBeenCalledTimes(1);
    expect(fake.serviceWorker.register).toHaveBeenCalledWith("../sw.js", { scope: "../" });
    expect(await push.current(KEY)).toEqual(DEVICE);
    await push.unsubscribe();
    expect(await push.current(KEY)).toBeNull();
  });

  it("makes a new address over one the server doesn't keep, and only then", async () => {
    const fake = fakeWindow("x");
    const push = pushBrowser(fake.win);
    fake.hold();
    expect(await push.subscribe(KEY)).toEqual(DEVICE);
    expect(fake.unsubscribed).not.toHaveBeenCalled();
    expect(await push.subscribe(KEY, true)).toEqual(DEVICE);
    expect(fake.unsubscribed).toHaveBeenCalledTimes(1);
  });

  it("subscribes nothing without permission", async () => {
    const fake = fakeWindow("x");
    fake.notification.requestPermission = () => Promise.resolve("denied");
    const push = pushBrowser(fake.win);
    expect(await push.subscribe(KEY)).toBeNull();
    expect(fake.serviceWorker.register).not.toHaveBeenCalled();
    fake.notification.permission = "denied";
    expect(push.blocked()).toBe(true);
  });

  it("does nothing where there are no notifications", async () => {
    const win = { navigator: { userAgent: "x" }, matchMedia: () => ({ matches: false }) };
    const push = pushBrowser(win);
    expect(push.supported).toBe(false);
    expect(await push.subscribe(KEY)).toBeNull();
    await push.unsubscribe();
  });
});

function store() {
  const kept = new Map<string, string>();
  return {
    getItem: (k: string) => kept.get(k) ?? null,
    setItem: (k: string, v: string) => void kept.set(k, v),
  };
}

describe("the address a tapped alert opens", () => {
  it("chooses the linked league", () => {
    const sleeper = store();
    const link = parseDeepLink("#lineup/sleeper/123456789/some_user");
    expect(link).not.toBeNull();
    chooseLinked(sleeper, link!);
    expect(loadPlatform(sleeper)).toBe("sleeper");
    expect(loadChoice(sleeper)).toEqual({ leagueId: "123456789", username: "some_user" });
    const espn = store();
    chooseLinked(espn, parseDeepLink("#lineup/espn/4567")!);
    expect(loadPlatform(espn)).toBe("espn");
    expect(espn.getItem(ESPN_CHOICE_KEY)).toBe("4567");
  });

  it("changes nothing it can't read", () => {
    expect(parseDeepLink("#trades")).toBeNull();
    const waivers = parseDeepLink("#waivers/sleeper/123456789/some_user");
    expect(waivers).toMatchObject({ tab: "waivers", leagueId: "123456789" });
    for (const hash of ["#lineup", "#lineup/other/1", "#lineup/sleeper/x/y"]) {
      const kept = store();
      chooseLinked(kept, parseDeepLink(hash)!);
      expect(loadChoice(kept)).toBeNull();
    }
    const kept = store();
    chooseLinked(kept, parseDeepLink("#lineup/sleeper/123456789/bad name")!);
    chooseLinked(kept, parseDeepLink("#lineup/espn/nope")!);
    expect(loadChoice(kept)).toBeNull();
    expect(kept.getItem(ESPN_CHOICE_KEY)).toBeNull();
  });

  it("arrives from the address bar and from the service worker, once each", () => {
    const listeners = new Map<string, (event?: unknown) => void>();
    const location = {
      hash: "#lineup",
      href: "https://s/app/league/",
      pathname: "/app/league/",
      search: "",
    };
    const page = {
      location,
      history: { state: null, replaceState: vi.fn() },
      addEventListener: (type: string, f: () => void) => void listeners.set(type, f),
      removeEventListener: (type: string) => void listeners.delete(type),
    };
    const workers = {
      addEventListener: page.addEventListener,
      removeEventListener: page.removeEventListener,
      startMessages: vi.fn(),
    } as unknown as ServiceWorkerContainer;
    const open = vi.fn();
    const stop = pageLinks(page, workers)(open);
    expect(open).toHaveBeenLastCalledWith("#lineup");
    expect(page.history.replaceState).toHaveBeenCalledWith(null, "", "/app/league/");
    location.hash = "#lineup/espn/1";
    listeners.get("hashchange")?.();
    expect(open).toHaveBeenLastCalledWith("#lineup/espn/1");
    listeners.get("message")?.({
      data: { type: "ontheclock-open", url: "https://s/app/league/#lineup/espn/2" },
    });
    expect(open).toHaveBeenLastCalledWith("#lineup/espn/2");
    listeners.get("message")?.({ data: { type: "other" } });
    expect(open).toHaveBeenCalledTimes(3);
    stop();
    expect(listeners.size).toBe(0);
  });
});

describe("the first switch for all leagues fails", () => {
  it("says so, and the phone stays on", async () => {
    const { fetch } = server(ON, { "/all": [422, { detail: "Sleeper is slow." }] });
    let held: Device | null = null;
    card(
      fetch,
      browser({
        current: () => Promise.resolve(held),
        subscribe: () => {
          held = DEVICE;
          return Promise.resolve(DEVICE);
        },
      }),
    );
    fireEvent.click(await screen.findByText("Turn on alerts"));
    await screen.findByText("Sleeper is slow.");
    expect(screen.getByText("Send a test alert")).toBeTruthy();
  });
});

/** A server that keeps what it is told, and loses chosen calls (a weak signal). */
function weak() {
  const held = { device: true, all: null as boolean | null, leagues: [] as unknown[] };
  const seen: string[] = [];
  /** path (or "GET") -> how: the request never arrived, or its answer never came back. */
  const lose = new Map<string, { how: "request" | "answer"; times: number }>();
  const fetch: LeagueFetch = (url, init) => {
    const path = url.replace("https://s/api/v1/alerts", "");
    const key = init.method === "POST" ? path : "GET";
    seen.push(`${init.method ?? "GET"} ${path}`);
    const lost = lose.get(key);
    const drop = lost !== undefined && lost.times > 0;
    if (drop) lost.times -= 1;
    if (drop && lost.how === "request") return Promise.reject(new Error("lost"));
    const body = init.method === "POST" ? JSON.parse(init.body ?? "null") : null;
    if (key === "/devices") held.device = true;
    if (key === "/devices/remove") held.device = false;
    if (key === "/all") held.all = (body as { on: boolean }).on;
    if (key === "/leagues") {
      const b = body as { on: boolean; kickoff: boolean; platform: string; leagueId: string };
      held.leagues = b.on
        ? [{ ...LEAGUE, platform: b.platform, leagueId: b.leagueId, kickoff: b.kickoff }]
        : [];
    }
    if (drop) return Promise.reject(new Error("lost"));
    if (key === "/devices/check") {
      const kept = held.device;
      return Promise.resolve({ status: 200, json: () => Promise.resolve({ kept }) });
    }
    const status = {
      ...ON,
      devices: held.device ? 1 : 0,
      allLeagues: held.all,
      leagues: held.leagues,
    };
    return Promise.resolve({
      status: 200,
      json: () => Promise.resolve(init.method === "POST" ? {} : status),
    });
  };
  return { fetch, seen, held, lose };
}

/** Tap a button once the card is done with the last change (it is greyed until then). */
async function tap(name: string): Promise<void> {
  const button = await screen.findByText<HTMLButtonElement>(name);
  await waitFor(() => expect(button.disabled).toBe(false));
  fireEvent.click(button);
}

/** A phone that can be turned on and off, like the real browser. */
function phone(start: Device | null = null) {
  let held = start;
  return browser({
    current: () => Promise.resolve(held),
    subscribe: () => Promise.resolve((held = DEVICE)),
    unsubscribe: () => {
      held = null;
      return Promise.resolve();
    },
  });
}

describe("off on all phones holds", () => {
  it("opening the card never saves this phone, and shows Turn on alerts until a tap", async () => {
    const s = weak();
    s.held.device = false;
    card(s.fetch, phone(DEVICE));
    await screen.findByText("Turn on alerts");
    expect(s.seen).toEqual(["GET ", "POST /devices/check"]);
    await tap("Turn on alerts");
    await screen.findByText("Send a test alert");
    expect(s.seen).toContain("POST /devices");
  });
});

describe("alerts on a weak signal", () => {
  const modes = ["request", "answer"] as const;

  it("opening: a lost status read never hides the card, Try again reads it", async () => {
    for (const how of modes) {
      const s = weak();
      s.lose.set("GET", { how, times: 1 });
      card(s.fetch, phone(DEVICE));
      await screen.findByText(CHECK_FAILED);
      await tap("Try again");
      await screen.findByText(NO_LEAGUE);
      expect(screen.queryByText(CHECK_FAILED)).toBeNull();
      cleanup();
    }
  });

  it("opening: a lost check of this phone doesn't read as off", async () => {
    for (const how of modes) {
      const s = weak();
      s.lose.set("/devices/check", { how, times: 1 });
      card(s.fetch, phone(DEVICE));
      await screen.findByText(UNSURE_PHONE);
      expect(screen.queryByText("Turn on alerts")).toBeNull();
      await tap("Try again");
      await screen.findByText(NO_LEAGUE);
      cleanup();
    }
  });

  it("turning on: a lost status read after saving the phone says almost done, Finish chooses", async () => {
    for (const how of modes) {
      const s = weak();
      // Lose the read that follows the phone being saved (the second GET).
      let reads = 0;
      const inner = s.fetch;
      const fetch: LeagueFetch = (url, init) => {
        if (init.method !== "POST" && ++reads === 2) {
          s.lose.set("GET", { how, times: 1 });
        }
        return inner(url, init);
      };
      card(fetch, phone());
      fireEvent.click(await screen.findByText("Turn on alerts"));
      await screen.findByText(ALMOST);
      expect(s.held.device).toBe(true);
      expect(s.held.all).toBeNull();
      await tap("Alert me for my leagues");
      await screen.findByText("Alerts are on for this phone.");
      expect(s.held.all).toBe(true);
      cleanup();
    }
  });

  it("turning on: a lost 'all my leagues' call says almost done, Finish chooses", async () => {
    for (const how of modes) {
      const s = weak();
      s.lose.set("/all", { how, times: 1 });
      card(s.fetch, phone());
      fireEvent.click(await screen.findByText("Turn on alerts"));
      await screen.findByText(ALMOST);
      await screen.findByText(/We can't connect/);
      const finish = screen.getByText<HTMLButtonElement>("Alert me for my leagues");
      await waitFor(() => expect(finish.disabled).toBe(false));
      fireEvent.click(finish);
      await screen.findByText("Alerts are on for this phone.");
      expect(s.held.all).toBe(true);
      cleanup();
    }
  });

  it("says on every visit when the phone is on and no league is chosen", async () => {
    const s = weak();
    s.held.device = true;
    card(s.fetch, phone(DEVICE));
    await screen.findByText(NO_LEAGUE);
    cleanup();
    s.held.all = false;
    card(s.fetch, phone(DEVICE));
    await screen.findByText(NO_LEAGUE);
    cleanup();
    // "All my leagues" on, even with an empty list, or a league watched: not this case.
    s.held.all = true;
    card(s.fetch, phone(DEVICE));
    await screen.findByText("Alerts are on for this phone.");
    cleanup();
    s.held.all = false;
    s.held.leagues = [{ ...LEAGUE, platform: "espn", leagueId: "9" }];
    card(s.fetch, phone(DEVICE));
    await screen.findByText("Alerts are on for this phone.");
  });

  it("turning off: a lost answer still ends with this phone off", async () => {
    for (const how of modes) {
      const s = weak();
      s.lose.set("/devices/remove", { how, times: 1 });
      card(s.fetch, phone(DEVICE));
      fireEvent.click(await screen.findByText("Turn off"));
      await screen.findByText("Turn on alerts");
      cleanup();
    }
  });

  it("a box whose answer is lost shows what the server really holds", async () => {
    for (const how of modes) {
      const s = weak();
      s.held.all = false;
      s.lose.set("/leagues", { how, times: 1 });
      card(s.fetch, phone(DEVICE));
      const box = await screen.findByRole<HTMLInputElement>("checkbox", { name: /before kickoff/ });
      fireEvent.click(box);
      await waitFor(() => expect(box.disabled).toBe(false));
      // Request lost: nothing saved, the box goes back. Answer lost: saved, the box stays.
      await waitFor(() => expect(box.checked).toBe(how === "answer"));
      expect(screen.queryByText(UNSURE_SAVED)).toBeNull();
      cleanup();
    }
  });

  it("says it can't tell when the status can't be read either, and Try again reads it", async () => {
    const s = weak();
    s.held.all = false;
    card(s.fetch, phone(DEVICE));
    const box = await screen.findByRole<HTMLInputElement>("checkbox", { name: /before kickoff/ });
    s.lose.set("/leagues", { how: "answer", times: 1 });
    s.lose.set("GET", { how: "request", times: 1 });
    fireEvent.click(box);
    await screen.findByText(UNSURE_SAVED);
    await tap("Try again");
    await waitFor(() => expect(screen.queryByText(UNSURE_SAVED)).toBeNull());
    expect(screen.getByRole<HTMLInputElement>("checkbox", { name: /before kickoff/ }).checked).toBe(
      true,
    );
  });

  it("says Saving… next to the box until the answer is in", async () => {
    const s = weak();
    s.held.all = false;
    let release: () => void = () => undefined;
    const gate = new Promise<void>((done) => (release = done));
    const slow: LeagueFetch = async (url, init) => {
      if (url.endsWith("/leagues")) await gate;
      return s.fetch(url, init);
    };
    card(slow, phone(DEVICE));
    const box = await screen.findByRole<HTMLInputElement>("checkbox", { name: /before kickoff/ });
    fireEvent.click(box);
    await screen.findByText("Saving…");
    release();
    await waitFor(() => expect(screen.queryByText("Saving…")).toBeNull());
    expect(box.checked).toBe(true);
  });

  it("changes nothing and sends nothing extra on a good connection", async () => {
    const s = weak();
    s.held.all = true;
    card(s.fetch, phone(DEVICE));
    await screen.findByText("Alerts are on for this phone.");
    expect(s.seen).toEqual(["GET ", "POST /devices/check"]);
    expect(screen.queryByText("Try again")).toBeNull();
    expect(screen.queryByText("Alert me for my leagues")).toBeNull();
  });
});

describe("alerts card: review findings", () => {
  const modes = ["request", "answer"] as const;

  it("unticking the only league says no league is chosen, without another request", async () => {
    const s = weak();
    s.held.all = false;
    s.held.leagues = [LEAGUE];
    card(s.fetch, phone(DEVICE));
    const box = await screen.findByRole<HTMLInputElement>("checkbox", { name: /before kickoff/ });
    expect(screen.getByText("Alerts are on for this phone.")).toBeTruthy();
    const before = s.seen.length;
    fireEvent.click(box);
    await screen.findByText(NO_LEAGUE);
    expect(s.seen.length).toBe(before + 1);
  });

  it("unticking this league keeps 'on' when another league is watched", async () => {
    const s = weak();
    s.held.all = false;
    s.held.leagues = [LEAGUE, { ...LEAGUE, platform: "espn", leagueId: "9" }];
    card(s.fetch, phone(DEVICE));
    const box = await screen.findByRole<HTMLInputElement>("checkbox", { name: /before kickoff/ });
    fireEvent.click(box);
    await waitFor(() => expect(box.disabled).toBe(false));
    expect(screen.getByText("Alerts are on for this phone.")).toBeTruthy();
  });

  it("treats a 502 or 504 without a reason as no answer, and reads the status back", async () => {
    for (const code of [502, 504]) {
      const s = weak();
      s.held.all = false;
      const inner = s.fetch;
      let cut = true;
      const fetch: LeagueFetch = async (url, init) => {
        const answer = await inner(url, init);
        if (cut && url.endsWith("/leagues")) {
          cut = false;
          return { status: code, json: () => Promise.reject(new Error("html")) };
        }
        return answer;
      };
      card(fetch, phone(DEVICE));
      const box = await screen.findByRole<HTMLInputElement>("checkbox", {
        name: /before kickoff/,
      });
      fireEvent.click(box);
      await waitFor(() => expect(box.disabled).toBe(false));
      // The server saved it: the box shows what is really held.
      await waitFor(() => expect(box.checked).toBe(true));
      expect(screen.queryByText(NO_LEAGUE)).toBeNull();
      cleanup();
    }
    // A refusal with its reason stays as it is.
    const refuse = server(ON, { "/leagues": [502, { detail: "Too many." }] });
    card(refuse.fetch, phone(DEVICE));
    fireEvent.click(await screen.findByRole("checkbox", { name: /before kickoff/ }));
    await screen.findByText("Too many.");
  });

  it("a lost status read while turning on never switches on every league", async () => {
    for (const how of modes) {
      const s = weak();
      s.held.leagues = [{ ...LEAGUE, platform: "espn", leagueId: "9" }];
      let reads = 0;
      const inner = s.fetch;
      const fetch: LeagueFetch = (url, init) => {
        if (init.method !== "POST" && ++reads === 2) s.lose.set("GET", { how, times: 1 });
        return inner(url, init);
      };
      card(fetch, phone());
      fireEvent.click(await screen.findByText("Turn on alerts"));
      await screen.findByText(ALMOST);
      await tap("Alert me for my leagues");
      await screen.findByText("Alerts are on for this phone.");
      expect(s.held.all).toBeNull();
      cleanup();
    }
  });

  it("shows the server's reason when opening was refused with one", async () => {
    const { fetch } = server(ON, { "/devices/check": [503, { detail: "Alerts are paused." }] });
    card(fetch, phone(DEVICE));
    await screen.findByText(UNSURE_PHONE);
    await screen.findByText("Alerts are paused.");
    expect(screen.queryByText("Turn on alerts")).toBeNull();
  });
});

describe("alerts card: what each guard is for", () => {
  it("turning on again with this league already chosen leaves 'all my leagues' alone", async () => {
    const s = weak();
    s.held.leagues = [LEAGUE];
    card(s.fetch, phone());
    fireEvent.click(await screen.findByText("Turn on alerts"));
    await screen.findByText("Alerts are on for this phone.");
    expect(s.held.all).toBeNull();
  });

  it("turning on again after 'all my leagues' was switched off by hand leaves it off", async () => {
    const s = weak();
    s.held.all = false;
    card(s.fetch, phone());
    fireEvent.click(await screen.findByText("Turn on alerts"));
    await screen.findByText(NO_LEAGUE);
    expect(s.held.all).toBe(false);
  });

  it("an unread status while turning on says which leagues couldn't be read", async () => {
    const s = weak();
    let reads = 0;
    const inner = s.fetch;
    const fetch: LeagueFetch = (url, init) => {
      if (init.method !== "POST" && ++reads === 2) s.lose.set("GET", { how: "request", times: 1 });
      return inner(url, init);
    };
    card(fetch, phone());
    fireEvent.click(await screen.findByText("Turn on alerts"));
    await screen.findByText(ALMOST_UNREAD);
    expect(screen.queryByText(UNSURE_SAVED)).toBeNull();
  });

  it("a change that goes through takes the old Try again away", async () => {
    const s = weak();
    s.held.all = false;
    card(s.fetch, phone(DEVICE));
    const box = await screen.findByRole<HTMLInputElement>("checkbox", { name: /before kickoff/ });
    s.lose.set("/leagues", { how: "answer", times: 1 });
    s.lose.set("GET", { how: "request", times: 1 });
    fireEvent.click(box);
    await screen.findByText("Try again");
    await waitFor(() => expect(box.getAttribute("aria-disabled")).toBeNull());
    fireEvent.click(box);
    await waitFor(() => expect(screen.queryByText("Try again")).toBeNull());
    expect(screen.queryByText(UNSURE_SAVED)).toBeNull();
  });
});

describe("keyboard focus while a change saves", () => {
  function gated(answers: Record<string, [number, unknown]> = {}) {
    const s = server(ON, answers);
    let release: () => void = () => undefined;
    const gate = new Promise<void>((done) => (release = done));
    const fetch: LeagueFetch = async (url, init) => {
      if (url.endsWith("/leagues") && init.method === "POST") await gate;
      return s.fetch(url, init);
    };
    return { fetch, sent: s.sent, release };
  }
  const leagueSaves = (sent: { path: string }[]) => sent.filter((p) => p.path === "/leagues");

  it("keeps focus on the box, ignores a second press, and says Saved.", async () => {
    const g = gated();
    card(g.fetch, phone(DEVICE));
    const box = await screen.findByRole<HTMLInputElement>("checkbox", { name: /before kickoff/ });
    box.focus();
    fireEvent.click(box);
    await screen.findByText("Saving…");
    expect(document.activeElement).toBe(box);
    expect(box.disabled).toBe(false);
    expect(box.getAttribute("aria-disabled")).toBe("true");
    const test = screen.getByText<HTMLButtonElement>("Send a test alert");
    expect(test.disabled).toBe(false);
    expect(test.getAttribute("aria-disabled")).toBe("true");
    // A second press while saving sends nothing, and the box stays as shown.
    fireEvent.click(box);
    fireEvent.click(test);
    g.release();
    await screen.findByText("Saved.");
    expect(document.activeElement).toBe(box);
    expect(box.getAttribute("aria-disabled")).toBeNull();
    expect(leagueSaves(g.sent)).toHaveLength(1);
    expect(g.sent.some((p) => p.path === "/test")).toBe(false);
    expect(box.checked).toBe(true);
  });

  it("a refused save puts the box back, says why and keeps focus", async () => {
    const g = gated({ "/leagues": [409, { detail: "Too many." }] });
    card(g.fetch, phone(DEVICE));
    const box = await screen.findByRole<HTMLInputElement>("checkbox", { name: /before kickoff/ });
    box.focus();
    fireEvent.click(box);
    await screen.findByText("Saving…");
    g.release();
    await screen.findByText("Too many.");
    expect(box.checked).toBe(false);
    expect(document.activeElement).toBe(box);
    expect(screen.queryByText("Saved.")).toBeNull();
  });
});

describe("every control ignores a press while a change saves", () => {
  /** A fetch that holds the POST to `path` until released, counting the ones that arrive. */
  function holding(path: string) {
    const s = server(ON);
    let release: () => void = () => undefined;
    const gate = new Promise<void>((done) => (release = done));
    let arrived = 0;
    const fetch: LeagueFetch = async (url, init) => {
      if (url.endsWith(path) && init.method === "POST") {
        arrived += 1;
        await gate;
      }
      return s.fetch(url, init);
    };
    return { fetch, release, count: () => arrived };
  }

  it("the league box, Turn on alerts and Turn off send once; Saved. after the box", async () => {
    const all = holding("/leagues");
    card(all.fetch, phone(DEVICE));
    const box = await screen.findByRole<HTMLInputElement>("checkbox", { name: /before kickoff/ });
    fireEvent.click(box);
    await screen.findByText("Saving…");
    fireEvent.click(box);
    await new Promise((done) => setTimeout(done, 20));
    expect(all.count()).toBe(1);
    all.release();
    await screen.findByText("Saved.");
    cleanup();

    const on = holding("/devices");
    card(on.fetch, phone(null));
    const turnOn = await screen.findByText<HTMLButtonElement>("Turn on alerts");
    fireEvent.click(turnOn);
    await waitFor(() => expect(turnOn.getAttribute("aria-disabled")).toBe("true"));
    fireEvent.click(turnOn);
    await new Promise((done) => setTimeout(done, 20));
    expect(on.count()).toBe(1);
    on.release();
    await screen.findByText("Send a test alert");
    cleanup();

    const off = holding("/devices/remove");
    card(off.fetch, phone(DEVICE));
    const turnOff = await screen.findByText<HTMLButtonElement>("Turn off");
    fireEvent.click(turnOff);
    await waitFor(() => expect(turnOff.getAttribute("aria-disabled")).toBe("true"));
    fireEvent.click(turnOff);
    await new Promise((done) => setTimeout(done, 20));
    expect(off.count()).toBe(1);
    off.release();
    await screen.findByText("Turn on alerts");
  });

  it("the status region is on the page, empty, before any note", async () => {
    const { container } = card(server(ON).fetch, phone(DEVICE));
    await screen.findByText("Send a test alert");
    const region = container.querySelector('[role="status"]');
    expect(region).not.toBeNull();
    expect(region?.textContent).toBe("");
  });
});

describe("alerts card next to the 'server switched off' message", () => {
  it("a 503 without a reason says the server is off; a 502 or 504 is read back instead", async () => {
    const { SERVER_OFF } = await import("../src/core/host-answer");
    const off = server(ON, { "/leagues": [503, null] });
    card(off.fetch, phone(DEVICE));
    fireEvent.click(await screen.findByRole("checkbox", { name: /before kickoff/ }));
    await screen.findByText(SERVER_OFF);
    cleanup();
    for (const code of [502, 504]) {
      const s = weak();
      s.held.all = false;
      const inner = s.fetch;
      let cut = true;
      const fetch: LeagueFetch = async (url, init) => {
        const answer = await inner(url, init);
        if (cut && url.endsWith("/leagues")) {
          cut = false;
          return { status: code, json: () => Promise.resolve(null) };
        }
        return answer;
      };
      card(fetch, phone(DEVICE));
      const box = await screen.findByRole<HTMLInputElement>("checkbox", {
        name: /before kickoff/,
      });
      fireEvent.click(box);
      await waitFor(() => expect(box.checked).toBe(true));
      expect(screen.queryByText(SERVER_OFF)).toBeNull();
      cleanup();
    }
  });
});

describe("waiting for the test alert", () => {
  afterEach(() => vi.useRealTimers());

  function listening(over: Partial<PushBrowser> = {}) {
    const stop = vi.fn();
    let heard = (): void => undefined;
    const push = browser({
      onTestArrived: (tell) => {
        heard = tell;
        return stop;
      },
      ...over,
    });
    return { push, stop, arrive: () => heard() };
  }

  it("answers yes, whether the alert comes before or after the question", async () => {
    const early = listening();
    const first = watchTest(early.push);
    early.arrive();
    await expect(first.arrived()).resolves.toBe(true);
    const late = listening();
    const second = watchTest(late.push).arrived();
    late.arrive();
    await expect(second).resolves.toBe(true);
    expect(late.stop).toHaveBeenCalled();
  });

  it("answers no at the time limit, and stops listening", async () => {
    vi.useFakeTimers();
    const sent = listening();
    const done = vi.fn();
    void watchTest(sent.push).arrived().then(done);
    await vi.advanceTimersByTimeAsync(ARRIVAL_MS - 1);
    expect(done).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(1);
    expect(done).toHaveBeenCalledWith(false);
    expect(sent.stop).toHaveBeenCalled();
  });

  it("never answers once stopped", async () => {
    vi.useFakeTimers();
    const sent = listening();
    const done = vi.fn();
    const watch = watchTest(sent.push);
    watch.stop();
    void watch.arrived().then(done);
    await vi.advanceTimersByTimeAsync(ARRIVAL_MS * 2);
    expect(done).not.toHaveBeenCalled();
    expect(vi.getTimerCount()).toBe(0);
  });

  it("hears the worker's message, and no other", () => {
    let listen: (event: { data: unknown }) => void = () => undefined;
    const workers = {
      addEventListener: (_: string, f: typeof listen) => void (listen = f),
      removeEventListener: vi.fn(),
      startMessages: vi.fn(),
    };
    const push = pushBrowser({
      navigator: { userAgent: "x", serviceWorker: workers as unknown as ServiceWorkerContainer },
      matchMedia: () => ({ matches: false }),
    });
    const heard = vi.fn();
    const stop = push.onTestArrived(heard);
    for (const data of [null, "x", { type: "ontheclock-open" }]) listen({ data });
    expect(heard).not.toHaveBeenCalled();
    listen({ data: { type: "ontheclock-test-arrived" } });
    expect(heard).toHaveBeenCalledTimes(1);
    expect(workers.startMessages).toHaveBeenCalled();
    stop();
    expect(workers.removeEventListener).toHaveBeenCalledWith("message", listen);
    const none = pushBrowser({
      navigator: { userAgent: "x" },
      matchMedia: () => ({ matches: false }),
    });
    expect(() => none.onTestArrived(heard)()).not.toThrow();
  });

  it("says on the card that the test arrived, or that it didn't", async () => {
    const sent = listening({ current: () => Promise.resolve(DEVICE) });
    card(server(ON).fetch, sent.push);
    const button = await screen.findByRole("button", { name: "Send a test alert" });
    fireEvent.click(button);
    await screen.findByText(TEST_SENT);
    sent.arrive();
    await screen.findByText(ARRIVED);
    vi.useFakeTimers({ shouldAdvanceTime: true });
    fireEvent.click(button);
    await screen.findByText(TEST_SENT);
    await vi.advanceTimersByTimeAsync(ARRIVAL_MS);
    await screen.findByText(NOT_ARRIVED);
  });

  it("stops listening when the card is left", async () => {
    const sent = listening({ current: () => Promise.resolve(DEVICE) });
    const shown = card(server(ON).fetch, sent.push);
    fireEvent.click(await screen.findByRole("button", { name: "Send a test alert" }));
    await screen.findByText(TEST_SENT);
    shown.unmount();
    expect(sent.stop).toHaveBeenCalled();
  });
});
