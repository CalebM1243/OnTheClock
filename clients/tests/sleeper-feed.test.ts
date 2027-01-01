import { describe, expect, it } from "vitest";

import {
  SleeperFeeder,
  DRAFT_SEEN_GAP_MS,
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

function rig(
  options: {
    auction?: boolean;
    refuse?: number;
    sleeperDown?: boolean;
    picksNull?: boolean;
    draftDown?: boolean;
    serverThrows?: boolean;
    tradedDown?: boolean;
    tradedThrows?: boolean;
  } = {},
) {
  const timers = new FakeTimers();
  const calls: Call[] = [];
  const state = {
    picks: [{ pick_no: 1 }],
    refuse: options.refuse ?? 0,
    down: options.sleeperDown,
    /** Who Sleeper's draft says is up for bids. */
    nominated: "100",
    traded: [] as unknown[],
  };
  const fetch: FeedFetch = (url, init) => {
    calls.push({ method: init.method, url, body: init.body });
    const reply = (ok: boolean, status: number, body: unknown) =>
      Promise.resolve({ ok, status, text: () => Promise.resolve(JSON.stringify(body)) });
    if (url.startsWith("https://api.sleeper.app/v1/")) {
      if (state.down)
        return Promise.resolve({ ok: false, status: 503, text: () => Promise.resolve("") });
      if (options.picksNull && url.includes("/picks")) return reply(true, 200, null);
      if (url.includes("/traded_picks")) {
        if (options.tradedThrows) return Promise.reject(new TypeError("Failed to fetch"));
        if (options.tradedDown) return reply(false, 503, {});
        return reply(true, 200, state.traded);
      }
      if (options.draftDown && !url.includes("/picks"))
        return Promise.resolve({ ok: false, status: 503, text: () => Promise.resolve("") });
      return reply(
        true,
        200,
        url.includes("/picks")
          ? state.picks
          : options.auction
            ? { type: "auction", metadata: { nominated_player_id: state.nominated } }
            : { type: "snake" },
      );
    }
    if (options.serverThrows) return Promise.reject(new TypeError("Failed to fetch"));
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
      tradedPicks: [],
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
    const drafts = sleeperReads(calls).filter((c) => /\/draft\/\d+\?/.test(c.url));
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

  it("posts no picks when Sleeper does not answer, only the notice", async () => {
    const { feeder, calls } = rig({ sleeperDown: true });
    expect(await feeder.prime()).toBe(false);
    expect(posts(calls).map((c) => c.body)).toEqual([JSON.stringify({ unreadable: true })]);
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

describe("reading at once when the page hears a new player on the block", () => {
  const draftReads = (calls: Call[]) =>
    sleeperReads(calls).filter((c) => !c.url.includes("/picks")).length;

  async function auctionRig() {
    const r = rig({ auction: true });
    await r.feeder.prime();
    r.feeder.start();
    await settle();
    return r;
  }

  it("reads the picks and the draft now, and posts them together", async () => {
    const r = await auctionRig();
    const before = posts(r.calls).length;
    r.state.nominated = "200";
    r.timers.advance(1_000); // clear of the last early read, well inside the 2.5 s pace
    r.feeder.blockSeen();
    r.timers.advance(0);
    await settle();
    const after = posts(r.calls).slice(before);
    expect(after.length).toBe(1);
    const body = JSON.parse(after[0]?.body ?? "{}") as {
      draft?: { metadata?: { nominated_player_id?: string } };
    };
    expect(body.draft?.metadata?.nominated_player_id).toBe("200");
    r.feeder.stop();
  });

  it("reads again after the follow-ups while the draft still names the old player, then stops", async () => {
    const r = await auctionRig();
    r.timers.advance(1_000);
    const before = posts(r.calls).length;
    r.feeder.blockSeen(); // the draft still says "100"
    r.timers.advance(0);
    await settle();
    r.timers.advance(600);
    await settle();
    r.timers.advance(1_200);
    await settle();
    expect(posts(r.calls).length - before).toBe(3); // now, +600 ms, +1.2 s
    // Then back to the normal pace: nothing more for the next two seconds.
    r.timers.advance(2_000);
    await settle();
    expect(posts(r.calls).length - before).toBe(3);
    r.feeder.stop();
  });

  it("keeps the follow-ups when the sale is in the picks but the draft still names the old player", async () => {
    const r = await auctionRig();
    r.timers.advance(1_000);
    r.state.picks = [...r.state.picks, { pick_no: 2 }]; // the sale
    const before = posts(r.calls).length;
    r.feeder.blockSeen(); // the draft is a moment behind: still "100"
    r.timers.advance(0);
    await settle();
    r.state.nominated = "200";
    r.timers.advance(600);
    await settle();
    const bodies = posts(r.calls)
      .slice(before)
      .map((c) => c.body ?? "");
    expect(bodies).toHaveLength(2);
    expect(bodies[1]).toContain('"nominated_player_id":"200"');
    r.feeder.stop();
  });

  it("stops following up once the draft names the new player", async () => {
    const r = await auctionRig();
    r.timers.advance(1_000);
    const before = posts(r.calls).length;
    r.feeder.blockSeen();
    r.timers.advance(0);
    await settle(); // still "100"
    r.state.nominated = "200";
    r.timers.advance(600);
    await settle(); // now "200": the last follow-up is cancelled
    r.timers.advance(1_200);
    await settle();
    expect(posts(r.calls).length - before).toBe(2);
    r.feeder.stop();
  });

  it("reads at most twice a second, however many new players are heard", async () => {
    const r = await auctionRig();
    r.timers.advance(1_000);
    const before = draftReads(r.calls);
    for (let i = 0; i < 20; i += 1) {
      r.state.nominated = String(300 + i);
      r.feeder.blockSeen();
      r.timers.advance(40);
      await settle();
    }
    // 20 calls in 800 ms: one early read now and one when the half second is over (each
    // with its follow-ups at most), not twenty.
    r.timers.advance(5_000);
    await settle();
    expect(draftReads(r.calls) - before).toBeLessThanOrEqual(8);
    expect(draftReads(r.calls) - before).toBeGreaterThanOrEqual(2);
    r.feeder.stop();
  });

  it("reads for a player heard right after a sale once the gap is over, not never", async () => {
    const r = await auctionRig();
    r.timers.advance(1_000);
    r.feeder.blockSeen(); // the sale's empty block
    r.timers.advance(0);
    await settle();
    r.state.nominated = "777"; // the next player, 250 ms later
    r.timers.advance(250);
    const before = posts(r.calls).length;
    r.feeder.blockSeen();
    r.timers.advance(800); // the second is over: the deferred read goes
    await settle();
    const bodies = posts(r.calls)
      .slice(before)
      .map((c) => c.body ?? "");
    expect(bodies.some((b) => b.includes('"nominated_player_id":"777"'))).toBe(true);
    r.feeder.stop();
  });

  it("defers a change inside the gap even when the first read found the draft changed, and does so every time", async () => {
    const r = await auctionRig();
    for (const [first, second] of [
      ["200", "300"],
      ["400", "500"],
    ] as const) {
      r.timers.advance(1_000);
      r.state.nominated = first; // the draft already names him: no follow-up is pending
      r.feeder.blockSeen();
      r.timers.advance(0);
      await settle();
      r.timers.advance(250);
      r.state.nominated = second; // the next player, inside the gap
      const before = posts(r.calls).length;
      r.feeder.blockSeen();
      r.timers.advance(300); // 550 ms after the first read: the deferred read has gone
      await settle();
      const bodies = posts(r.calls)
        .slice(before)
        .map((c) => c.body ?? "");
      expect(bodies.some((b) => b.includes(`"nominated_player_id":"${second}"`))).toBe(true);
    }
    r.feeder.stop();
  });

  it("does not read early while backing off or after stop", async () => {
    const r = rig({ auction: true, refuse: 503 });
    await r.feeder.prime(); // the server refused: backing off
    const before = sleeperReads(r.calls).length;
    r.timers.advance(5_000);
    r.feeder.blockSeen();
    r.timers.advance(2_000); // a read would have gone by now (the back-off is 15 s)
    await settle();
    expect(sleeperReads(r.calls).length).toBe(before);
    r.feeder.stop();
    r.feeder.blockSeen();
    await settle();
    expect(sleeperReads(r.calls).length).toBe(before);
  });

  it("makes few Sleeper calls over ten minutes with a sale every 20 seconds", async () => {
    const r = await auctionRig();
    const start = sleeperReads(r.calls).length;
    for (let sale = 1; sale <= 30; sale += 1) {
      r.state.nominated = String(1000 + sale);
      r.state.picks = [...r.state.picks, { pick_no: sale + 1 }];
      r.feeder.blockSeen();
      for (let t = 0; t < 20_000; t += 500) {
        r.timers.advance(500);
        await settle();
      }
    }
    const perMinute = (sleeperReads(r.calls).length - start) / 10;
    // Sleeper allows 1,000 calls a minute for one address.
    expect(perMinute).toBeLessThan(100);
    r.feeder.stop();
  });
});

describe("saying that Sleeper cannot be read from here", () => {
  const unreadablePosts = (calls: Call[]) =>
    posts(calls).filter((c) => c.body === JSON.stringify({ unreadable: true }));

  it("tells the server once per run of failures, with no picks", async () => {
    const { feeder, timers, calls, state } = rig({ sleeperDown: true });
    await feeder.prime();
    expect(unreadablePosts(calls)).toHaveLength(1);
    expect(unreadablePosts(calls)[0]?.url).toBe(
      `https://server.test/api/v1/sleeper/drafts/${DRAFT}/feed`,
    );
    feeder.start();
    for (let i = 0; i < 5; i += 1) {
      timers.advance(120_000);
      await settle();
    }
    expect(sleeperReads(calls).length).toBeGreaterThan(3);
    expect(unreadablePosts(calls)).toHaveLength(1);
    // Sleeper comes back, then goes again: a new run of failures, told once more.
    state.down = false;
    timers.advance(120_000);
    await settle();
    expect(posts(calls).some((c) => c.body?.includes('"picks"'))).toBe(true);
    state.down = true;
    timers.advance(120_000);
    await settle();
    expect(unreadablePosts(calls)).toHaveLength(2);
    feeder.stop();
  });

  it("says nothing when it is the server that failed", async () => {
    const { feeder, calls } = rig({ refuse: 503 });
    expect(await feeder.prime()).toBe(false);
    expect(unreadablePosts(calls)).toHaveLength(0);
  });

  it("goes on as before when the server refuses the notice (an older server)", async () => {
    const { feeder, calls } = rig({ sleeperDown: true, refuse: 422 });
    expect(await feeder.prime()).toBe(false);
    await settle();
    expect(unreadablePosts(calls)).toHaveLength(1);
    expect(feeder.state).toBe("Sleeper answered 503");
  });

  it("tells the server when Sleeper's picks answer is JSON but no list", async () => {
    const { feeder, calls } = rig({ picksNull: true });
    expect(await feeder.prime()).toBe(false);
    expect(unreadablePosts(calls)).toHaveLength(1);
  });

  it("says nothing when the draft read failed but the picks were read and the server then failed", async () => {
    const { feeder, calls } = rig({ auction: true, draftDown: true, serverThrows: true });
    expect(await feeder.prime()).toBe(false);
    expect(unreadablePosts(calls)).toHaveLength(0);
  });

  it("is not sent after stop", async () => {
    const { feeder, calls } = rig({ sleeperDown: true });
    feeder.stop();
    await feeder.prime();
    expect(unreadablePosts(calls)).toHaveLength(0);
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

describe("the draft itself, between picks (#1213)", () => {
  const bodies = (calls: Call[]) =>
    posts(calls).map((p) => JSON.parse(p.body ?? "{}") as Record<string, unknown>);
  const tradedReads = (calls: Call[]) => calls.filter((c) => c.url.includes("/traded_picks"));

  it("sends the traded picks with the draft", async () => {
    const { feeder, state, calls } = rig();
    state.traded = [{ season: "2027", round: 2, roster_id: 3, owner_id: 8 }];
    await feeder.prime();
    expect(bodies(calls)[0]?.tradedPicks).toEqual(state.traded);
  });

  it("goes on with the picks and the draft when the trades can't be read", async () => {
    for (const options of [{ tradedDown: true }, { tradedThrows: true }]) {
      const { feeder, calls } = rig(options);
      expect(await feeder.prime()).toBe(true);
      expect(bodies(calls)).toEqual([{ picks: [{ pick_no: 1 }], draft: { type: "snake" } }]);
      expect(feeder.state).toBe("ok");
    }
  });

  it("leaves out trades that are not a list", async () => {
    const { feeder, state, calls } = rig();
    state.traded = { error: "no" } as unknown as unknown[];
    await feeder.prime();
    expect(bodies(calls)[0]).not.toHaveProperty("tradedPicks");
  });

  it("reads the draft and its trades at once when the page says the draft changed", async () => {
    const { feeder, timers, calls } = rig();
    await feeder.prime();
    feeder.start();
    timers.advance(1_000);
    feeder.draftSeen();
    timers.advance(1);
    await settle();
    expect(tradedReads(calls)).toHaveLength(2);
    expect(bodies(calls).at(-1)).toHaveProperty("draft");
    feeder.stop();
  });

  it("reads once more after a gap, however often the page says so", async () => {
    const { feeder, timers, calls } = rig();
    await feeder.prime();
    feeder.start();
    for (let i = 0; i < 20; i += 1) {
      feeder.draftSeen();
      timers.advance(100);
      await settle();
    }
    expect(tradedReads(calls)).toHaveLength(2);
    timers.advance(DRAFT_SEEN_GAP_MS);
    await settle();
    expect(tradedReads(calls)).toHaveLength(3);
    feeder.stop();
  });

  it("does not for an auction, whose draft is read every couple of seconds", async () => {
    const { feeder, timers, calls } = rig({ auction: true });
    await feeder.prime();
    feeder.start();
    const before = sleeperReads(calls).length;
    feeder.draftSeen();
    timers.advance(1);
    await settle();
    expect(sleeperReads(calls)).toHaveLength(before);
    feeder.stop();
  });

  it("does nothing once stopped", async () => {
    const { feeder, timers, calls } = rig();
    await feeder.prime();
    feeder.stop();
    feeder.draftSeen();
    timers.advance(60_000);
    await settle();
    expect(posts(calls)).toHaveLength(1);
  });
});
