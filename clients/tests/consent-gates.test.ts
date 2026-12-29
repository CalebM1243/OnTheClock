// The agreement is asked before each read on a page, not only when the page opens, so
// "Withdraw agreement" stops a page that is already open; and an update tells someone
// who already had the extension (#1270).
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const made = vi.hoisted(() => ({
  overlay: [] as { readDraft?: (id: string) => Promise<unknown> }[],
  capture: [] as { fetch: (url: string, init?: RequestInit) => Promise<unknown> }[],
  reader: [] as { fetch: (url: string, init?: RequestInit) => Promise<unknown> }[],
  share: [] as { read: (url: string, headers: Record<string, string>) => Promise<unknown> }[],
}));

vi.mock("../src/extension/overlay", () => ({
  Overlay: class {
    constructor(deps: (typeof made.overlay)[number]) {
      made.overlay.push(deps);
    }
    start(): void {}
  },
}));
vi.mock("../src/extension/espn-capture", () => ({
  EspnCapture: class {
    readonly room = null;
    constructor(deps: (typeof made.capture)[number]) {
      made.capture.push(deps);
    }
  },
}));
vi.mock("../src/extension/espn-league", () => ({
  READ_TIMEOUT_MS: 1000,
  LeagueReader: class {
    constructor(deps: (typeof made.reader)[number]) {
      made.reader.push(deps);
    }
    start(): void {}
    signedIn(): void {}
  },
}));
vi.mock("../src/extension/espn-share-panel", () => ({
  SharePanel: class {
    constructor(deps: (typeof made.share)[number]) {
      made.share.push(deps);
    }
    start(): void {}
    setNote(): void {}
  },
}));

let agreement = true;
const fetched: string[] = [];

beforeEach(() => {
  agreement = true;
  fetched.length = 0;
  for (const list of Object.values(made)) list.length = 0;
  vi.resetModules();
  vi.stubGlobal("chrome", {
    runtime: {
      getManifest: () => ({ version: "1" }),
      sendMessage: () => Promise.resolve({ agreed: agreement }),
      getURL: (path: string) => `chrome-extension://abc/${path}`,
      connect: () => {
        throw new Error("no worker");
      },
    },
    storage: { sync: {}, onChanged: { addListener: () => undefined } },
  });
  vi.stubGlobal("fetch", (url: string) => {
    fetched.push(url);
    return Promise.resolve(new Response("{}"));
  });
});
afterEach(() => vi.unstubAllGlobals());

describe("withdrawing the agreement with a page already open", () => {
  it("stops the ESPN draft room's reads", async () => {
    await import("../src/extension/espn-content");
    const read = made.capture[0]!.fetch;
    await read("https://espn.test/before");
    agreement = false;
    await expect(read("https://espn.test/after")).rejects.toThrow("not agreed");
    expect(fetched).toEqual(["https://espn.test/before"]);
  });

  it("stops the ESPN league page's reads, both kinds", async () => {
    await import("../src/extension/espn-league-content");
    const league = made.reader[0]!.fetch;
    const history = made.share[0]!.read;
    await league("https://espn.test/league");
    await history("https://espn.test/history", {});
    agreement = false;
    await expect(league("https://espn.test/league-after")).rejects.toThrow("not agreed");
    expect(await history("https://espn.test/history-after", {})).toBeNull();
    expect(fetched).toEqual(["https://espn.test/league", "https://espn.test/history"]);
  });

  it("stops the Sleeper draft's read", async () => {
    await import("../src/extension/content");
    const read = made.overlay[0]!.readDraft!;
    await read("123456789012345678");
    const before = fetched.length;
    expect(before).toBeGreaterThan(0);
    agreement = false;
    expect(await read("123456789012345678")).toBeNull();
    expect(fetched).toHaveLength(before);
  });
});

/** Any part of `chrome` the worker touches while it starts: it exists and does nothing. */
function anything(overrides: Record<string, unknown> = {}): unknown {
  const parts = new Map<PropertyKey, unknown>(Object.entries(overrides));
  return new Proxy(function () {}, {
    get: (_target, key) => {
      if (key === "then") return undefined;
      if (!parts.has(key)) parts.set(key, anything());
      return parts.get(key);
    },
    apply: () => Promise.resolve(undefined),
  });
}

describe("an update from a version that did not ask", () => {
  async function update(kept: Record<string, unknown>) {
    let installed: (details: { reason: string }) => void = () => undefined;
    const openOptionsPage = vi.fn(() => Promise.resolve());
    const local = {
      get: () => Promise.resolve({ ...kept }),
      set: (items: Record<string, unknown>) => Promise.resolve(void Object.assign(kept, items)),
      remove: () => Promise.resolve(),
      setAccessLevel: () => Promise.resolve(),
    };
    const chrome = anything({
      runtime: anything({
        id: "handcuff",
        getURL: (path: string) => `chrome-extension://handcuff/${path}`,
        openOptionsPage,
        onInstalled: { addListener: (listener: typeof installed) => (installed = listener) },
      }),
      storage: anything({ local }),
    });
    vi.stubGlobal("chrome", chrome);
    for (const name of ["__OTC_DEV_BUILD__", "__OTC_SOURCE__", "__OTC_EXT__"])
      vi.stubGlobal(name, null);
    await import("../src/extension/background");
    installed({ reason: "update" });
    await new Promise((done) => setTimeout(done, 20));
    return { openOptionsPage, installed };
  }

  it("opens the settings page to ask, once", async () => {
    const { openOptionsPage, installed } = await update({});
    expect(openOptionsPage).toHaveBeenCalledTimes(1);
    installed({ reason: "update" });
    await new Promise((done) => setTimeout(done, 20));
    expect(openOptionsPage).toHaveBeenCalledTimes(1);
  });

  it("opens nothing for someone who has already agreed", async () => {
    const { CONSENT_KEY, CONSENT_VERSION } = await import("../src/extension/consent");
    const { openOptionsPage } = await update({
      [CONSENT_KEY]: { version: CONSENT_VERSION, at: 0 },
    });
    expect(openOptionsPage).not.toHaveBeenCalled();
  });
});
