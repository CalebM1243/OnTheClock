/** The two content scripts that join a page to the extension (content.ts on Sleeper,
 * espn-league-content.ts on ESPN's league pages): whose messages they believe, which logins
 * they send where, and when they run at all. What they start has tests of its own and is
 * stood in for here, except the watch for sign-ins. */
import { CONSENT_MESSAGE } from "../src/extension/consent";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { SLEEPER_BLOCK } from "../src/core/auction-block";
import { SLEEPER_PICK_SEEN } from "../src/core/sleeper";
import { LEAGUE_PORT_NAME, SIGNED_IN } from "../src/extension/espn-league-note";
import { PORT_NAME } from "../src/extension/protocol";

const DRAFT = "1234567890";

type Told = (message: unknown) => void;

class Port {
  readonly name: string;
  readonly heard: Told[] = [];
  readonly gone: (() => void)[] = [];
  readonly postMessage = vi.fn();
  readonly disconnect = vi.fn();
  readonly onMessage = { addListener: (told: Told) => this.heard.push(told) };
  readonly onDisconnect = { addListener: (told: () => void) => this.gone.push(told) };
  constructor(name: string) {
    this.name = name;
  }
  says(message: unknown): void {
    for (const told of this.heard) told(message);
  }
  drops(): void {
    for (const told of this.gone) told();
  }
}

let ports: Port[];
let connect: ReturnType<typeof vi.fn>;
let answer: { ok: boolean; json: () => Promise<unknown>; text: () => Promise<string> };
let fetched: ReturnType<typeof vi.fn>;
let listening: { type: string; listener: EventListenerOrEventListenerObject }[];

beforeEach(() => {
  vi.resetModules();
  vi.useFakeTimers();
  ports = [];
  connect = vi.fn(({ name }: { name: string }) => {
    const port = new Port(name);
    ports.push(port);
    return port;
  });
  vi.stubGlobal("chrome", {
    runtime: {
      connect,
      getManifest: () => ({ version: "9.9.9" }),
      getURL: (path: string) => `chrome-extension://abc/${path}`,
      // The person has agreed; the worker's other answer is the welcome question's.
      sendMessage: vi.fn((message: { kind?: string }) =>
        Promise.resolve(message.kind === CONSENT_MESSAGE ? { agreed: true } : { first: false }),
      ),
      lastError: undefined,
    },
    storage: {
      sync: { area: "sync" },
      local: { area: "local" },
      onChanged: { addListener: vi.fn() },
    },
  });
  answer = {
    ok: true,
    json: () => Promise.resolve({ read: true }),
    text: () => Promise.resolve('{"read": true}'),
  };
  fetched = vi.fn(() => Promise.resolve(answer));
  vi.stubGlobal("fetch", fetched);
  // Each test starts the script again on the same page: its listeners go with it.
  listening = [];
  const add = window.addEventListener.bind(window);
  vi.spyOn(window, "addEventListener").mockImplementation(
    (type: string, listener: EventListenerOrEventListenerObject) => {
      listening.push({ type, listener });
      add(type, listener);
    },
  );
});

afterEach(() => {
  for (const { type, listener } of listening) window.removeEventListener(type, listener);
  vi.doUnmock("../src/extension/overlay");
  vi.doUnmock("../src/extension/espn-league");
  vi.doUnmock("../src/extension/espn-share-panel");
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

/** As in a frame inside the page (an advert, an embedded page). */
function inAFrame(): void {
  vi.spyOn(window, "top", "get").mockReturnValue({} as WindowProxy);
}

describe("Sleeper pages", () => {
  interface OverlayEnv {
    connect: () => {
      postMessage: (message: unknown) => void;
      disconnect: () => void;
      onMessage: (told: Told) => void;
      onDisconnect: (told: () => void) => void;
    };
    build: string;
    storage: unknown;
    readDraft: (draftId: string) => Promise<unknown>;
  }
  let env: OverlayEnv | undefined;
  const overlay = { start: vi.fn(), pickSeen: vi.fn(), block: vi.fn() };

  async function start(): Promise<OverlayEnv> {
    env = undefined;
    for (const spy of Object.values(overlay)) spy.mockClear();
    vi.doMock("../src/extension/overlay", () => ({
      Overlay: class {
        constructor(given: OverlayEnv) {
          env = given;
        }
        start = overlay.start;
        pickSeen = overlay.pickSeen;
        block = overlay.block;
      },
    }));
    await import("../src/extension/content");
    return env as unknown as OverlayEnv;
  }

  function posted(data: unknown, source: unknown = window): void {
    const event = new MessageEvent("message", { data });
    Object.defineProperty(event, "source", { value: source });
    window.dispatchEvent(event);
  }

  const PICK = { kind: SLEEPER_PICK_SEEN, draftId: DRAFT };
  const BLOCK = { kind: SLEEPER_BLOCK, draftId: DRAFT, news: { at: 5, block: null } };

  it("starts the panel once, with the build it is", async () => {
    const given = await start();
    expect(overlay.start).toHaveBeenCalledTimes(1);
    expect(given.build).toBe("9.9.9");
  });

  it("does nothing in a frame inside the page", async () => {
    inAFrame();
    expect(await start()).toBeUndefined();
    expect(overlay.start).not.toHaveBeenCalled();
    posted(PICK);
    expect(overlay.pickSeen).not.toHaveBeenCalled();
  });

  it("gives the panel the settings it may read, never the store with the key", async () => {
    expect((await start()).storage).toEqual({ area: "sync" });
  });

  it("speaks to the worker over a port with the name it expects", async () => {
    const line = (await start()).connect();
    expect(ports.map((port) => port.name)).toEqual([PORT_NAME]);
    const [heard, gone] = [vi.fn(), vi.fn()];
    line.onMessage(heard);
    line.onDisconnect(gone);
    ports[0]?.says({ kind: "state" });
    ports[0]?.drops();
    expect(heard).toHaveBeenCalledWith({ kind: "state" });
    expect(gone).toHaveBeenCalledTimes(1);
    line.postMessage({ kind: "follow" });
    expect(ports[0]?.postMessage).toHaveBeenCalledWith({ kind: "follow" });
    line.disconnect();
    expect(ports[0]?.disconnect).toHaveBeenCalledTimes(1);
  });

  it("reads a draft from Sleeper without the person's cookies", async () => {
    expect(await (await start()).readDraft(DRAFT)).toEqual({ read: true });
    const [url, init] = fetched.mock.calls[0] as [string, RequestInit];
    expect(url).toContain(`/draft/${DRAFT}`);
    expect(init.credentials).toBe("omit");
  });

  it("passes on a pick and the player up for bids", async () => {
    await start();
    posted(PICK);
    expect(overlay.pickSeen.mock.calls).toEqual([[DRAFT]]);
    expect(overlay.block).not.toHaveBeenCalled();
    posted(BLOCK);
    expect(overlay.block.mock.calls).toEqual([[DRAFT, { at: 5, block: null }]]);
    expect(overlay.pickSeen).toHaveBeenCalledTimes(1);
  });

  it("believes no other window, and nothing that isn't its own message", async () => {
    await start();
    posted(PICK, null);
    posted(BLOCK, { other: "window" });
    posted({ kind: SLEEPER_PICK_SEEN, draftId: "../../admin" });
    posted("hello");
    expect(overlay.pickSeen).not.toHaveBeenCalled();
    expect(overlay.block).not.toHaveBeenCalled();
  });
});

describe("ESPN league pages", () => {
  interface ReaderEnv {
    history: boolean;
    onNote: (note: string | null, page: { leagueId: string; season: number }) => void;
  }
  type Read = (url: string, headers: Record<string, string>) => Promise<unknown>;
  const PAGE = { leagueId: "123", season: 2027 };
  let reader: ReaderEnv | undefined;
  let read: Read | undefined;
  let order: string[];
  const signedIn = vi.fn();
  const setNote = vi.fn();

  async function start(): Promise<ReaderEnv> {
    reader = undefined;
    order = [];
    signedIn.mockClear();
    setNote.mockClear();
    vi.doMock("../src/extension/espn-league", async (original) => ({
      ...(await original<object>()),
      LeagueReader: class {
        constructor(given: ReaderEnv) {
          reader = given;
        }
        start = (): void => void order.push("reader");
        signedIn = signedIn;
      },
    }));
    vi.doMock("../src/extension/espn-share-panel", () => ({
      SharePanel: class {
        constructor(given: { read: Read }) {
          read = given.read;
        }
        start = (): void => void order.push("panel");
        setNote = setNote;
      },
    }));
    await import("../src/extension/espn-league-content");
    return reader as unknown as ReaderEnv;
  }

  const tell = (count: number, port = ports.at(-1)): void => port?.says({ kind: SIGNED_IN, count });

  it("starts the panel before the reader, so its first note has a place", async () => {
    expect((await start()).history).toBe(true);
    expect(order).toEqual(["panel", "reader"]);
  });

  it("does nothing in a frame inside the page", async () => {
    inAFrame();
    expect(await start()).toBeUndefined();
    expect(order).toEqual([]);
    expect(connect).not.toHaveBeenCalled();
  });

  it("reads ESPN with the person's login, and has nothing when ESPN refuses or fails", async () => {
    await start();
    expect(await read?.("https://espn.test/x", { "x-a": "1" })).toEqual({ read: true });
    const [url, init] = fetched.mock.calls[0] as [string, RequestInit];
    expect(url).toBe("https://espn.test/x");
    expect(init.credentials).toBe("include");
    expect(init.headers).toEqual({ "x-a": "1" });
    expect(init.signal).toBeInstanceOf(AbortSignal);
    answer.ok = false;
    expect(await read?.("https://espn.test/x", {})).toBeNull();
    fetched.mockRejectedValueOnce(new Error("offline"));
    expect(await read?.("https://espn.test/x", {})).toBeNull();
  });

  it("shows the note of the league it is about", async () => {
    (await start()).onNote("signin", PAGE);
    expect(setNote).toHaveBeenCalledTimes(1);
    expect(setNote.mock.calls[0]?.[0]).toMatchObject({ kind: "signin" });
  });

  it("says to reload the extension when the worker is from before an update", async () => {
    chrome.runtime.sendMessage = vi.fn(() => Promise.resolve(undefined));
    const before = window.location.href;
    const page = "https://fantasy.espn.com/football/team?leagueId=123&seasonId=2027";
    (window as unknown as { happyDOM: { setURL(url: string): void } }).happyDOM.setURL(page);
    await start();
    await vi.advanceTimersByTimeAsync(0);
    expect(order).toEqual(["panel"]);
    expect(setNote.mock.calls[0]?.[0]).toMatchObject({ kind: "updated" });
    (window as unknown as { happyDOM: { setURL(url: string): void } }).happyDOM.setURL(before);
  });

  it("reads again after a sign-in made while the read was failing", async () => {
    const page = await start();
    expect(ports.map((port) => port.name)).toEqual([LEAGUE_PORT_NAME]);
    tell(3); // the first count is only learned
    expect(signedIn).not.toHaveBeenCalled();
    page.onNote("signin", PAGE);
    expect(ports).toHaveLength(1); // still the first one
    tell(4);
    expect(signedIn).toHaveBeenCalledTimes(1);
  });

  it("lets go of the worker once the read is fine", async () => {
    const page = await start();
    page.onNote(null, PAGE);
    expect(ports[0]?.disconnect).toHaveBeenCalledTimes(1);
    vi.advanceTimersByTime(60_000);
    expect(ports).toHaveLength(1);
  });

  it("asks a worker that stopped again, while the read is failing", async () => {
    const page = await start();
    tell(3);
    page.onNote("signin", PAGE);
    ports[0]?.drops();
    vi.advanceTimersByTime(19_999);
    expect(ports).toHaveLength(1);
    vi.advanceTimersByTime(1);
    expect(ports).toHaveLength(2);
    tell(4); // signed in while the worker was stopped
    expect(signedIn).toHaveBeenCalledTimes(1);
  });

  it("goes on when the extension was reloaded under the page", async () => {
    connect.mockImplementation(() => {
      throw new Error("Extension context invalidated.");
    });
    const page = await start();
    expect(order).toEqual(["panel", "reader"]);
    expect(() => page.onNote("signin", PAGE)).not.toThrow();
  });
});
