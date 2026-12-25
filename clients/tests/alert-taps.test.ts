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
                over.installed === true && url === `${SCOPE}installed` ? {} : undefined,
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
  function page(over: { standalone: boolean; path?: string }) {
    const listeners = new Map<string, (event: any) => void>();
    const register = vi.fn(() => Promise.resolve());
    const written: string[] = [];
    const clearAppBadge = vi.fn(() => Promise.resolve());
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
      { matchMedia: () => ({ matches: over.standalone }), caches },
      doc,
      { serviceWorker: workers, clearAppBadge },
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
    return { asked, register, written, clearAppBadge, listeners, workers };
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
});
