import { describe, expect, it } from "vitest";

import {
  SleeperFeeder,
  HEARTBEAT_MS,
  type FeedDeps,
  type FeedFetch,
} from "../src/core/sleeper-feed";
import { FakeTimers, settle } from "./helpers";

const DRAFT = "1180000000000000101";

interface Call {
  method: string;
  url: string;
  body?: string | undefined;
}

function rig(options: { auction?: boolean; refuse?: number; sleeperDown?: boolean } = {}) {
  const timers = new FakeTimers();
  const calls: Call[] = [];
  const state = { picks: [{ pick_no: 1 }], refuse: options.refuse ?? 0, down: options.sleeperDown };
  const fetch: FeedFetch = (url, init) => {
    calls.push({ method: init.method, url, body: init.body });
    const reply = (ok: boolean, status: number, body: unknown) =>
      Promise.resolve({ ok, status, text: () => Promise.resolve(JSON.stringify(body)) });
    if (url.startsWith("https://api.sleeper.app/v1/")) {
      if (state.down)
        return Promise.resolve({ ok: false, status: 503, text: () => Promise.resolve("") });
      return reply(
        true,
        200,
        url.includes("/picks") ? state.picks : { type: options.auction ? "auction" : "snake" },
      );
    }
    if (state.refuse > 0) return reply(false, state.refuse, {});
    return reply(true, 200, { taken: true });
  };
  const deps: FeedDeps = {
    fetch,
    baseUrl: "https://server.test",
    token: "tok",
    setTimeout: (callback, ms) => timers.set(callback, ms),
    clearTimeout: (handle) => timers.clear(handle),
    now: () => timers.now(),
  };
  return { feeder: new SleeperFeeder(deps, DRAFT), timers, calls, state };
}

const posts = (calls: Call[]) => calls.filter((c) => c.method === "POST");
const sleeperReads = (calls: Call[]) => calls.filter((c) => c.method === "GET");

describe("handing a Sleeper draft's picks to the server", () => {
  it("reads Sleeper and posts the picks with the token on the first call", async () => {
    const { feeder, calls } = rig();
    expect(await feeder.prime()).toBe(true);
    const [post] = posts(calls);
    expect(post?.url).toBe(`https://server.test/api/v1/sleeper/drafts/${DRAFT}/feed`);
    expect(JSON.parse(post?.body ?? "{}")).toEqual({
      picks: [{ pick_no: 1 }],
      draft: { type: "snake" },
    });
    expect(calls.every((c) => !c.url.includes("tok"))).toBe(true);
  });

  it("keeps posting on a heartbeat, the draft itself only now and then", async () => {
    const { feeder, timers, calls } = rig();
    await feeder.prime();
    feeder.start();
    for (let i = 0; i < 6; i += 1) {
      timers.advance(HEARTBEAT_MS);
      await settle();
    }
    expect(posts(calls).length).toBeGreaterThanOrEqual(6);
    const drafts = sleeperReads(calls).filter((c) => !c.url.includes("/picks"));
    expect(drafts.length).toBeLessThanOrEqual(3);
    feeder.stop();
  });

  it("reads again at once, and shortly after, when the page hears a pick", async () => {
    const { feeder, timers, calls } = rig();
    await feeder.prime();
    feeder.start();
    const before = posts(calls).length;
    feeder.pickSeen();
    timers.advance(1);
    await settle();
    expect(posts(calls).length).toBe(before + 1);
    timers.advance(700);
    await settle();
    expect(posts(calls).length).toBe(before + 2);
    feeder.stop();
  });

  it("feeds an auction's draft every couple of seconds", async () => {
    const { feeder, timers, calls } = rig({ auction: true });
    await feeder.prime();
    feeder.start();
    timers.advance(2_600);
    await settle();
    timers.advance(2_600);
    await settle();
    const bodies = posts(calls).map((p) => JSON.parse(p.body ?? "{}") as { draft?: unknown });
    expect(bodies.length).toBeGreaterThanOrEqual(3);
    expect(bodies.every((b) => b.draft !== undefined)).toBe(true);
    feeder.stop();
  });

  it("backs off when the server refuses, and says it was not taken", async () => {
    const { feeder, timers, calls } = rig({ refuse: 503 });
    expect(await feeder.prime()).toBe(false);
    feeder.start();
    const before = posts(calls).length;
    timers.advance(5_000);
    await settle();
    expect(posts(calls).length).toBe(before); // waits longer than it does when fed
    timers.advance(15_000);
    await settle();
    expect(posts(calls).length).toBe(before + 1);
    feeder.stop();
  });

  it("posts nothing when Sleeper does not answer", async () => {
    const { feeder, calls } = rig({ sleeperDown: true });
    expect(await feeder.prime()).toBe(false);
    expect(posts(calls)).toEqual([]);
  });

  it("sends an auction's draft along with a sale, without waiting its turn", async () => {
    const { feeder, timers, calls, state } = rig({ auction: true });
    await feeder.prime();
    state.picks = [{ pick_no: 1 }, { pick_no: 2 }];
    feeder.start();
    feeder.pickSeen();
    timers.advance(1);
    await settle();
    const last = JSON.parse(posts(calls).at(-1)?.body ?? "{}") as {
      picks: unknown[];
      draft?: unknown;
    };
    expect(last.picks).toHaveLength(2);
    expect(last.draft).toBeDefined();
    // A hint with no sale in it (a bid) reads the picks only.
    feeder.pickSeen();
    timers.advance(1);
    await settle();
    expect(JSON.parse(posts(calls).at(-1)?.body ?? "{}")).not.toHaveProperty("draft");
    feeder.stop();
  });

  it("stops for good, and takes only a Sleeper draft's number", async () => {
    const { feeder, timers, calls } = rig();
    feeder.start();
    feeder.stop();
    timers.advance(60_000);
    await settle();
    feeder.pickSeen();
    expect(calls).toEqual([]);
    expect(timers.waiting).toBe(0);
    const deps = rig().feeder as unknown as { deps: FeedDeps };
    expect(() => new SleeperFeeder(deps.deps, "abc")).toThrow(RangeError);
  });
});

describe("saying how the feed went (for diagnostics)", () => {
  it("starts with no try, then says ok", async () => {
    const { feeder } = rig();
    expect(feeder.state).toBe("no try yet");
    await feeder.prime();
    expect(feeder.state).toBe("ok");
  });

  it("names Sleeper's status when Sleeper refuses", async () => {
    const { feeder } = rig({ sleeperDown: true });
    await feeder.prime();
    expect(feeder.state).toBe("Sleeper answered 503");
  });

  it("names the server's status when the server refuses", async () => {
    const { feeder } = rig({ refuse: 429 });
    await feeder.prime();
    expect(feeder.state).toBe("the server answered 429 to the feed");
  });

  it("says a blocked request (a TypeError from fetch) is a network or CORS error, with no address", async () => {
    const feeder = new SleeperFeeder(
      {
        fetch: () => Promise.reject(new TypeError("Failed to fetch https://api.sleeper.app/x")),
        baseUrl: "https://server.test",
        token: "tok",
        setTimeout: () => 0,
        clearTimeout: () => undefined,
        now: () => 0,
      },
      DRAFT,
    );
    await feeder.prime();
    expect(feeder.state).toContain("CORS");
    expect(feeder.state).not.toContain("sleeper.app");
  });
});

describe("feed state words", () => {
  function failing(error: Error | null, body?: string) {
    return new SleeperFeeder(
      {
        fetch: () =>
          body === undefined
            ? Promise.reject(error ?? new Error("x"))
            : Promise.resolve({ ok: true, status: 200, text: () => Promise.resolve(body) }),
        baseUrl: "https://server.test",
        token: "tok",
        setTimeout: () => 0,
        clearTimeout: () => undefined,
        now: () => 0,
      },
      DRAFT,
    );
  }

  it.each(["TimeoutError", "AbortError"])("calls a %s a timeout", async (name) => {
    const error = new Error("x");
    error.name = name;
    const feeder = failing(error);
    await feeder.prime();
    expect(feeder.state).toBe("timed out");
  });

  it("says an answer too large to pass on is too large", async () => {
    const feeder = failing(null, "x".repeat(900_001));
    await feeder.prime();
    expect(feeder.state).toBe("Sleeper's answer was too large");
  });

  it("says an answer that isn't JSON isn't", async () => {
    const feeder = failing(null, "<html>");
    await feeder.prime();
    expect(feeder.state).toBe("Sleeper's answer was not JSON");
  });

  it("tells its listener each change of state once", async () => {
    const seen: string[] = [];
    const feeder = new SleeperFeeder(
      {
        fetch: () => Promise.reject(new TypeError("x")),
        baseUrl: "https://server.test",
        token: "tok",
        setTimeout: () => 0,
        clearTimeout: () => undefined,
        now: () => 0,
      },
      DRAFT,
      (state) => seen.push(state),
    );
    await feeder.prime();
    await feeder.prime();
    expect(seen).toHaveLength(1);
  });
});
