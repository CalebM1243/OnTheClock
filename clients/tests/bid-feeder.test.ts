import { describe, expect, it } from "vitest";

import { BidFeeder } from "../src/extension/bid-feeder";
import { SleeperFeeder, type FeedDeps, type FeedFetch } from "../src/core/sleeper-feed";
import { FakeTimers, settle } from "./helpers";

const DRAFT = "1180000000000000101";

interface Said {
  picks?: unknown[];
  draft?: { metadata?: { nominated_player_id?: string } };
}

function rig(kind: "auction" | "snake" = "auction", Feeder: typeof SleeperFeeder = BidFeeder) {
  const timers = new FakeTimers();
  const asked: number[] = [];
  const picksRead: number[] = [];
  const posted: Said[] = [];
  const state = {
    nominated: "100",
    status: "drafting",
    down: false,
    draftDown: false,
    serverDown: false,
    /** When set, the next reads of the draft wait until it is called. */
    held: null as (() => void)[] | null,
  };
  const reply = (ok: boolean, body: unknown) => ({
    ok,
    status: ok ? 200 : 503,
    text: () => Promise.resolve(JSON.stringify(body)),
  });
  const fetch: FeedFetch = (url, init) => {
    if (init.method === "POST") {
      posted.push(JSON.parse(init.body ?? "{}") as Said);
      if (state.serverDown) return Promise.reject(new TypeError("Failed to fetch"));
      return Promise.resolve(reply(true, { taken: true }));
    }
    if (url.includes("/picks?")) {
      picksRead.push(timers.now());
      return Promise.resolve(reply(!state.down, [{ pick_no: 1 }]));
    }
    if (url.includes("/traded_picks?")) return Promise.resolve(reply(true, []));
    asked.push(timers.now());
    const answer = reply(!state.draftDown, {
      type: kind,
      status: state.status,
      metadata: { nominated_player_id: state.nominated },
    });
    const { held } = state;
    if (held === null) return Promise.resolve(answer);
    return new Promise((resolve) => held.push(() => resolve(answer)));
  };
  const deps: FeedDeps = {
    fetch,
    baseUrl: "https://server.test",
    token: "tok",
    setTimeout: (callback, ms) => timers.set(callback, ms),
    clearTimeout: (handle) => timers.clear(handle),
    now: () => timers.now(),
  };
  const feeder = new Feeder(deps, DRAFT);
  const pass = async (ms: number) => {
    for (let i = 0; i < ms; i += 50) {
      timers.advance(50);
      await settle();
    }
  };
  const running = async () => {
    await feeder.prime();
    feeder.start();
  };
  const named = () =>
    posted.filter((b) => b.draft !== undefined).at(-1)?.draft?.metadata?.nominated_player_id;
  return { feeder, timers, asked, picksRead, posted, state, pass, running, named };
}

describe("an auction's bids, which the page hears as picks (#1615)", () => {
  it("reads and posts the draft at once for a bid 1.5 s after the last read", async () => {
    const { feeder, asked, state, pass, running, named } = rig();
    await running();
    await pass(1_500);
    state.nominated = "200";
    feeder.pickSeen();
    await pass(300);
    expect(asked).toHaveLength(2);
    expect(named()).toBe("200");
    feeder.stop();
  });

  it("reads again on the offer's second message, 59 ms after the first", async () => {
    const { feeder, asked, state, pass, running, named } = rig();
    await running();
    await pass(1_500);
    feeder.pickSeen(); // new_draft_offer: Sleeper's draft still names nobody new
    await pass(50);
    state.nominated = "200";
    feeder.draftSeen(); // draft_updated_by_offer: now it does
    await pass(1_200);
    expect(named()).toBe("200");
    expect(asked.length).toBeGreaterThanOrEqual(3);
    feeder.stop();
  });

  it("reads at most 6 times for 20 bids in 5 seconds, and reads the last one", async () => {
    const { feeder, asked, timers, state, pass, running, named } = rig();
    await running();
    const from = timers.now();
    for (let bid = 1; bid <= 20; bid += 1) {
      await pass(250);
      state.nominated = String(bid);
      feeder.pickSeen();
    }
    expect(asked.filter((at) => at > from).length).toBeLessThanOrEqual(6);
    await pass(1_300);
    expect(named()).toBe("20");
    feeder.stop();
  });

  it.each([300, 700, 1_100, 2_300])(
    "never leaves 2.6 s between reads of the draft, with a hint every %i ms",
    async (every) => {
      const { feeder, asked, pass, running } = rig();
      await running();
      for (let i = 0; i < 20; i += 1) {
        feeder.pickSeen();
        await pass(every);
      }
      await pass(8_000);
      const gaps = asked.slice(1).map((at, i) => at - (asked[i] ?? 0));
      expect(Math.max(...gaps)).toBeLessThanOrEqual(2_600);
      feeder.stop();
    },
  );

  it.each([250, 900, 1_700, 3_100])(
    "reads the picks exactly when the plain feeder does, with a hint every %i ms",
    async (every) => {
      const times = async (Feeder: typeof SleeperFeeder) => {
        const made = rig("auction", Feeder);
        await made.running();
        const from = made.timers.now();
        for (let i = 0; i < 12; i += 1) {
          await made.pass(every);
          made.feeder.pickSeen();
        }
        await made.pass(9_000);
        made.feeder.stop();
        return made.picksRead.map((at) => at - from);
      };
      expect(await times(BidFeeder)).toEqual(await times(SleeperFeeder));
    },
  );

  it("posts the picks without waiting for a slow draft", async () => {
    const { feeder, posted, state, pass, running, named } = rig();
    await running();
    await pass(1_500);
    const before = posted.length;
    state.held = [];
    state.nominated = "200";
    feeder.pickSeen();
    await pass(50);
    expect(posted).toHaveLength(before + 1);
    state.held.forEach((answer) => answer());
    state.held = null;
    await pass(300);
    expect(named()).toBe("200");
    feeder.stop();
  });

  it("drops an answer that a later read has overtaken", async () => {
    const { feeder, state, pass, running, named } = rig();
    await running();
    await pass(1_500);
    const held: (() => void)[] = [];
    state.held = held;
    state.nominated = "200";
    feeder.pickSeen();
    await pass(1_200);
    state.held = null;
    state.nominated = "300";
    feeder.pickSeen();
    await pass(300);
    held.forEach((answer) => answer());
    await pass(300);
    expect(named()).toBe("300");
    feeder.stop();
  });

  it.each(["down", "draftDown", "serverDown"] as const)(
    "adds at most one read for bids while things fail (%s)",
    async (what) => {
      const reads = async (Feeder: typeof SleeperFeeder) => {
        const made = rig("auction", Feeder);
        await made.running();
        await made.pass(1_500);
        made.state[what] = true;
        for (let i = 0; i < 6; i += 1) {
          made.feeder.pickSeen();
          await made.pass(1_100);
        }
        made.feeder.stop();
        return made.asked.length;
      };
      expect(await reads(BidFeeder)).toBeLessThanOrEqual((await reads(SleeperFeeder)) + 1);
    },
  );

  it("stops reading once the auction is over", async () => {
    const { feeder, asked, state, pass, running } = rig();
    await running();
    state.status = "complete";
    await pass(3_000);
    const before = asked.length;
    await pass(2_000);
    feeder.pickSeen();
    await pass(300);
    expect(asked.length).toBeLessThanOrEqual(before + 1);
    feeder.stop();
  });

  it("leaves no timer when only primed, and none once stopped", async () => {
    const primed = rig();
    await primed.feeder.prime();
    expect(primed.timers.waiting).toBe(0);
    const { feeder, timers, pass, running } = rig();
    await running();
    feeder.pickSeen();
    await pass(3_000);
    feeder.stop();
    feeder.pickSeen();
    expect(timers.waiting).toBe(0);
  });

  it("makes no more reads of a snake draft", async () => {
    const { feeder, asked, pass, running } = rig("snake");
    await running();
    await pass(1_500);
    feeder.pickSeen();
    await pass(8_000);
    expect(asked).toHaveLength(1);
    feeder.stop();
  });
});
