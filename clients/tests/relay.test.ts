import { describe, expect, it, vi } from "vitest";

import { ChannelClient, type ChannelOptions } from "../src/core/channel";
import { demoMessages } from "../src/demo/scenario";
import type { WorkerFacts } from "../src/core/diagnostics";
import type { ToPage } from "../src/extension/protocol";
import { DraftRelay, MAX_PAGES, type ClientLike, type PagePort } from "../src/extension/relay";
import type { ServerSettings } from "../src/extension/settings";
import { FakeSocket, FakeTimers, demo, settle } from "./helpers";

class Page implements PagePort {
  readonly got: ToPage[] = [];
  /** What the worker said about itself (for diagnostics), kept apart from the rest. */
  readonly facts: WorkerFacts[] = [];
  gone = false;
  breaks = false;
  postMessage(message: ToPage): void {
    if (this.breaks) throw new Error("port closed");
    if (message.kind === "facts") this.facts.push(message.facts);
    else this.got.push(message);
  }
  disconnect(): void {
    this.gone = true;
  }
}

class Client implements ClientLike {
  started = 0;
  retried = 0;
  stopped = 0;
  onlines = 0;
  hints = 0;
  constructor(readonly options: ChannelOptions) {}
  pickSeen(): boolean {
    this.hints += 1;
    return true;
  }
  start(): void {
    this.started += 1;
  }
  retry(): void {
    this.retried += 1;
  }
  offlines = 0;
  offline(): void {
    this.offlines += 1;
  }
  online(): void {
    this.onlines += 1;
  }
  stop(): void {
    this.stopped += 1;
  }
}

function rig(
  settings: ServerSettings | Error = { serverUrl: "https://example.test", token: "tok" },
) {
  const clients: Client[] = [];
  const state = { settings, refuse: false };
  const openSettings = vi.fn();
  const log = vi.fn();
  const relay = new DraftRelay({
    loadSettings: () =>
      state.settings instanceof Error
        ? Promise.reject(state.settings)
        : Promise.resolve(state.settings),
    openSettings,
    log,
    createClient: (options) => {
      if (state.refuse) throw new RangeError("a draft id is a number");
      const client = new Client(options);
      clients.push(client);
      return client;
    },
  });
  return { relay, clients, state, openSettings, log };
}

const WATCH = { kind: "watch", draftId: "123", slot: 7 };

describe("DraftRelay handing a Sleeper draft to the server", () => {
  function fed(serverUrl = "https://example.test") {
    const fail = { server: 0 };
    const timers = new FakeTimers();
    const urls: string[] = [];
    const order: string[] = [];
    const clients: Client[] = [];
    const relay = new DraftRelay({
      loadSettings: () => Promise.resolve({ serverUrl, token: "tok" }),
      openSettings: () => undefined,
      createClient: (options) => {
        const client = new Client(options);
        const start = client.start.bind(client);
        client.start = () => {
          order.push("channel");
          start();
        };
        clients.push(client);
        return client;
      },
      feed: {
        fetch: (url, init) => {
          urls.push(url);
          if (init.method === "POST") order.push("feed");
          const body = url.includes("sleeper.app") ? "[]" : '{"taken":true}';
          if (!url.includes("sleeper.app") && fail.server > 0)
            return Promise.resolve({
              ok: false,
              status: fail.server,
              text: () => Promise.resolve(""),
            });
          return Promise.resolve({ ok: true, status: 200, text: () => Promise.resolve(body) });
        },
        setTimeout: (callback, ms) => timers.set(callback, ms),
        clearTimeout: (handle) => timers.clear(handle),
        now: () => timers.now(),
      },
    });
    return { relay, timers, urls, order, clients, fail };
  }

  it("feeds the server before it opens the channel, and keeps feeding while the page stays", async () => {
    const { relay, timers, urls, order } = fed();
    const page = new Page();
    relay.connected(page);
    relay.received(page, WATCH);
    await settle();
    expect(order).toEqual(["feed", "channel"]);
    const posted = () => urls.filter((u) => u.endsWith("/api/v1/sleeper/drafts/123/feed")).length;
    expect(posted()).toBe(1);
    timers.advance(10_000);
    await settle();
    expect(posted()).toBe(2);
    relay.received(page, { kind: "pickSeen" });
    timers.advance(1);
    await settle();
    expect(posted()).toBe(3);
    timers.advance(1_500); // clear of the second's follow-ups' end
    await settle();
    const beforeBlock = posted();
    relay.received(page, { kind: "blockSeen" }); // the feeder reads at once
    timers.advance(1);
    await settle();
    expect(posted()).toBe(beforeBlock + 1);
    timers.advance(6_000); // past the follow-ups of the block read
    await settle();
    const beforeDraft = posted();
    relay.received(page, { kind: "draftSeen" }); // the feeder reads the draft at once
    timers.advance(1);
    await settle();
    expect(posted()).toBe(beforeDraft + 1);
    relay.disconnected(page);
    timers.advance(60_000);
    await settle();
    expect(posted()).toBe(beforeDraft + 1);
  });

  it("tells the page the server's origin and the feed's state, and again when the feed's state changes", async () => {
    const { relay, timers, fail } = fed("https://ontheclock-production.up.railway.app");
    const page = new Page();
    relay.connected(page);
    relay.received(page, WATCH);
    await settle();
    expect(page.facts.at(-1)).toEqual({
      server: "https://ontheclock-production.up.railway.app",
      feed: "ok",
    });
    fail.server = 503;
    timers.advance(10_000);
    await settle();
    expect(page.facts.at(-1)?.feed).toBe("the server answered 503 to the feed");
    fail.server = 0;
    timers.advance(60_000);
    await settle();
    expect(page.facts.at(-1)?.feed).toBe("ok");
  });

  it("does not feed an ESPN draft, which the extension already sends frame by frame", async () => {
    const { relay, urls, clients } = fed();
    const page = new Page();
    relay.connected(page);
    relay.received(page, { kind: "watch", draftId: `espn-${"a".repeat(32)}`, slot: 1 });
    await settle();
    expect(urls).toEqual([]);
    expect(clients).toHaveLength(1);
  });

  it("stops feeding once the channel has stopped for good, and feeds again when it starts again", async () => {
    const { relay, timers, urls, clients } = fed();
    const page = new Page();
    relay.connected(page);
    relay.received(page, WATCH);
    await settle();
    const posted = () => urls.filter((u) => u.endsWith("/api/v1/sleeper/drafts/123/feed")).length;
    const client = clients[0]!;
    client.options.onStatus({ phase: "open" });
    // The draft is over: the server said so and closed the channel.
    client.options.onStatus({ phase: "stopped", reason: "finished", detail: "" });
    const before = posted();
    const sleeperReads = urls.length;
    timers.advance(10 * 60_000);
    await settle();
    expect(posted()).toBe(before);
    expect(urls).toHaveLength(sleeperReads);
    expect(timers.waiting).toBe(0);
    expect(page.got.at(-1)).toEqual({
      kind: "status",
      status: { phase: "stopped", reason: "finished", detail: "" },
    });
    // The person pressed Retry and the channel is back: so is the feed, at once.
    relay.received(page, { kind: "retry" });
    expect(client.retried).toBe(1);
    client.options.onStatus({ phase: "connecting", attempt: 1 });
    await settle();
    expect(posted()).toBe(before + 1);
    timers.advance(10_000);
    await settle();
    expect(posted()).toBe(before + 2);
    // Only one feeder: a second "connecting" (a reconnect) makes no other.
    client.options.onStatus({ phase: "connecting", attempt: 2 });
    await settle();
    timers.advance(10_000);
    await settle();
    expect(posted()).toBe(before + 3);
    relay.disconnected(page);
    timers.advance(60_000);
    await settle();
    expect(posted()).toBe(before + 3);
    expect(timers.waiting).toBe(0);
  });

  it("makes no feeder for a channel's word that comes after its page went", async () => {
    const { relay, timers, urls, clients } = fed();
    const page = new Page();
    relay.connected(page);
    relay.received(page, WATCH);
    await settle();
    const client = clients[0]!;
    client.options.onStatus({ phase: "stopped", reason: "gaveUp", detail: "" });
    relay.disconnected(page);
    urls.length = 0;
    client.options.onStatus({ phase: "connecting", attempt: 1 });
    timers.advance(60_000);
    await settle();
    expect(urls).toEqual([]);
    expect(timers.waiting).toBe(0);
  });

  it("starts over, with no old feeder left, when the page asks for another draft", async () => {
    const { relay, timers, urls } = fed();
    const page = new Page();
    relay.connected(page);
    relay.received(page, WATCH);
    await settle();
    relay.received(page, { kind: "watch", draftId: "456", slot: 2 });
    await settle();
    urls.length = 0;
    timers.advance(10_000);
    await settle();
    expect(urls.filter((u) => u.includes("/drafts/123/"))).toEqual([]);
    expect(urls.some((u) => u.includes("/drafts/456/feed"))).toBe(true);
  });
});

describe("DraftRelay", () => {
  it("opens one channel for a page and passes on what it says", async () => {
    const { relay, clients, log } = rig();
    const page = new Page();
    relay.connected(page);
    relay.received(page, WATCH);
    await settle();
    expect(clients).toHaveLength(1);
    const client = clients[0]!;
    expect(client.started).toBe(1);
    expect(client.options).toMatchObject({
      baseUrl: "https://example.test",
      draftId: "123",
      hello: { token: "tok", slot: 7, top: 150, advice: true, adviceTop: 40 },
    });
    const [live] = demoMessages(demo());
    client.options.onStatus({ phase: "open" });
    client.options.onMessage(live);
    client.options.onProblem?.("not JSON");
    expect(page.got).toEqual([
      { kind: "status", status: { phase: "open" } },
      { kind: "message", message: live },
    ]);
    expect(log).toHaveBeenCalledWith("not JSON");
    expect(JSON.stringify(page.got)).not.toContain("tok"); // the token stays in the worker
  });

  it("asks for the board only until a team is chosen, then starts over for the team", async () => {
    const { relay, clients } = rig();
    const page = new Page();
    relay.connected(page);
    relay.received(page, { kind: "watch", draftId: "123", slot: null });
    await settle();
    expect(clients[0]!.options.hello).toEqual({ token: "tok", report: true });
    relay.received(page, WATCH);
    await settle();
    expect(clients).toHaveLength(2);
    expect(clients[0]!.stopped).toBe(1);
    // What the first channel still says is no longer passed on.
    clients[0]!.options.onStatus({ phase: "open" });
    expect(page.got).toEqual([]);
    relay.received(page, WATCH); // the same again changes nothing
    await settle();
    expect(clients).toHaveLength(2);
  });

  it("closes the channel when the page goes", async () => {
    const { relay, clients } = rig();
    const page = new Page();
    relay.connected(page);
    relay.received(page, WATCH);
    await settle();
    relay.disconnected(page);
    expect(clients[0]!.stopped).toBe(1);
    expect(relay.size).toBe(0);
    relay.received(page, WATCH); // a late message from it is ignored
    clients[0]!.options.onStatus({ phase: "open" });
    await settle();
    expect(clients).toHaveLength(1);
    expect(page.got).toEqual([]);
  });

  it("drops a page whose port has broken", async () => {
    const { relay, clients } = rig();
    const page = new Page();
    relay.connected(page);
    relay.received(page, WATCH);
    await settle();
    page.breaks = true;
    clients[0]!.options.onStatus({ phase: "open" });
    expect(relay.size).toBe(0);
    expect(clients[0]!.stopped).toBe(1);
  });

  it("leaves no connection open for a page that went while its channel waited to retry", async () => {
    // The tab closed, and the port broke before word of it came: the retry that falls
    // due then finds the port broken, and the channel is stopped from inside its own
    // status call.
    const timers = new FakeTimers();
    const sockets: FakeSocket[] = [];
    const relay = new DraftRelay({
      loadSettings: () => Promise.resolve({ serverUrl: "https://example.test", token: "t" }),
      openSettings: vi.fn(),
      createClient: (options) =>
        new ChannelClient({
          ...options,
          timers,
          random: () => 0.5,
          createSocket: (url) => {
            const socket = new FakeSocket(url);
            sockets.push(socket);
            return socket;
          },
        }),
    });
    const page = new Page();
    relay.connected(page);
    relay.received(page, WATCH);
    await settle();
    sockets[0]!.drop(1006);
    page.breaks = true;
    timers.advance(600_000);
    expect(relay.size).toBe(0);
    expect(sockets).toHaveLength(1);
    expect(timers.waiting).toBe(0);
  });

  it("does not tell the page the old channel stopped when the person picks another team", async () => {
    const timers = new FakeTimers();
    const relay = new DraftRelay({
      loadSettings: () => Promise.resolve({ serverUrl: "https://example.test", token: "t" }),
      openSettings: vi.fn(),
      createClient: (options) =>
        new ChannelClient({ ...options, timers, createSocket: (url) => new FakeSocket(url) }),
    });
    const page = new Page();
    relay.connected(page);
    relay.received(page, WATCH);
    await settle();
    page.got.length = 0;
    relay.received(page, { kind: "watch", draftId: "123", slot: 2 });
    await settle();
    // The old channel's "stopped" would show the panel as stopped until the new one
    // says something; only the new channel speaks.
    expect(page.got).toEqual([{ kind: "status", status: { phase: "connecting", attempt: 1 } }]);
    relay.disconnected(page);
  });

  it("drops a failed settings read for a request the page has since replaced", async () => {
    let calls = 0;
    let failFirst: (error: Error) => void = () => undefined;
    const clients: Client[] = [];
    const relay = new DraftRelay({
      loadSettings: () => {
        calls += 1;
        if (calls === 1)
          return new Promise<ServerSettings>((_resolve, reject) => {
            failFirst = reject;
          });
        return Promise.resolve({ serverUrl: "https://example.test", token: "t" });
      },
      openSettings: vi.fn(),
      createClient: (options) => {
        const client = new Client(options);
        clients.push(client);
        return client;
      },
    });
    const page = new Page();
    relay.connected(page);
    relay.received(page, WATCH);
    relay.received(page, { kind: "watch", draftId: "123", slot: 2 });
    await settle();
    clients[0]!.options.onStatus({ phase: "open" });
    failFirst(new Error("storage"));
    await settle();
    expect(page.got).toEqual([{ kind: "status", status: { phase: "open" } }]);
  });

  it("says the extension is not set up instead of connecting nowhere", async () => {
    for (const [settings, why] of [
      [{ serverUrl: "", token: "" }, "Nothing is set up yet."],
      [
        { serverUrl: "http://example.test", token: "" },
        "The address must start with https:// (http:// only for localhost).",
      ],
      [new Error("storage"), "The saved settings could not be read."],
    ] as const) {
      const { relay, clients } = rig(settings);
      const page = new Page();
      relay.connected(page);
      relay.received(page, WATCH);
      await settle();
      expect(clients).toHaveLength(0);
      expect(page.got).toEqual([
        { kind: "status", status: { phase: "stopped", reason: "unconfigured", detail: why } },
      ]);
    }
  });

  it("starts every page over when the settings change", async () => {
    const { relay, clients, state } = rig({ serverUrl: "", token: "" });
    const page = new Page();
    const idle = new Page();
    relay.connected(page);
    relay.connected(idle);
    relay.received(page, WATCH);
    await settle();
    state.settings = { serverUrl: "http://127.0.0.1:8000", token: "" };
    relay.settingsChanged();
    await settle();
    expect(clients).toHaveLength(1);
    expect(clients[0]!.options.baseUrl).toBe("http://127.0.0.1:8000");
    state.settings = { serverUrl: "https://other.test", token: "new" };
    relay.settingsChanged();
    await settle();
    expect(clients[0]!.stopped).toBe(1);
    expect(clients[1]!.options).toMatchObject({
      baseUrl: "https://other.test",
      hello: { token: "new" },
    });
  });

  it("uses only the newest request when a page asks twice while the settings are read", async () => {
    const { relay, clients } = rig();
    const page = new Page();
    relay.connected(page);
    relay.received(page, WATCH);
    relay.received(page, { kind: "watch", draftId: "456", slot: 2 });
    await settle();
    expect(clients.map((client) => client.options.draftId)).toEqual(["456"]);
  });

  it("opens the Practice page for the draft asked about, and for nothing the page makes up", () => {
    const openPractice = vi.fn();
    const relay = new DraftRelay({
      loadSettings: () => Promise.resolve({ serverUrl: "https://example.test", token: "t" }),
      openSettings: () => undefined,
      openPractice,
    });
    const page = new Page();
    relay.connected(page);
    relay.received(page, { kind: "openPractice", draftId: "1180000000000000990", slot: 3 });
    expect(openPractice).toHaveBeenCalledWith("1180000000000000990", 3);
    relay.received(page, { kind: "openPractice", draftId: "https://evil.example/", slot: 3 });
    relay.received(page, { kind: "openPractice", draftId: "123", slot: 99 });
    expect(openPractice).toHaveBeenCalledOnce();
  });

  it("retries, opens the settings and ignores pings and nonsense", async () => {
    const { relay, clients, openSettings, state } = rig({ serverUrl: "", token: "" });
    const page = new Page();
    relay.connected(page);
    relay.received(page, { kind: "retry" }); // nothing to retry yet
    relay.received(page, WATCH);
    await settle();
    state.settings = { serverUrl: "https://example.test", token: "" };
    relay.received(page, { kind: "retry" }); // no channel yet: reads the settings again
    await settle();
    expect(clients).toHaveLength(1);
    relay.received(page, { kind: "retry" });
    expect(clients[0]!.retried).toBe(1);
    relay.received(page, { kind: "openSettings" });
    expect(openSettings).toHaveBeenCalledTimes(1);
    const before = page.got.length;
    relay.received(page, { kind: "ping" });
    relay.received(page, { kind: "pickSeen" });
    expect(clients[0]!.hints).toBe(1); // passed on to the channel, which paces it
    relay.received(page, { kind: "blockSeen" });
    expect(clients[0]!.hints).toBe(1); // not to the channel: the server takes no hints in an auction
    relay.received(page, { kind: "online" });
    expect(clients[0]!.onlines).toBe(1); // the network is back: the channel tries now
    relay.received(page, { kind: "offline" });
    expect(clients[0]!.offlines).toBe(1); // the network is gone: the channel drops now
    relay.received(page, { kind: "watch", draftId: "../x", slot: 1 });
    relay.received(page, "retry");
    await settle();
    expect(clients).toHaveLength(1);
    expect(page.got).toHaveLength(before);
  });

  it("reports a channel that can't be set up", async () => {
    const { relay, state } = rig();
    state.refuse = true;
    const page = new Page();
    relay.connected(page);
    relay.received(page, WATCH);
    await settle();
    expect(page.got).toEqual([
      {
        kind: "status",
        status: { phase: "stopped", reason: "unconfigured", detail: "a draft id is a number" },
      },
    ]);
  });

  it("serves a bounded number of pages", () => {
    const { relay } = rig();
    const pages = Array.from({ length: MAX_PAGES + 1 }, () => new Page());
    for (const page of pages) relay.connected(page);
    expect(relay.size).toBe(MAX_PAGES);
    expect(pages.map((page) => page.gone)).toEqual([
      ...Array.from({ length: MAX_PAGES }, () => false),
      true,
    ]);
  });

  it("works with the real channel client when none is passed in", async () => {
    const relay = new DraftRelay({
      loadSettings: () => Promise.resolve({ serverUrl: "https://example.test", token: "" }),
      openSettings: () => undefined,
    });
    const sockets: string[] = [];
    vi.stubGlobal(
      "WebSocket",
      class {
        constructor(url: string) {
          sockets.push(url);
        }
        close(): void {}
      },
    );
    try {
      const page = new Page();
      relay.connected(page);
      relay.received(page, WATCH);
      await settle();
      expect(sockets).toEqual(["wss://example.test/api/v1/sleeper/drafts/123/channel"]);
      expect(page.got[0]).toEqual({ kind: "status", status: { phase: "connecting", attempt: 1 } });
      relay.disconnected(page);
    } finally {
      vi.unstubAllGlobals();
    }
  });
});

describe("DraftRelay telling the page what the diagnostics need", () => {
  it("names the server and never the key", async () => {
    const r = rig({ serverUrl: "https://example.test", token: "secret-token-value" });
    const page = new Page();
    r.relay.connected(page);
    r.relay.received(page, WATCH);
    await settle();
    expect(page.facts).toEqual([{ server: "https://example.test", feed: "not used" }]);
    expect(JSON.stringify(page.got)).not.toContain("secret-token-value");
  });
});

describe("DraftRelay when the page moves on while a watch is being set up", () => {
  it("reads and sends nothing more when the agreement is withdrawn during the first hand-over", async () => {
    const timers = new FakeTimers();
    const urls: string[] = [];
    let agreed = true;
    let answer = (): void => undefined;
    const relay = new DraftRelay({
      loadSettings: () =>
        Promise.resolve({ serverUrl: "https://example.test", token: "tok", agreed }),
      openSettings: () => undefined,
      createClient: (options) => new Client(options),
      feed: {
        fetch: (url) => {
          urls.push(url);
          return new Promise((resolve) => {
            answer = () => resolve({ ok: true, status: 200, text: () => Promise.resolve("[]") });
          });
        },
        setTimeout: (callback, ms) => timers.set(callback, ms),
        clearTimeout: (handle) => timers.clear(handle),
        now: () => timers.now(),
      },
    });
    const page = new Page();
    relay.connected(page);
    relay.received(page, WATCH);
    await settle();
    expect(urls).toHaveLength(1);
    agreed = false;
    relay.settingsChanged();
    await settle();
    answer();
    await settle();
    timers.advance(60_000);
    await settle();
    expect(urls).toHaveLength(1);
  });

  it("opens a new channel for another draft followed from the same team", async () => {
    const r = rig();
    const page = new Page();
    r.relay.connected(page);
    r.relay.received(page, WATCH);
    await settle();
    r.relay.received(page, { ...WATCH, draftId: "456" });
    await settle();
    expect(r.clients.map((c) => c.options.draftId)).toEqual(["123", "456"]);
    expect(r.clients[0]?.stopped).toBe(1);
  });

  it("follows only the newest draft when the settings are slow to read", async () => {
    const reads: ((settings: ServerSettings) => void)[] = [];
    const opened: string[] = [];
    const relay = new DraftRelay({
      loadSettings: () => new Promise((resolve) => reads.push(resolve)),
      openSettings: () => undefined,
      createClient: (options) => {
        opened.push(options.draftId);
        return new Client(options);
      },
    });
    const page = new Page();
    relay.connected(page);
    relay.received(page, WATCH);
    relay.received(page, { ...WATCH, draftId: "456" });
    const settings = { serverUrl: "https://example.test", token: "tok" };
    reads[1]?.(settings);
    await settle();
    reads[0]?.(settings);
    await settle();
    expect(opened).toEqual(["456"]);
  });

  it("drops the old draft's feed when its first hand-over ends late", async () => {
    const timers = new FakeTimers();
    const held: (() => void)[] = [];
    const opened: string[] = [];
    const posts: string[] = [];
    const relay = new DraftRelay({
      loadSettings: () => Promise.resolve({ serverUrl: "https://example.test", token: "tok" }),
      openSettings: () => undefined,
      createClient: (options) => {
        opened.push(options.draftId);
        return new Client(options);
      },
      feed: {
        fetch: (url, init) => {
          if (init.method === "POST") posts.push(url);
          const body = url.includes("sleeper.app") ? "[]" : '{"taken":true}';
          const answer = { ok: true, status: 200, text: () => Promise.resolve(body) };
          // Only the first read of the old draft is slow.
          if (!url.includes("/draft/123/picks") || held.length > 0) return Promise.resolve(answer);
          return new Promise((resolve) => held.push(() => resolve(answer)));
        },
        setTimeout: (callback, ms) => timers.set(callback, ms),
        clearTimeout: (handle) => timers.clear(handle),
        now: () => timers.now(),
      },
    });
    const page = new Page();
    relay.connected(page);
    relay.received(page, WATCH);
    await settle();
    relay.received(page, { ...WATCH, draftId: "456" });
    await settle();
    held[0]?.();
    await settle();
    expect(opened).toEqual(["456"]);
    const oldPosts = () => posts.filter((url) => url.includes("/drafts/123/")).length;
    const before = oldPosts();
    timers.advance(60_000);
    await settle();
    expect(oldPosts()).toBe(before);
  });
});

describe("DraftRelay and a finished draft", () => {
  const WATCHED = { kind: "watch", draftId: "123", slot: 2 } as const;

  async function watching() {
    const over: boolean[] = [];
    let options: ChannelOptions | undefined;
    const relay = new DraftRelay({
      loadSettings: () =>
        Promise.resolve({ serverUrl: "https://otc.example.test", token: "t".repeat(40) }),
      openSettings: () => undefined,
      over: (_port, is) => over.push(is),
      createClient: (given) => {
        options = given;
        return new Client(given);
      },
    });
    const page = new Page();
    relay.connected(page);
    relay.received(page, WATCHED);
    await settle();
    over.length = 0;
    return { over, status: (s: Parameters<ChannelOptions["onStatus"]>[0]) => options?.onStatus(s) };
  }

  it("says the draft is over when its channel says so, and going again on a retry", async () => {
    const { over, status } = await watching();
    status({ phase: "stopped", reason: "finished", detail: "" });
    status({ phase: "connecting", attempt: 1 });
    expect(over).toEqual([true, false]);
  });

  it("takes a channel that gave up for a draft still going on", async () => {
    const { over, status } = await watching();
    status({ phase: "stopped", reason: "gaveUp", detail: "" });
    expect(over).toEqual([]);
  });
});

describe("the bye weeks for ESPN's room (#2810)", () => {
  const LIST = { season: "2027", byes: { BUF: 7 } };

  function byes(status: number) {
    const asked: string[] = [];
    const relay = new DraftRelay({
      loadSettings: () => Promise.resolve({ serverUrl: "https://example.test", token: "tok" }),
      openSettings: () => undefined,
      fetchTags: (url) => {
        asked.push(url);
        return Promise.resolve(new Response(JSON.stringify(LIST), { status }));
      },
    });
    const page = new Page();
    relay.connected(page);
    relay.received(page, { kind: "byes" });
    return { page, asked };
  }

  it("reads them once and passes them on", async () => {
    const { page, asked } = byes(200);
    await settle();
    expect(asked).toEqual(["https://example.test/api/v1/nfl/byes"]);
    expect(page.got).toEqual([{ kind: "byes", list: LIST }]);
  });

  it("asks again when the settings change, until it has them", async () => {
    let settings = { serverUrl: "https://example.test", token: "" };
    const relay = new DraftRelay({
      loadSettings: () => Promise.resolve(settings),
      openSettings: () => undefined,
      fetchTags: () =>
        Promise.resolve(new Response(JSON.stringify(LIST), { status: settings.token ? 200 : 401 })),
    });
    const page = new Page();
    relay.connected(page);
    relay.received(page, { kind: "byes" });
    await settle();
    expect(page.got).toEqual([]);
    settings = { ...settings, token: "tok" };
    relay.settingsChanged();
    await settle();
    relay.settingsChanged();
    await settle();
    expect(page.got.filter((message) => message.kind === "byes")).toHaveLength(1);
  });

  it.each([401, 404, 500])("says nothing on a %i", async (status) => {
    const { page } = byes(status);
    await settle();
    expect(page.got).toEqual([]);
  });
});
