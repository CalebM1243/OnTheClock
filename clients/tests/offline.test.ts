/** No signal (#1190): what sw.js answers when a page is opened, the screen it keeps for
 * that (public/offline.html, offline.js), and how the worker gets registered. */
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { join } from "node:path";

import { afterEach, describe, expect, it, vi } from "vitest";

const PUBLIC = join(import.meta.dirname, "../src/dashboard/public");
const read = (file: string): string => readFileSync(join(PUBLIC, file), "utf8");
const SCOPE = "https://s/app/";
const CACHE = /const CACHE = "([^"]+)"/.exec(read("sw.js"))?.[1] ?? "";

type Answer = { status: number; type?: string; from?: string };
const page = (status = 200): Answer => ({ status, from: "network" });
const SCREEN: Answer = { status: 200, from: "cache" };

/** The worker with stand-ins for the network and the cache. */
function worker(
  network: (url: string) => Promise<Answer>,
  over: { missing?: boolean; cacheBroken?: boolean; addFails?: boolean } = {},
) {
  const handlers = new Map<string, (event: any) => void>();
  const kept = new Map<string, Answer>();
  const names = new Set<string>(["otc-offline-old", "someone-elses", CACHE]);
  if (over.missing !== true) {
    kept.set(`${SCOPE}offline.html`, SCREEN);
    kept.set(`${SCOPE}offline.js`, SCREEN);
  }
  const added: string[][] = [];
  const caches = {
    open: () => {
      if (over.cacheBroken === true) return Promise.reject(new Error("no storage"));
      return Promise.resolve({
        match: (url: string) => Promise.resolve(kept.get(url)),
        addAll: (requests: Request[]) => {
          if (over.addFails === true) return Promise.reject(new Error("offline"));
          added.push(requests.map((r) => r.url));
          for (const r of requests) kept.set(r.url, SCREEN);
          return Promise.resolve();
        },
      });
    },
    keys: () => Promise.resolve([...names]),
    delete: (name: string) => Promise.resolve(names.delete(name)),
  };
  const fetch = vi.fn((request: { url: string }) => network(request.url));
  const enable = vi.fn(() => Promise.resolve());
  const self = {
    registration: { scope: SCOPE, navigationPreload: { enable } },
    clients: { claim: () => Promise.resolve() },
    skipWaiting: vi.fn(),
    addEventListener: (type: string, f: (event: any) => void) => void handlers.set(type, f),
  };
  // eslint-disable-next-line @typescript-eslint/no-implied-eval
  new Function("self", "caches", "fetch", read("sw.js"))(self, caches, fetch);
  /** Fires a request at the worker: its answer, or "untouched" when it takes no part. */
  const ask = (
    url: string,
    init: { method?: string; mode?: string; preload?: unknown } = {},
  ): Promise<Answer> | "untouched" => {
    let answer: Promise<Answer> | "untouched" = "untouched";
    handlers.get("fetch")?.({
      request: { url, method: init.method ?? "GET", mode: init.mode ?? "navigate" },
      preloadResponse: Promise.resolve(init.preload),
      respondWith: (p: Promise<Answer>) => (answer = p),
      waitUntil: () => undefined,
    });
    return answer;
  };
  const fire = async (type: string): Promise<void> => {
    let work: Promise<unknown> = Promise.resolve();
    handlers.get(type)?.({ waitUntil: (p: Promise<unknown>) => (work = p) });
    await work;
  };
  return { ask, fire, fetch, added, names, kept, enable };
}

const up = () => Promise.resolve(page());
const down = () => Promise.reject(new TypeError("Failed to fetch"));
const LEAGUE = `${SCOPE}league/`;
const SCRIPT = [`${SCOPE}offline.js`, { mode: "no-cors" }] as const;

describe("opening a page", () => {
  afterEach(() => vi.useRealTimers());

  it("asks the network, and takes the preloaded answer when there is one", async () => {
    const w = worker(up);
    expect(await w.ask(LEAGUE)).toEqual(page());
    expect(w.fetch).toHaveBeenCalledTimes(1);
    const early = { status: 200, from: "preload" };
    expect(await w.ask(LEAGUE, { preload: early })).toEqual(early);
    expect(w.fetch).toHaveBeenCalledTimes(1);
  });

  it("shows our screen when the network fails", async () => {
    expect(await worker(down).ask(LEAGUE)).toEqual(SCREEN);
  });

  it("shows our screen after 12 seconds of silence", async () => {
    vi.useFakeTimers();
    const answer = worker(() => new Promise(() => undefined)).ask(LEAGUE) as Promise<Answer>;
    const seen = vi.fn();
    void answer.then(seen);
    await vi.advanceTimersByTimeAsync(11_999);
    expect(seen).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(1);
    expect(seen).toHaveBeenCalledWith(SCREEN);
  });

  it.each([502, 503, 504])("shows our screen when the server is away (%i)", async (status) => {
    expect(await worker(() => Promise.resolve(page(status))).ask(LEAGUE)).toEqual(SCREEN);
  });

  it.each([
    { status: 404, from: "network" },
    { status: 500, from: "network" },
    { status: 0, type: "opaqueredirect", from: "network" },
  ])("hands on any other answer as it is (%o)", async (answer) => {
    expect(await worker(() => Promise.resolve(answer)).ask(`${SCOPE}league`)).toEqual(answer);
  });

  it("takes no part in anything else", () => {
    const w = worker(down);
    for (const [url, init] of [
      [LEAGUE, { method: "POST" }],
      ["https://s/api/v1/sleeper/x", { mode: "cors" }],
      ["https://s/api/v1/stats", {}],
      ["https://s/auth/google", {}],
      ["https://elsewhere.example/app/league/", {}],
      [`${SCOPE}assets/league.js`, { mode: "no-cors" }],
      [`${SCOPE}icons/icon-192.png`, { mode: "no-cors" }],
      [`${SCOPE}offline.js`, { method: "POST", mode: "no-cors" }],
    ] as const) {
      expect(w.ask(url, init), url).toBe("untouched");
    }
    expect(w.fetch).not.toHaveBeenCalled();
  });

  it("gives the screen its own script from the cache, without asking the network", async () => {
    const w = worker(up);
    expect(await w.ask(...SCRIPT)).toEqual(SCREEN);
    expect(w.fetch).not.toHaveBeenCalled();
  });

  it("asks the network for that script only when none is kept", async () => {
    expect(await worker(up, { missing: true }).ask(...SCRIPT)).toEqual(page());
    expect(await worker(up, { cacheBroken: true }).ask(...SCRIPT)).toEqual(page());
  });

  it("has both the screen and its script when the server says nothing", async () => {
    vi.useFakeTimers();
    const w = worker(() => new Promise(() => undefined));
    const opening = w.ask(LEAGUE) as Promise<Answer>;
    await vi.advanceTimersByTimeAsync(12_000);
    expect(await opening).toEqual(SCREEN);
    expect(await w.ask(...SCRIPT)).toEqual(SCREEN);
    vi.useRealTimers();
  });

  it("has both the screen and its script while the server restarts (503)", async () => {
    const w = worker(() => Promise.resolve(page(503)));
    expect(await w.ask(LEAGUE)).toEqual(SCREEN);
    expect(await w.ask(...SCRIPT)).toEqual(SCREEN);
  });

  it("gives the network's own answer when the screen isn't there", async () => {
    const none = { missing: true, addFails: true };
    await expect(worker(down, none).ask(LEAGUE)).rejects.toThrow("Failed to fetch");
    const away = worker(() => Promise.resolve(page(503)), none);
    expect(await away.ask(LEAGUE)).toEqual(page(503));
    await expect(worker(down, { cacheBroken: true }).ask(LEAGUE)).rejects.toThrow();
  });

  it("ends in the plain network answer when its own handling throws", async () => {
    const w = worker(up);
    const answer = await w.ask(LEAGUE, {
      preload: {
        get status(): number {
          throw new Error("a fault of ours");
        },
      },
    });
    expect(answer).toEqual(page());
  });
});

describe("what the phone keeps", () => {
  it("is the screen and its script, and nothing else", async () => {
    const w = worker(up, { missing: true });
    await w.fire("install");
    expect(w.added).toEqual([[`${SCOPE}offline.html`, `${SCOPE}offline.js`]]);
    await w.ask(LEAGUE);
    expect(w.added).toHaveLength(1);
    expect([...w.kept.keys()]).toEqual(w.added[0]);
  });

  it("never stops the worker (and so alerts) from installing", async () => {
    await expect(worker(up, { addFails: true, missing: true }).fire("install")).resolves.toBe(
      undefined,
    );
  });

  it("drops only our older caches, and turns navigation preload on", async () => {
    const w = worker(up);
    await w.fire("activate");
    expect([...w.names]).toEqual(["someone-elses", CACHE]);
    expect(w.enable).toHaveBeenCalled();
  });

  it("is named after what the two files say, so a changed screen is fetched again", () => {
    const hash = createHash("sha256")
      .update(read("offline.html") + read("offline.js"))
      .digest("hex")
      .slice(0, 12);
    expect(CACHE).toBe(`otc-offline-${hash}`);
  });
});

describe("the screen itself", () => {
  afterEach(() => vi.useRealTimers());

  function screen(
    over: { kept?: Map<string, string>; theme?: string; hang?: boolean; status?: number } = {},
  ) {
    const listeners = new Map<string, (event?: any) => void>();
    const on = (type: string, f: (event?: any) => void) => void listeners.set(type, f);
    const stored = over.kept ?? new Map<string, string>();
    const attributes = new Map<string, string>();
    const reload = vi.fn();
    const asked: [string, string][] = [];
    const fetch = vi.fn((url: string, init: { cache: string }) => {
      asked.push([url, init.cache]);
      if (over.hang === true) return new Promise(() => undefined);
      return Promise.resolve({
        ok: (over.status ?? 200) === 200,
        text: () =>
          Promise.resolve(
            '<link rel="modulepreload" href="../assets/b.js"><script src="../assets/a.js"></script>',
          ),
        arrayBuffer: () => Promise.resolve(new ArrayBuffer(0)),
      });
    });
    const doc = {
      visibilityState: "visible",
      documentElement: { setAttribute: (k: string, v: string) => void attributes.set(k, v) },
      addEventListener: on,
    };
    // eslint-disable-next-line @typescript-eslint/no-implied-eval
    new Function(
      "window",
      "document",
      "location",
      "localStorage",
      "sessionStorage",
      "fetch",
      read("offline.js"),
    )(
      { addEventListener: on },
      doc,
      { href: `${LEAGUE}#lineup`, reload },
      { getItem: () => over.theme ?? null },
      {
        getItem: (k: string) => stored.get(k) ?? null,
        setItem: (k: string, v: string) => void stored.set(k, v),
      },
      fetch,
    );
    const fire = (type: string, event?: object) => listeners.get(type)?.(event);
    const link = { textContent: "Try again" };
    const press = () =>
      fire("click", { target: { closest: () => link }, preventDefault: () => undefined });
    return { fire, press, link, doc, reload, asked, attributes, stored };
  }

  it("fetches the page and its scripts afresh, then reloads, when the signal is back", async () => {
    vi.useFakeTimers();
    const s = screen();
    s.fire("online");
    await vi.advanceTimersByTimeAsync(0);
    expect(s.asked).toEqual([
      [`${LEAGUE}#lineup`, "reload"],
      [`${SCOPE}assets/b.js`, "reload"],
      [`${SCOPE}assets/a.js`, "reload"],
    ]);
    expect(s.reload).toHaveBeenCalledTimes(1);
  });

  it("reloads when it comes to the front, at most once in 10 seconds, across reloads", async () => {
    vi.useFakeTimers();
    vi.setSystemTime(1_000_000);
    const first = screen();
    first.fire("visibilitychange");
    await vi.advanceTimersByTimeAsync(0);
    expect(first.reload).toHaveBeenCalledTimes(1);
    // The reloaded page is this screen again, with no signal still.
    const second = screen({ kept: first.stored });
    second.fire("visibilitychange");
    second.fire("online");
    await vi.advanceTimersByTimeAsync(9_999);
    expect(second.reload).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(1);
    second.fire("online");
    await vi.advanceTimersByTimeAsync(0);
    expect(second.reload).toHaveBeenCalledTimes(1);
  });

  it("reloads on Try again, and after 8 seconds even if nothing answers", async () => {
    vi.useFakeTimers();
    const s = screen({ hang: true });
    s.press();
    await vi.advanceTimersByTimeAsync(7_999);
    expect(s.reload).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(1);
    expect(s.reload).toHaveBeenCalledTimes(1);
  });

  it("opens by itself after a deploy, though the phone was online all along", async () => {
    vi.useFakeTimers();
    const s = screen();
    await vi.advanceTimersByTimeAsync(14_999);
    expect(s.asked).toEqual([]);
    await vi.advanceTimersByTimeAsync(1);
    expect(s.asked[0]).toEqual([`${LEAGUE}#lineup`, "no-store"]);
    expect(s.reload).toHaveBeenCalledTimes(1);
  });

  it("keeps asking while the server is away, and not from behind another app", async () => {
    vi.useFakeTimers();
    const away = screen({ status: 503 });
    await vi.advanceTimersByTimeAsync(45_000);
    expect(away.asked).toHaveLength(3);
    expect(away.reload).not.toHaveBeenCalled();
    const hidden = screen();
    hidden.doc.visibilityState = "hidden";
    await vi.advanceTimersByTimeAsync(45_000);
    expect(hidden.asked).toEqual([]);
  });

  it("answers a tap on Try again at once", () => {
    vi.useFakeTimers();
    const s = screen({ hang: true });
    s.press();
    expect(s.link.textContent).toBe("Trying…");
  });

  it("follows the saved light or dark choice", () => {
    expect(screen({ theme: "light" }).attributes.get("data-theme")).toBe("light");
    expect(screen().attributes.size).toBe(0);
  });

  it("says what happened and works without its script", () => {
    const html = read("offline.html");
    expect(html).toContain("<h1>No signal</h1>");
    expect(html).toContain("This page opens by itself when you're back online.");
    expect(html).toContain('<a href="" data-retry>Try again</a>');
    // Nothing but the one script, and no other file of ours.
    expect([...html.matchAll(/(?:src|href)="([^"#]+)"/g)].map((m) => m[1])).toEqual([
      "/app/offline.js",
      // Shown only when a cheat sheet is kept (offline.js).
      "/app/kept-sheet.html",
    ]);
  });
});

describe("registering the worker", () => {
  function run(over: { standalone?: boolean; controlled?: boolean; script: string }) {
    const register = vi.fn(() => Promise.resolve());
    const appended: { src: string }[] = [];
    const workers = {
      register,
      controller: over.controlled === true ? {} : null,
      addEventListener: () => undefined,
      startMessages: () => undefined,
    };
    const doc = {
      currentScript: { src: `${SCOPE}${over.script}` },
      readyState: "complete",
      addEventListener: () => undefined,
      querySelector: () => null,
      createElement: () => ({ src: "" }),
      head: { appendChild: (tag: { src: string }) => void appended.push(tag) },
    };
    const win = {
      addEventListener: () => undefined,
      matchMedia: () => ({ matches: over.standalone === true }),
    };
    // eslint-disable-next-line @typescript-eslint/no-implied-eval
    new Function("window", "document", "navigator", "location", read(over.script))(
      win,
      doc,
      { serviceWorker: workers },
      { href: `${SCOPE}stats/` },
    );
    return { register, appended: appended.map((tag) => tag.src) };
  }

  it("loads app-mode.js in the home-screen app, or where a worker already is", () => {
    const script = "boot-guard.js";
    expect(run({ script, standalone: true }).appended).toEqual([`${SCOPE}app-mode.js`]);
    expect(run({ script, controlled: true }).appended).toEqual([`${SCOPE}app-mode.js`]);
    expect(run({ script }).appended).toEqual([]);
  });

  it("registers from the home screen only, as the alerts card does (one worker)", () => {
    const script = "app-mode.js";
    expect(run({ script, standalone: true }).register.mock.calls).toEqual([
      [`${SCOPE}sw.js`, { scope: SCOPE }],
    ]);
    expect(run({ script, controlled: true }).register).not.toHaveBeenCalled();
  });
});
