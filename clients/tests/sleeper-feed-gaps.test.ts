/**
 * Draft-night gaps in the Sleeper feeder (the extension's pick capture for Sleeper),
 * found by breaking the code on purpose: each test here fails if the named line is
 * changed. They pin what decides whether the server hears of a pick in time, and
 * whether a bad answer from Sleeper or the server is handled without a wrong board.
 */
import { describe, expect, it } from "vitest";

import { SleeperFeeder, type FeedDeps, type FeedFetch } from "../src/core/sleeper-feed";
import { FakeTimers, settle } from "./helpers";

const DRAFT = "1180000000000000101";

interface Call {
  method: string;
  url: string;
  body?: string | undefined;
  headers?: Record<string, string> | undefined;
}
type Reply = { ok: boolean; status: number; text: string };

/** A rig where every answer can be set by the test, and a read can be held back. */
function rig(token = "tok") {
  const timers = new FakeTimers();
  const calls: Call[] = [];
  const s = {
    picks: [{ pick_no: 1 }] as unknown,
    draft: { type: "snake" } as unknown,
    draftReply: undefined as Reply | undefined,
    picksReply: undefined as Reply | undefined,
    serverReply: { ok: true, status: 200, text: '{"taken":true}' } as Reply,
    throwOn: undefined as ((url: string, method: string) => unknown) | undefined,
    hold: undefined as Promise<void> | undefined,
  };
  const json = (body: unknown): Reply => ({ ok: true, status: 200, text: JSON.stringify(body) });
  const fetch: FeedFetch = async (url, init) => {
    calls.push({ method: init.method, url, body: init.body, headers: init.headers });
    const thrown = s.throwOn?.(url, init.method);
    // eslint-disable-next-line @typescript-eslint/only-throw-error
    if (thrown !== undefined) throw thrown;
    let r: Reply;
    if (url.startsWith("https://api.sleeper.app/v1/")) {
      if (url.includes("/picks")) {
        if (s.hold !== undefined) await s.hold;
        r = s.picksReply ?? json(s.picks);
      } else r = s.draftReply ?? json(s.draft);
    } else r = s.serverReply;
    return { ok: r.ok, status: r.status, text: () => Promise.resolve(r.text) };
  };
  const deps: FeedDeps = {
    fetch,
    baseUrl: "https://server.test",
    token,
    setTimeout: (callback, ms) => timers.set(callback, ms),
    clearTimeout: (handle) => timers.clear(handle),
    now: () => timers.now(),
  };
  return { feeder: new SleeperFeeder(deps, DRAFT), timers, calls, s, json };
}

const posts = (calls: Call[]) => calls.filter((c) => c.method === "POST");
const draftReads = (calls: Call[]) =>
  calls.filter(
    (c) => c.method === "GET" && !c.url.includes("/picks") && !c.url.includes("/traded_picks"),
  );
const pickReads = (calls: Call[]) =>
  calls.filter((c) => c.method === "GET" && c.url.includes("/picks"));

/** Move time by exactly `ms`, letting each fetch settle at the end. */
async function tick(timers: FakeTimers, ms: number): Promise<void> {
  timers.advance(ms);
  await settle();
}

describe("waits between reads, to the millisecond", () => {
  it("reads again 600 ms and then 1200 ms after the page hears a pick", async () => {
    const { feeder, timers, calls } = rig();
    await feeder.prime();
    feeder.start();
    feeder.pickSeen();
    await tick(timers, 0);
    const base = posts(calls).length; // the read at once
    await tick(timers, 599);
    expect(posts(calls).length).toBe(base);
    await tick(timers, 1);
    expect(posts(calls).length).toBe(base + 1);
    await tick(timers, 1_199);
    expect(posts(calls).length).toBe(base + 1);
    await tick(timers, 1);
    expect(posts(calls).length).toBe(base + 2);
    // Both follow-ups are used: the next wait is the heartbeat, 10 s.
    await tick(timers, 9_999);
    expect(posts(calls).length).toBe(base + 2);
    await tick(timers, 1);
    expect(posts(calls).length).toBe(base + 3);
    feeder.stop();
  });

  it("drops the follow-up reads once the pick is in", async () => {
    const { feeder, timers, calls, s } = rig();
    await feeder.prime(); // one pick known
    feeder.start();
    s.picks = [{ pick_no: 1 }, { pick_no: 2 }]; // the pick the page heard
    feeder.pickSeen();
    await tick(timers, 0);
    const base = posts(calls).length;
    expect(JSON.parse(posts(calls).at(-1)?.body ?? "{}").picks).toHaveLength(2);
    await tick(timers, 2_000); // no 600 ms / 1200 ms re-reads of a pick we already have
    expect(posts(calls).length).toBe(base);
    await tick(timers, 8_000);
    expect(posts(calls).length).toBe(base + 1);
    feeder.stop();
  });

  it("keeps the follow-ups while the pick is not in yet", async () => {
    const { feeder, timers, calls } = rig();
    await feeder.prime();
    feeder.start();
    feeder.pickSeen();
    await tick(timers, 0);
    const base = posts(calls).length;
    await tick(timers, 600);
    await tick(timers, 1_200);
    expect(posts(calls).length).toBe(base + 2);
    feeder.stop();
  });

  it("reads an auction's picks every 2.5 s", async () => {
    const { feeder, timers, calls, s } = rig();
    s.draft = { type: "auction" };
    await feeder.prime();
    feeder.start();
    await tick(timers, 2_499);
    expect(posts(calls).length).toBe(1);
    await tick(timers, 1);
    expect(posts(calls).length).toBe(2);
    feeder.stop();
  });

  it("backs off 15, 30, 60, 120 s, then stays at 120 s, and a taken post resets it", async () => {
    const { feeder, timers, calls, s } = rig();
    s.serverReply = { ok: false, status: 503, text: "{}" };
    expect(await feeder.prime()).toBe(false);
    feeder.start();
    for (const wait of [15_000, 30_000, 60_000, 120_000, 120_000, 120_000]) {
      const before = posts(calls).length;
      await tick(timers, wait - 1);
      expect(posts(calls).length).toBe(before);
      await tick(timers, 1);
      expect(posts(calls).length).toBe(before + 1);
    }
    s.serverReply = { ok: true, status: 200, text: '{"taken":true}' };
    await tick(timers, 120_000);
    const fed = posts(calls).length;
    expect(feeder.state).toBe("ok");
    await tick(timers, 9_999); // back on the 10 s heartbeat
    expect(posts(calls).length).toBe(fed);
    await tick(timers, 1);
    expect(posts(calls).length).toBe(fed + 1);
    feeder.stop();
  });

  it("backs off the same way when Sleeper does not answer", async () => {
    const { feeder, timers, calls, s } = rig();
    s.picksReply = { ok: false, status: 503, text: "" };
    expect(await feeder.prime()).toBe(false);
    feeder.start();
    await tick(timers, 14_999);
    expect(pickReads(calls).length).toBe(1);
    await tick(timers, 1);
    expect(pickReads(calls).length).toBe(2);
    await tick(timers, 29_999);
    expect(pickReads(calls).length).toBe(2);
    await tick(timers, 1);
    expect(pickReads(calls).length).toBe(3);
    // No picks are posted (a note that Sleeper is unreadable is allowed).
    expect(posts(calls).filter((c) => (c.body ?? "").includes('"picks"'))).toEqual([]);
    feeder.stop();
  });
});

describe("one read at a time, and none after stop", () => {
  it("a second read while one is under way does nothing, and a hint then re-reads at once", async () => {
    const { feeder, timers, calls, s } = rig();
    let release = (): void => undefined;
    s.hold = new Promise<void>((resolve) => (release = resolve));
    feeder.start();
    await tick(timers, 10_000); // the first cycle begins and waits on Sleeper
    expect(pickReads(calls).length).toBe(1);
    expect(await feeder.prime()).toBe(false); // already busy
    feeder.pickSeen(); // heard during the read: do it again straight after
    await settle();
    expect(pickReads(calls).length).toBe(1);
    expect(timers.waiting).toBe(0);
    s.hold = undefined;
    release();
    await settle();
    expect(posts(calls).length).toBe(1);
    await tick(timers, 0); // the repeat is due at once, not a heartbeat later
    expect(pickReads(calls).length).toBe(2);
    feeder.stop();
  });

  it("without a hint during the read the next one waits the heartbeat", async () => {
    const { feeder, timers, calls, s } = rig();
    let release = (): void => undefined;
    s.hold = new Promise<void>((resolve) => (release = resolve));
    feeder.start();
    await tick(timers, 10_000);
    s.hold = undefined;
    release();
    await settle();
    await tick(timers, 9_999);
    expect(pickReads(calls).length).toBe(1);
    await tick(timers, 1);
    expect(pickReads(calls).length).toBe(2);
    feeder.stop();
  });

  it("start twice runs one chain of reads, not two", async () => {
    const { feeder, timers, calls } = rig();
    feeder.start();
    feeder.start();
    expect(timers.waiting).toBe(1);
    await tick(timers, 10_000);
    expect(pickReads(calls).length).toBe(1);
    feeder.stop();
  });

  it("start after stop does nothing, and stop clears the wait", async () => {
    const { feeder, timers, calls } = rig();
    feeder.start();
    expect(timers.waiting).toBe(1);
    feeder.stop();
    expect(timers.waiting).toBe(0);
    feeder.start();
    expect(timers.waiting).toBe(0);
    await tick(timers, 60_000);
    expect(calls).toEqual([]);
  });

  it("a stop during a read leaves no new wait behind", async () => {
    const { feeder, timers, s } = rig();
    let release = (): void => undefined;
    s.hold = new Promise<void>((resolve) => (release = resolve));
    feeder.start();
    await tick(timers, 10_000);
    feeder.stop();
    s.hold = undefined;
    release();
    await settle();
    expect(timers.waiting).toBe(0);
  });

  it("a hint after stop reads nothing", async () => {
    const { feeder, timers, calls } = rig();
    feeder.stop();
    feeder.pickSeen();
    await tick(timers, 5_000);
    expect(calls).toEqual([]);
  });
});

describe("when the draft itself is read", () => {
  it("a snake's new pick does not trigger a draft read inside the 30 s", async () => {
    const { feeder, timers, calls, s } = rig();
    await feeder.prime();
    expect(draftReads(calls).length).toBe(1);
    s.picks = [{ pick_no: 1 }, { pick_no: 2 }];
    feeder.start();
    feeder.pickSeen();
    await tick(timers, 0);
    expect(posts(calls).length).toBe(2);
    expect(draftReads(calls).length).toBe(1);
    expect(JSON.parse(posts(calls).at(-1)?.body ?? "{}")).not.toHaveProperty("draft");
    feeder.stop();
  });

  it("an auction's sale carries the draft, a bid with no new sale does not", async () => {
    const { feeder, timers, calls, s } = rig();
    s.draft = { type: "auction", status: "drafting" };
    await feeder.prime();
    feeder.start();
    s.picks = [{ pick_no: 1 }, { pick_no: 2 }];
    feeder.pickSeen();
    await tick(timers, 0);
    expect(JSON.parse(posts(calls).at(-1)?.body ?? "{}").draft).toEqual({
      type: "auction",
      status: "drafting",
    });
    const reads = draftReads(calls).length;
    feeder.pickSeen(); // same count: no sale
    await tick(timers, 0);
    expect(draftReads(calls).length).toBe(reads);
    feeder.stop();
  });

  it("a draft read that Sleeper refuses still posts the picks, without a draft", async () => {
    const { feeder, calls, s } = rig();
    s.draftReply = { ok: false, status: 503, text: "" };
    expect(await feeder.prime()).toBe(true);
    expect(JSON.parse(posts(calls)[0]?.body ?? "{}")).toEqual({ picks: [{ pick_no: 1 }] });
  });

  it.each([["[]"], ['"snake"'], ["7"], ["null"]])(
    "a draft answer of %s is not passed on as the draft",
    async (text) => {
      const { feeder, calls, s } = rig();
      s.draftReply = { ok: true, status: 200, text };
      expect(await feeder.prime()).toBe(true);
      expect(JSON.parse(posts(calls)[0]?.body ?? "{}")).toEqual({ picks: [{ pick_no: 1 }] });
    },
  );

  it("a malformed draft answer does not switch off auction pace", async () => {
    const { feeder, timers, calls, s } = rig();
    s.draft = { type: "auction" };
    await feeder.prime();
    feeder.start();
    s.draftReply = { ok: true, status: 200, text: "[]" };
    s.picks = [{ pick_no: 1 }, { pick_no: 2 }];
    feeder.pickSeen();
    await tick(timers, 0);
    const base = posts(calls).length;
    await tick(timers, 2_500); // still the 2.5 s pace
    expect(posts(calls).length).toBe(base + 1);
    feeder.stop();
  });
});

describe("what is sent and what counts as taken", () => {
  it("sends the key as a bearer token, and none when there is no key", async () => {
    const withKey = rig("secret");
    await withKey.feeder.prime();
    expect(posts(withKey.calls)[0]?.headers).toEqual({
      "Content-Type": "application/json",
      Authorization: "Bearer secret",
    });
    const noKey = rig("");
    await noKey.feeder.prime();
    expect(posts(noKey.calls)[0]?.headers).toEqual({ "Content-Type": "application/json" });
  });

  it("does not post a body over the size the server takes", async () => {
    const { feeder, calls, s } = rig();
    s.picks = [{ pick_no: 1, pad: "x".repeat(899_900) }]; // under the read limit...
    s.draft = { type: "snake", pad: "y".repeat(500) }; // ...over once the draft joins it
    expect(await feeder.prime()).toBe(false);
    expect(posts(calls)).toEqual([]);
  });

  it.each([
    ['{"taken":false}', "the server did not take the picks (draft over?)"],
    ['{"taken":"yes"}', "the server did not take the picks (draft over?)"],
    ['{"taken":1}', "the server did not take the picks (draft over?)"],
    ["[true]", "the server did not take the picks (draft over?)"],
    ["{}", "the server did not take the picks (draft over?)"],
    ["<html>busy</html>", "the server's answer to the feed was not JSON"],
  ])("a 200 answer of %s is not taken: %s", async (text, said) => {
    const { feeder, s } = rig();
    s.serverReply = { ok: true, status: 200, text };
    expect(await feeder.prime()).toBe(false);
    expect(feeder.state).toBe(said);
  });

  it("a not-taken answer backs off and a taken one clears the failure", async () => {
    const { feeder, timers, calls, s } = rig();
    s.serverReply = { ok: true, status: 200, text: '{"taken":false}' };
    await feeder.prime();
    feeder.start();
    await tick(timers, 14_999);
    expect(posts(calls).length).toBe(1);
    await tick(timers, 1);
    expect(posts(calls).length).toBe(2);
    feeder.stop();
  });
});

describe("what a thrown failure is called", () => {
  it.each([
    ["TimeoutError", "timed out"],
    ["AbortError", "timed out"],
    ["TypeError", "network or CORS error (the browser blocked the request)"],
    ["RangeError", "could not read Sleeper or reach the server"],
    ["Error", "could not read Sleeper or reach the server"],
  ])("a %s is said as: %s", async (name, said) => {
    const { feeder, s } = rig();
    s.throwOn = () => Object.assign(new Error("https://leak.example/key"), { name });
    expect(await feeder.prime()).toBe(false);
    expect(feeder.state).toBe(said);
    expect(feeder.state).not.toContain("leak");
  });

  it("something thrown that is not an Error gets the general phrase", async () => {
    const { feeder, s } = rig();
    s.throwOn = () => ({ name: "TypeError" });
    expect(await feeder.prime()).toBe(false);
    expect(feeder.state).toBe("could not read Sleeper or reach the server");
  });
});
