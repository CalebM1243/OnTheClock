/**
 * Draft-night gaps in the extension's worker (what it passes to the draft page) and in
 * the "who is making this team's picks" word, found by breaking the code on purpose.
 * The common thread: an answer about the draft or team the page has LEFT must never
 * reach the page, and the panel must not be told something went fine when it did not.
 */
import { describe, expect, it, vi } from "vitest";

import type { ChannelOptions, ChannelStatus } from "../src/core/channel";
import {
  PRESENCE_TIMEOUT_MS,
  isPresence,
  presencePath,
  readSaid,
  sayPresence,
  type FetchLike,
} from "../src/core/presence";
import type { TagsFetch } from "../src/core/tags";
import type { ToPage } from "../src/extension/protocol";
import { DraftRelay, type ClientLike, type PagePort } from "../src/extension/relay";
import type { ServerSettings } from "../src/extension/settings";
import { FakeTimers, demo, settle } from "./helpers";
import { demoMessages } from "../src/demo/scenario";

class Page implements PagePort {
  readonly got: ToPage[] = [];
  readonly facts: ToPage[] = [];
  postMessage(message: ToPage): void {
    if (message.kind === "facts") this.facts.push(message);
    else this.got.push(message);
  }
  disconnect(): void {}
}

class Client implements ClientLike {
  started = 0;
  stopped = 0;
  hints = 0;
  constructor(readonly options: ChannelOptions) {}
  start(): void {
    this.started += 1;
  }
  retry(): void {}
  stop(): void {
    this.stopped += 1;
  }
  pickSeen(): boolean {
    this.hints += 1;
    return true;
  }
  online(): void {}
  offline(): void {}
}

const SETTINGS: ServerSettings = { serverUrl: "https://example.test", token: "tok" };
const WATCH = { kind: "watch", draftId: "123", slot: 7 } as const;
const tagsOf = (page: Page) => page.got.filter((m) => m.kind === "tags");

function rig(extra: Partial<ConstructorParameters<typeof DraftRelay>[0]> = {}) {
  const clients: Client[] = [];
  const state = { refuse: undefined as unknown, loads: 0 };
  const relay = new DraftRelay({
    loadSettings: () => Promise.resolve(SETTINGS),
    openSettings: () => undefined,
    createClient: (options) => {
      // eslint-disable-next-line @typescript-eslint/only-throw-error
      if (state.refuse !== undefined) throw state.refuse;
      const client = new Client(options);
      clients.push(client);
      return client;
    },
    ...extra,
  });
  return { relay, clients, state };
}

function tagsFetch(body: unknown, status = 200) {
  const calls: { url: string; headers: Record<string, string> }[] = [];
  let release: (() => void) | undefined;
  const fn: TagsFetch = (url, init) => {
    calls.push({ url, headers: init.headers });
    return new Promise((resolve) => {
      const answer = () => resolve({ status, json: () => Promise.resolve(body) });
      if (release === ("hold" as unknown)) return;
      release = answer;
    });
  };
  return { fn, calls, answer: () => release?.() };
}

const NOTES = [{ playerId: "sleeper:4034", tag: "target", note: "my guy" }];

describe("the person's tags reach the panel, once, and only the panel they are for", () => {
  it("passes the tags on once per watch, read with the key", async () => {
    const t = tagsFetch(NOTES);
    const { relay } = rig({ fetchTags: t.fn });
    const page = new Page();
    relay.connected(page);
    relay.received(page, WATCH);
    await settle();
    t.answer();
    await settle();
    expect(tagsOf(page)).toEqual([
      { kind: "tags", tags: [{ playerId: "sleeper:4034", tag: "target", note: "my guy" }] },
    ]);
    expect(t.calls).toHaveLength(1);
    expect(t.calls[0]?.url).toBe("https://example.test/api/v1/board/notes");
    expect(t.calls[0]?.headers.Authorization).toBe("Bearer tok");
  });

  it("sends nothing when tags cannot be read, or when no reader is set up", async () => {
    const bad = tagsFetch({ not: "a list" });
    const a = rig({ fetchTags: bad.fn });
    const pageA = new Page();
    a.relay.connected(pageA);
    a.relay.received(pageA, WATCH);
    await settle();
    bad.answer();
    await settle();
    expect(tagsOf(pageA)).toEqual([]);

    const b = rig();
    const pageB = new Page();
    b.relay.connected(pageB);
    b.relay.received(pageB, WATCH);
    await settle();
    expect(tagsOf(pageB)).toEqual([]);
  });

  it("drops tags that arrive after the page asked for another draft, or went", async () => {
    const first = tagsFetch(NOTES);
    let reads = 0;
    const second = tagsFetch([]);
    const fn: TagsFetch = (url, init) =>
      reads++ === 0 ? first.fn(url, init) : second.fn(url, init);
    const { relay } = rig({ fetchTags: fn });
    const page = new Page();
    relay.connected(page);
    relay.received(page, WATCH);
    await settle();
    relay.received(page, { kind: "watch", draftId: "456", slot: 2 }); // moved on
    await settle();
    first.answer(); // the old draft's notes arrive late
    await settle();
    expect(tagsOf(page)).toEqual([]);
    second.answer();
    await settle();
    expect(tagsOf(page)).toHaveLength(1);

    const gone = tagsFetch(NOTES);
    const g = rig({ fetchTags: gone.fn });
    const pageG = new Page();
    g.relay.connected(pageG);
    g.relay.received(pageG, WATCH);
    await settle();
    g.relay.disconnected(pageG);
    gone.answer();
    await settle();
    expect(tagsOf(pageG)).toEqual([]);
  });
});

describe("one channel per draft and team, and what a refusal tells the page", () => {
  it("asking again for the same draft and team changes nothing, another team starts over", async () => {
    const { relay, clients } = rig();
    const page = new Page();
    relay.connected(page);
    relay.received(page, WATCH);
    await settle();
    relay.received(page, WATCH);
    relay.received(page, { ...WATCH, slot: 8 });
    await settle();
    expect(clients).toHaveLength(2);
    relay.received(page, { ...WATCH, draftId: "999" });
    await settle();
    expect(clients).toHaveLength(3);
  });

  it("asks again for the same draft after the channel could not be set up", async () => {
    const { relay, clients, state } = rig();
    const page = new Page();
    relay.connected(page);
    state.refuse = new RangeError("bad address");
    relay.received(page, WATCH);
    await settle();
    expect(page.got).toEqual([
      {
        kind: "status",
        status: { phase: "stopped", reason: "unconfigured", detail: "bad address" },
      },
    ]);
    state.refuse = undefined;
    relay.received(page, WATCH); // the same ask must try again, not be called a repeat
    await settle();
    expect(clients).toHaveLength(1);
  });

  it("says something general when what was thrown is not an error, and tells nothing of the feed", async () => {
    const { relay, state } = rig();
    const page = new Page();
    relay.connected(page);
    state.refuse = "plain text";
    relay.received(page, WATCH);
    await settle();
    expect(page.got).toEqual([
      {
        kind: "status",
        status: {
          phase: "stopped",
          reason: "unconfigured",
          detail: "The connection could not be set up.",
        },
      },
    ]);
    expect(page.facts).toEqual([]); // no "feed" fact for a channel that never opened
  });

  it("passes on only the current channel's messages and statuses", async () => {
    const { relay, clients } = rig();
    const page = new Page();
    relay.connected(page);
    relay.received(page, WATCH);
    await settle();
    relay.received(page, { ...WATCH, slot: 8 });
    await settle();
    const [live] = demoMessages(demo());
    clients[0]!.options.onMessage(live);
    clients[0]!.options.onStatus({ phase: "open" });
    expect(page.got).toEqual([]);
    clients[1]!.options.onMessage(live);
    expect(page.got).toEqual([{ kind: "message", message: live }]);
  });

  it("a pick the draft page heard goes to the channel", async () => {
    const { relay, clients } = rig();
    const page = new Page();
    relay.connected(page);
    relay.received(page, WATCH);
    await settle();
    relay.received(page, { kind: "pickSeen" });
    expect(clients[0]!.hints).toBe(1);
  });
});

describe("the feeder follows the channel", () => {
  function fedRig() {
    const timers = new FakeTimers();
    const posts: string[] = [];
    const base = rig({
      feed: {
        fetch: (url, init) => {
          if (init.method === "POST") posts.push(url);
          const body = url.includes("sleeper.app") ? "[]" : '{"taken":true}';
          return Promise.resolve({ ok: true, status: 200, text: () => Promise.resolve(body) });
        },
        setTimeout: (cb, ms) => timers.set(cb, ms),
        clearTimeout: (h) => timers.clear(h),
        now: () => timers.now(),
      },
    });
    return { ...base, timers, posts };
  }
  const connecting: ChannelStatus = { phase: "connecting", attempt: 2 };

  it("starts a new feeder when the channel connects again after a stop, not before", async () => {
    const { relay, clients, timers, posts } = fedRig();
    const page = new Page();
    relay.connected(page);
    relay.received(page, WATCH);
    await settle();
    const [client] = clients;
    // Connecting while a feeder is already running changes nothing.
    client!.options.onStatus(connecting);
    await settle();
    const running = posts.length;
    timers.advance(10_000);
    await settle();
    expect(posts.length).toBe(running + 1); // one feeder: one post a heartbeat
    // The channel stops: the feeder stops with it.
    client!.options.onStatus({ phase: "stopped", reason: "gaveUp", detail: "" });
    timers.advance(60_000);
    await settle();
    expect(posts.length).toBe(running + 1);
    // Another stop does not make anything run.
    client!.options.onStatus({ phase: "waiting", attempt: 2, retryInMs: 1, why: "", code: 1006 });
    timers.advance(60_000);
    await settle();
    expect(posts.length).toBe(running + 1);
    // Starting again feeds again.
    client!.options.onStatus(connecting);
    await settle();
    expect(posts.length).toBe(running + 2);
    timers.advance(10_000);
    await settle();
    expect(posts.length).toBe(running + 3);
    relay.disconnected(page);
  });

  it("makes no feeder for a draft that was not fed, whatever the channel does", async () => {
    const { relay, clients, timers, posts } = fedRig();
    const page = new Page();
    relay.connected(page);
    relay.received(page, { kind: "watch", draftId: `espn-${"a".repeat(32)}`, slot: 3 });
    await settle();
    clients[0]!.options.onStatus({ phase: "stopped", reason: "gaveUp", detail: "" });
    clients[0]!.options.onStatus(connecting);
    timers.advance(60_000);
    await settle();
    expect(posts).toEqual([]);
  });
});

describe("a team's presence word, passed on by the worker", () => {
  it("is refused before a draft is watched", async () => {
    const fetch = vi.fn();
    const { relay } = rig({ fetch });
    const page = new Page();
    relay.connected(page);
    relay.received(page, { kind: "presence", slot: 3, presence: "autopick" });
    await settle();
    expect(fetch).not.toHaveBeenCalled();
    expect(page.got).toEqual([
      { kind: "presence", result: { ok: false, detail: "No draft is being followed yet." } },
    ]);
  });

  it("says the settings could not be read, or are not usable, and does not send", async () => {
    let settings: () => Promise<ServerSettings> = () => Promise.resolve(SETTINGS);
    const fetch = vi.fn();
    const { relay } = rig({ fetch, loadSettings: () => settings() });
    const page = new Page();
    relay.connected(page);
    relay.received(page, WATCH);
    await settle();
    settings = () => Promise.reject(new Error("storage"));
    relay.received(page, { kind: "presence", slot: 3, presence: "autopick" });
    await settle();
    settings = () => Promise.resolve({ serverUrl: "", token: "" });
    relay.received(page, { kind: "presence", slot: 3, presence: "autopick" });
    await settle();
    expect(fetch).not.toHaveBeenCalled();
    const details = page.got.flatMap((m) =>
      m.kind === "presence" && !m.result.ok ? [m.result.detail] : [],
    );
    expect(details).toHaveLength(2);
    expect(details[0]).toBe("The saved settings could not be read.");
    expect(details[1]).not.toBe(details[0]);
  });

  it("does not tell the page about a word said for a team it has since left", async () => {
    let answer: (() => void) | undefined;
    const fetch: FetchLike = () =>
      new Promise((resolve) => {
        answer = () =>
          resolve({
            ok: true,
            status: 200,
            json: () => Promise.resolve({ teams: [{ slot: 3, presence: "autopick" }] }),
          });
      });
    const { relay } = rig({ fetch });
    const page = new Page();
    relay.connected(page);
    relay.received(page, WATCH);
    await settle();
    relay.received(page, { kind: "presence", slot: 3, presence: "autopick" });
    await settle();
    relay.received(page, { ...WATCH, slot: 9 });
    await settle();
    answer?.();
    await settle();
    expect(page.got.filter((m) => m.kind === "presence")).toEqual([]);

    // And when the page itself is gone the answer goes nowhere.
    const second = rig({ fetch });
    const pageB = new Page();
    second.relay.connected(pageB);
    second.relay.received(pageB, WATCH);
    await settle();
    second.relay.received(pageB, { kind: "presence", slot: 3, presence: "autopick" });
    await settle();
    second.relay.disconnected(pageB);
    answer?.();
    await settle();
    expect(pageB.got.filter((m) => m.kind === "presence")).toEqual([]);
  });
});

describe("reading the server's answer about presence", () => {
  const team = (slot: unknown, presence: unknown = "present") => ({ slot, presence });

  it("keeps slots 1 to 64 and whole numbers only", () => {
    expect(readSaid({ teams: [team(1), team(64)] })).toHaveLength(2);
    for (const bad of [0, 65, 1.5, -1, "3", null, undefined]) {
      expect(readSaid({ teams: [team(bad)] })).toBeNull();
    }
  });

  it("takes 64 teams and not 65, and only a list of objects", () => {
    expect(readSaid({ teams: Array.from({ length: 64 }, (_, i) => team(i + 1)) })).toHaveLength(64);
    expect(readSaid({ teams: Array.from({ length: 65 }, () => team(1)) })).toBeNull();
    expect(readSaid({ teams: "nope" })).toBeNull();
    expect(readSaid({ teams: [null] })).toBeNull();
    expect(readSaid({ teams: ["x"] })).toBeNull();
    expect(readSaid([])).toBeNull();
    expect(readSaid("x")).toBeNull();
    expect(readSaid(null)).toBeNull();
    expect(readSaid({ teams: [team(1, "robot")] })).toBeNull();
  });

  it("knows the three words (auto, autopick, present) and nothing else", () => {
    for (const word of ["auto", "autopick", "present"]) expect(isPresence(word)).toBe(true);
    for (const bad of ["Autopick", "", 3, null, undefined, {}]) expect(isPresence(bad)).toBe(false);
  });

  it("names the right route for a Sleeper draft and an ESPN feed", () => {
    expect(presencePath("12/3", 4)).toBe("/api/v1/sleeper/drafts/12%2F3/presence?slot=4");
    expect(presencePath(`espn-${"b".repeat(32)}`, 4)).toBe(
      `/api/v1/espn/feeds/espn-${"b".repeat(32)}/presence?slot=4`,
    );
  });
});

describe("what a refused word says", () => {
  const send = (status: number) =>
    sayPresence(
      {
        fetch: () => Promise.resolve({ ok: false, status, json: () => Promise.resolve({}) }),
        baseUrl: "https://example.test",
        token: "t",
        setTimeout: () => 0,
        clearTimeout: () => undefined,
      },
      "123",
      3,
      "autopick",
    );

  it("tells a refused key from a draft the server is not following, and a busy server", async () => {
    const a = await send(401);
    const b = await send(403);
    const c = await send(404);
    const d = await send(429);
    const e = await send(500);
    expect(a).toEqual(b);
    expect(a.ok ? "" : a.detail).toContain("access key");
    expect(c.ok ? "" : c.detail).toContain("aren't following");
    expect(d.ok ? "" : d.detail).toContain("We're busy");
    expect(e.ok ? "" : e.detail).toContain("(500)");
  });

  it("stops its own timer when it is done, and aborts at ten seconds", async () => {
    const cleared: unknown[] = [];
    let aborted = false;
    let fire: () => void = () => undefined;
    const result = sayPresence(
      {
        fetch: (_url, init) =>
          new Promise((_resolve, reject) => {
            init.signal.addEventListener("abort", () => {
              aborted = true;
              reject(new Error("aborted"));
            });
          }),
        baseUrl: "https://example.test",
        token: "t",
        setTimeout: (cb, ms) => {
          expect(ms).toBe(PRESENCE_TIMEOUT_MS);
          expect(PRESENCE_TIMEOUT_MS).toBe(10_000);
          fire = cb;
          return "handle";
        },
        clearTimeout: (h) => cleared.push(h),
      },
      "123",
      3,
      "autopick",
    );
    fire();
    expect(await result).toEqual({
      ok: false,
      detail: "We can't connect. Check your internet, then try again.",
    });
    expect(aborted).toBe(true);
    expect(cleared).toEqual(["handle"]);
  });
});
