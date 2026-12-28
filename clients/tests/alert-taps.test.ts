/** A tapped alert opens the right page in the home-screen app, and the icon's number
 * (#1193): sw.js and app-mode.js against stand-ins. */
import { readFileSync } from "node:fs";
import { join } from "node:path";

import { afterEach, describe, expect, it, vi } from "vitest";

const PUBLIC = join(import.meta.dirname, "../src/dashboard/public");
const read = (file: string): string => readFileSync(join(PUBLIC, file), "utf8");
const SCOPE = "https://s/app/";
const LINK = `${SCOPE}league/#lineup/espn/1`;

/** A channel whose two ends answer each other at once, without real messaging. */
class Channel {
  port1: { onmessage: ((e: { data: unknown }) => void) | null; close(): void } = {
    onmessage: null,
    close: () => undefined,
  };
  port2 = {
    postMessage: (data: unknown) => queueMicrotask(() => this.port1.onmessage?.({ data })),
  };
}

/** An open window: `mode` is what its page answers; none answers nothing. */
function win(path: string, mode?: "standalone" | "browser", over: { refuses?: boolean } = {}) {
  const sent: unknown[] = [];
  const client = {
    url: `${SCOPE}${path}`,
    sent,
    postMessage: vi.fn((message: { type: string }, ports?: Channel["port2"][]) => {
      if (message.type === "ontheclock-mode") {
        if (mode !== undefined) ports?.[0]?.postMessage(mode);
      } else sent.push(message);
    }),
    focus: vi.fn(() => Promise.resolve()),
    navigate: vi.fn(() =>
      over.refuses === true ? Promise.reject(new TypeError("no")) : Promise.resolve(null),
    ),
  };
  return client;
}

function worker(
  windows: ReturnType<typeof win>[],
  over: {
    installed?: boolean;
    storageHangs?: boolean;
    off?: boolean;
    badge?: "none" | "throws";
    shown?: string[];
  } = {},
) {
  const handlers = new Map<string, (event: any) => void>();
  const openWindow = vi.fn(() => Promise.resolve());
  const onScreen: { tag: string }[] = (over.shown ?? []).map((tag) => ({ tag }));
  const setAppBadge = vi.fn((_count: number) => Promise.resolve());
  const clearAppBadge = vi.fn(() => Promise.resolve());
  const showNotification = vi.fn((_title: string, options: { tag: string }) => {
    onScreen.push({ tag: options.tag });
    return Promise.resolve();
  });
  const self = {
    registration: {
      scope: SCOPE,
      showNotification,
      getNotifications: () =>
        over.badge === "throws" ? Promise.reject(new Error("no")) : Promise.resolve([...onScreen]),
    },
    clients: { matchAll: () => Promise.resolve(windows), openWindow },
    navigator: over.badge === "none" ? {} : { setAppBadge, clearAppBadge },
    addEventListener: (type: string, f: (event: any) => void) => void handlers.set(type, f),
  };
  const caches = {
    open: () =>
      over.storageHangs === true
        ? new Promise(() => undefined)
        : Promise.resolve({
            match: (url: string) =>
              Promise.resolve(
                (over.installed === true && url === `${SCOPE}installed`) ||
                  (over.off === true && url === `${SCOPE}no-badge`)
                  ? {}
                  : undefined,
              ),
          }),
  };
  // eslint-disable-next-line @typescript-eslint/no-implied-eval
  new Function("self", "caches", "MessageChannel", read("sw.js"))(self, caches, Channel);
  const fire = (type: string, event: object): Promise<unknown> => {
    let work: Promise<unknown> = Promise.resolve();
    handlers.get(type)?.({ ...event, waitUntil: (p: Promise<unknown>) => (work = p) });
    return work;
  };
  const tap = () =>
    fire("notificationclick", { notification: { close() {}, data: { url: LINK } } });
  const push = (tag: string) => fire("push", { data: { json: () => ({ tag }) } });
  return { tap, push, openWindow, setAppBadge, clearAppBadge, showNotification };
}

const OPEN = [{ type: "ontheclock-open", url: LINK }];

describe("a tapped alert", () => {
  afterEach(() => vi.useRealTimers());

  it("goes to the app's League page when the app is open there", async () => {
    const tab = win("league/", "browser");
    const board = win("board/", "standalone");
    const app = win("league/", "standalone");
    const w = worker([tab, board, app], { installed: true });
    await w.tap();
    expect(app.sent).toEqual(OPEN);
    expect(app.focus).toHaveBeenCalled();
    expect(board.navigate).not.toHaveBeenCalled();
    expect(tab.sent).toEqual([]);
    expect(w.openWindow).not.toHaveBeenCalled();
  });

  it("takes the app from another page to the link, over a browser tab", async () => {
    const tab = win("league/", "browser");
    const board = win("board/", "standalone");
    const w = worker([tab, board]);
    await w.tap();
    expect(board.navigate).toHaveBeenCalledWith(LINK);
    expect(board.focus).toHaveBeenCalled();
    expect(tab.sent).toEqual([]);
    expect(w.openWindow).not.toHaveBeenCalled();
  });

  it("opens a window when the app may not be moved", async () => {
    const board = win("board/", "standalone", { refuses: true });
    const w = worker([board]);
    await w.tap();
    expect(w.openWindow).toHaveBeenCalledWith(LINK);
  });

  it("opens no second window when only the focus is refused", async () => {
    const board = win("board/", "standalone");
    board.focus.mockImplementation(() => Promise.reject(new Error("no gesture")));
    const w = worker([board]);
    await w.tap();
    expect(board.navigate).toHaveBeenCalledWith(LINK);
    expect(w.openWindow).not.toHaveBeenCalled();
  });

  it("opens the installed app rather than using a browser tab", async () => {
    const tab = win("league/", "browser");
    const w = worker([tab], { installed: true });
    await w.tap();
    expect(tab.sent).toEqual([]);
    expect(w.openWindow).toHaveBeenCalledWith(LINK);
  });

  it("uses an open League tab where there is no app, else a new window", async () => {
    const tab = win("league/", "browser");
    const w = worker([win("stats/", "browser"), tab]);
    await w.tap();
    expect(tab.sent).toEqual(OPEN);
    expect(w.openWindow).not.toHaveBeenCalled();
    const none = worker([]);
    await none.tap();
    expect(none.openWindow).toHaveBeenCalledWith(LINK);
  });

  it("counts a page that doesn't answer within 300 ms as a browser tab", async () => {
    vi.useFakeTimers();
    const silent = win("league/");
    const done = vi.fn();
    void worker([silent]).tap().then(done);
    await vi.advanceTimersByTimeAsync(299);
    expect(silent.sent).toEqual([]);
    await vi.advanceTimersByTimeAsync(1);
    expect(silent.sent).toEqual(OPEN);
    expect(done).toHaveBeenCalled();
  });

  it("never waits more than a second, whatever hangs", async () => {
    vi.useFakeTimers();
    const w = worker([win("board/")], { storageHangs: true });
    void w.tap();
    await vi.advanceTimersByTimeAsync(500);
    expect(w.openWindow).toHaveBeenCalledWith(LINK);
  });
});

describe("the number on the icon", () => {
  it("counts our alerts on screen, and the tap clears it", async () => {
    const w = worker([]);
    await w.push("kickoff-1");
    await w.push("waivers-2");
    expect(w.setAppBadge.mock.calls).toEqual([[1], [2]]);
    await w.tap();
    expect(w.clearAppBadge).toHaveBeenCalled();
  });

  it.each(["recap-2026-9", "draft-hour-5", "deadline-7", "news", "test"])(
    "sets none for an alert that names no job (%s)",
    async (tag) => {
      const w = worker([]);
      await w.push(tag);
      expect(w.setAppBadge).not.toHaveBeenCalled();
    },
  );

  it.each(["kickoff-1", "saturday-1", "evening-1-2", "midweek-1-2", "waivers-1-2"])(
    "sets at least 1 for an alert with a job (%s)",
    async (tag) => {
      const w = worker([]);
      await w.push(tag);
      expect(w.setAppBadge).toHaveBeenCalledWith(1);
    },
  );

  it("sets none once switched off on the account page", async () => {
    const w = worker([], { off: true });
    await w.push("kickoff-1");
    expect(w.setAppBadge).not.toHaveBeenCalled();
  });

  it("leaves the test alert out", async () => {
    const w = worker([], { shown: ["test"] });
    await w.push("test");
    expect(w.setAppBadge).not.toHaveBeenCalled();
    await w.push("kickoff-1");
    expect(w.setAppBadge).toHaveBeenCalledWith(1);
  });

  it.each(["none", "throws"] as const)(
    "shows the alert all the same (badge: %s)",
    async (badge) => {
      const w = worker([], { badge });
      await w.push("kickoff-1");
      expect(w.showNotification).toHaveBeenCalledTimes(1);
      await w.tap();
      expect(w.openWindow).toHaveBeenCalled();
    },
  );
});

describe("the page's side (app-mode.js)", () => {
  function page(over: { standalone: boolean; path?: string; kept?: string }) {
    const listeners = new Map<string, (event: any) => void>();
    const register = vi.fn(() => Promise.resolve());
    const written: string[] = [];
    const clearAppBadge = vi.fn(() => Promise.resolve());
    const setAppBadge = vi.fn((_count: number) => Promise.resolve());
    const workers = {
      register,
      startMessages: vi.fn(),
      addEventListener: (type: string, f: (event: any) => void) => void listeners.set(type, f),
    };
    const doc = {
      currentScript: { src: `${SCOPE}app-mode.js` },
      visibilityState: "visible",
      addEventListener: (type: string, f: (event: any) => void) => void listeners.set(type, f),
    };
    const caches = {
      open: (name: string) =>
        Promise.resolve({
          put: (url: string) => Promise.resolve(void written.push(`${name} ${url}`)),
        }),
    };
    // eslint-disable-next-line @typescript-eslint/no-implied-eval
    new Function(
      "window",
      "document",
      "navigator",
      "location",
      "caches",
      "Response",
      read("app-mode.js"),
    )(
      {
        matchMedia: () => ({ matches: over.standalone }),
        caches,
        localStorage: { getItem: () => over.kept ?? null },
      },
      doc,
      { serviceWorker: workers, setAppBadge, clearAppBadge },
      { href: `${SCOPE}${over.path ?? "league/"}` },
      caches,
      Response,
    );
    const asked = (): unknown[] => {
      const answers: unknown[] = [];
      listeners.get("message")?.({
        data: { type: "ontheclock-mode" },
        ports: [{ postMessage: (mode: unknown) => answers.push(mode) }],
      });
      return answers;
    };
    return { asked, register, written, setAppBadge, clearAppBadge, listeners, workers };
  }

  it("answers the worker's question, and starts listening", () => {
    const app = page({ standalone: true });
    expect(app.asked()).toEqual(["standalone"]);
    expect(app.workers.startMessages).toHaveBeenCalled();
    expect(page({ standalone: false }).asked()).toEqual(["browser"]);
  });

  it("notes that the app is installed, from its League page only", async () => {
    const app = page({ standalone: true, path: "league/" });
    await new Promise((done) => setTimeout(done, 0));
    expect(app.written).toEqual([`otc-installed ${SCOPE}installed`]);
    for (const other of [
      page({ standalone: true, path: "board/" }),
      page({ standalone: false, path: "league/" }),
    ]) {
      await new Promise((done) => setTimeout(done, 0));
      expect(other.written).toEqual([]);
    }
  });

  it("takes the number off when the app comes to the front", () => {
    const app = page({ standalone: true });
    expect(app.clearAppBadge).toHaveBeenCalledTimes(1);
    app.listeners.get("visibilitychange")?.({});
    expect(app.clearAppBadge).toHaveBeenCalledTimes(2);
  });

  it("shows the jobs the pages left, less those whose time has passed", () => {
    const at = Date.now() - 1000;
    const dues = [null, Date.now() + 60_000, Date.now() - 500, at - 5];
    const kept = JSON.stringify({ leagues: { "sleeper:1": { dues, at } } });
    const app = page({ standalone: true, kept });
    expect(app.setAppBadge).toHaveBeenCalledWith(3);
    expect(app.clearAppBadge).not.toHaveBeenCalled();
    const off = JSON.stringify({ off: true, leagues: { "sleeper:1": { dues, at } } });
    expect(page({ standalone: true, kept: off }).setAppBadge).not.toHaveBeenCalled();
    expect(page({ standalone: true, kept: "not json" }).clearAppBadge).toHaveBeenCalled();
  });

  it("has the worker clear old alerts when the app comes to the front", () => {
    const app = page({ standalone: true });
    const postMessage = vi.fn();
    Object.assign(app.workers, { controller: { postMessage } });
    app.listeners.get("visibilitychange")?.({});
    expect(postMessage).toHaveBeenCalledWith({ type: "ontheclock-tidy" });
  });
});

describe("old alerts", () => {
  /** A worker with a screen: what is shown stays until closed. */
  function screen(windows: ReturnType<typeof win>[] = []) {
    const handlers = new Map<string, (event: any) => void>();
    let shown: { tag: string; title: string; body: string; data: any; close(): void }[] = [];
    const setAppBadge = vi.fn((_count: number) => Promise.resolve());
    let broken = false;
    const self = {
      registration: {
        scope: SCOPE,
        showNotification: (title: string, options: { tag: string; body: string; data: any }) => {
          const note = {
            ...options,
            title,
            close: () => void (shown = shown.filter((n) => n !== note)),
          };
          shown = [...shown.filter((n) => n.tag !== note.tag), note];
          return Promise.resolve();
        },
        getNotifications: () =>
          broken ? Promise.reject(new Error("no")) : Promise.resolve([...shown]),
      },
      clients: { matchAll: () => Promise.resolve(windows) },
      navigator: { setAppBadge },
      addEventListener: (type: string, f: (event: any) => void) => void handlers.set(type, f),
    };
    // eslint-disable-next-line @typescript-eslint/no-implied-eval
    new Function("self", "caches", read("sw.js"))(self, {
      open: () => Promise.reject(new Error("no storage here")),
    });
    const fire = (type: string, event: object): Promise<unknown> => {
      let work: Promise<unknown> = Promise.resolve();
      handlers.get(type)?.({ ...event, waitUntil: (p: Promise<unknown>) => (work = p) });
      return work;
    };
    return {
      setAppBadge,
      fail: () => void (broken = true),
      shown: () => shown,
      tags: () => shown.map((n) => n.tag),
      push: (told: object) => fire("push", { data: { json: () => told } }),
      /** As Safari gives a message in the standard form: no data, the notification only. */
      given: (notification: object) => fire("push", { data: null, notification }),
      send: (event: object) => fire("push", event),
      front: (type = "ontheclock-tidy") => fire("message", { data: { type } }),
    };
  }
  const soon = (): number => Math.floor(Date.now() / 1000) + 3600;
  const gone = (): number => Math.floor(Date.now() / 1000) - 1;

  it("are cleared at the next push, once their time has passed", async () => {
    const w = screen();
    await w.push({ tag: "kickoff-old", until: soon() });
    await w.push({ tag: "waivers-1" });
    w.shown()[0]!.data.until = gone();
    await w.push({ tag: "kickoff-new", until: soon() });
    expect(w.tags()).toEqual(["waivers-1", "kickoff-new"]);
    expect(w.setAppBadge).toHaveBeenLastCalledWith(2);
  });

  it("are cleared when the app comes to the front, and only then by a message", async () => {
    const w = screen();
    await w.push({ tag: "old", until: gone() });
    // Late on arrival: it was shown all the same, as every push must be.
    expect(w.tags()).toEqual(["old"]);
    await w.front("something-else");
    expect(w.tags()).toEqual(["old"]);
    await w.front();
    expect(w.tags()).toEqual([]);
  });

  it("lose the message a reminder repeats, and no other", async () => {
    const w = screen();
    await w.push({ tag: "first", thread: "kickoff-1-a" });
    await w.push({ tag: "second-out", thread: "kickoff-1-a" });
    await w.push({ tag: "other-leagues", thread: "kickoff-1-b" });
    expect(w.tags()).toEqual(["first", "second-out", "other-leagues"]);
    await w.push({ tag: "reminder", thread: "kickoff-1-a", replaces: true });
    expect(w.tags()).toEqual(["other-leagues", "reminder"]);
  });

  it("never stop an alert from being shown when clearing them fails", async () => {
    const w = screen();
    w.fail();
    await w.push({ tag: "a", until: soon() });
    await w.front();
    expect(w.tags()).toEqual(["a"]);
  });

  it("are read from the notification when Safari sends no data", async () => {
    const w = screen();
    await w.given({
      title: "Fix your lineup",
      body: "A is out.",
      tag: "kickoff-1",
      navigate: `${SCOPE}league/#lineup/espn/1`,
      data: { url: "/app/league/#lineup/espn/1", until: 5, thread: "t" },
    });
    expect(w.shown()[0]).toMatchObject({
      title: "Fix your lineup",
      body: "A is out.",
      tag: "kickoff-1",
      data: { url: `${SCOPE}league/#lineup/espn/1`, until: 5, thread: "t" },
    });
  });

  it("read the data when there is both, and still show something when there is neither", async () => {
    const w = screen();
    await w.send({
      data: { json: () => ({ title: "From data", tag: "d" }) },
      notification: { title: "From notification", tag: "n" },
    });
    expect(w.shown()[0]?.title).toBe("From data");
    await w.send({ data: null, notification: null });
    expect(w.shown()[1]).toMatchObject({ title: "Handcuff", body: "Open your lineup." });
  });

  it("keep another site's address out of the notification Safari gives", async () => {
    const w = screen();
    await w.given({ title: "T", tag: "x", navigate: "https://example.com/" });
    expect(w.shown()[0]?.data.url).toBe(`${SCOPE}league/`);
  });

  it("tell our open pages that the test alert arrived", async () => {
    const ours = win("account/");
    const theirs = { ...win(""), url: "https://s/other/", postMessage: vi.fn() };
    const w = screen([ours, theirs]);
    await w.push({ tag: "kickoff-1" });
    expect(ours.sent).toEqual([]);
    await w.push({ tag: "test" });
    expect(ours.sent).toEqual([{ type: "ontheclock-test-arrived" }]);
    expect(theirs.postMessage).not.toHaveBeenCalled();
  });
});
