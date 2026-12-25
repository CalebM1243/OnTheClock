import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { PAGE_GIVE_UP, PAGE_PACE } from "../src/core/sleeper-feed";
import { browserFeed, pageFeed, PRIME_WAIT_MS } from "../src/dashboard/page-feed";

const DRAFT = "1180208371531350016";
const at = { draftId: DRAFT, baseUrl: "https://app.example", token: "" };

interface World {
  status: string;
  type: string;
  picks: number;
  blocked: boolean;
  hang: boolean;
  readonly calls: { url: string; init: RequestInit; at: number }[];
}

let world: World;
let visibility: DocumentVisibilityState;

function answer(body: unknown): Awaitable {
  return Promise.resolve({
    ok: true,
    status: 200,
    text: () => Promise.resolve(JSON.stringify(body)),
  });
}
type Awaitable = Promise<{ ok: boolean; status: number; text(): Promise<string> }>;

const deps = browserFeed((url, init) => {
  world.calls.push({ url, init, at: Date.now() });
  if (!url.startsWith("https://api.sleeper.app/")) return answer({ taken: true });
  if (world.hang) return new Promise(() => undefined);
  if (world.blocked) return Promise.reject(new TypeError("blocked"));
  if (url.includes("/picks?"))
    return answer(Array.from({ length: world.picks }, (_, i) => ({ pick_no: i + 1 })));
  if (url.includes("/traded_picks?")) return answer([]);
  return answer({ draft_id: DRAFT, status: world.status, type: world.type });
});

const sleeperCalls = () => world.calls.filter((c) => c.url.startsWith("https://api.sleeper.app/"));
const posts = () => world.calls.filter((c) => c.url.startsWith("https://app.example/"));
const run = (ms: number) => vi.advanceTimersByTimeAsync(ms);
const sinceNow = () => {
  world.calls.length = 0;
};
function look(state: DocumentVisibilityState): void {
  visibility = state;
  document.dispatchEvent(new Event("visibilitychange"));
}

beforeEach(() => {
  vi.useFakeTimers();
  world = { status: "drafting", type: "snake", picks: 3, blocked: false, hang: false, calls: [] };
  visibility = "visible";
  vi.spyOn(document, "visibilityState", "get").mockImplementation(() => visibility);
});
afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
});

describe("browserFeed", () => {
  it("asks Sleeper without cookies or a page address, and our server with the session", async () => {
    const feed = pageFeed(deps, at)!;
    await feed.ready;
    for (const { init } of sleeperCalls()) {
      expect(init.credentials).toBe("omit");
      expect(init.referrerPolicy).toBe("no-referrer");
      expect(init.headers).toBeUndefined();
    }
    expect(posts()).toHaveLength(1);
    expect(posts()[0]!.url).toBe(`https://app.example/api/v1/sleeper/drafts/${DRAFT}/feed?by=page`);
    expect(posts()[0]!.init.credentials).toBe("same-origin");
    feed.stop();
  });
});

describe("pageFeed", () => {
  it("is only for a Sleeper draft with something to read with", () => {
    expect(pageFeed(undefined, at)).toBeNull();
    expect(pageFeed(deps, { ...at, draftId: `espn-${"a".repeat(32)}` })).toBeNull();
  });

  it("reads under 30 times a minute in a running draft and posts only now and then", async () => {
    const feed = pageFeed(deps, at)!;
    await feed.ready;
    await run(5_000);
    sinceNow();
    await run(60_000);
    expect(sleeperCalls().length).toBeLessThan(30);
    expect(sleeperCalls().length).toBeGreaterThanOrEqual(24);
    // Nothing new: posted only so the server counts the feed as live (30 s).
    expect(posts().length).toBeLessThanOrEqual(12);
    const times = posts().map((p) => p.at);
    for (let i = 1; i < times.length; i += 1)
      expect(times[i]! - times[i - 1]!).toBeLessThan(15_000);
    feed.stop();
  });

  it("hands a new pick over within 3 s", async () => {
    const feed = pageFeed(deps, at)!;
    await feed.ready;
    await run(11_000);
    sinceNow();
    world.picks = 4;
    await run(PAGE_PACE.runningMs);
    const body = JSON.parse(posts()[0]?.init.body as string) as { picks: unknown[] };
    expect(body.picks).toHaveLength(4);
    feed.stop();
  });

  it("looks every 10 s before the start and notices the start", async () => {
    world.status = "pre_draft";
    world.picks = 0;
    const feed = pageFeed(deps, at)!;
    await feed.ready;
    sinceNow();
    await run(60_000);
    expect(sleeperCalls().length).toBeLessThanOrEqual(18);
    const times = posts().map((p) => p.at);
    for (let i = 1; i < times.length; i += 1)
      expect(times[i]! - times[i - 1]!).toBeLessThan(30_000);
    world.status = "drafting";
    await run(PAGE_PACE.waitingMs);
    sinceNow();
    await run(10_000);
    expect(sleeperCalls().filter((c) => c.url.includes("/picks?")).length).toBeGreaterThanOrEqual(
      3,
    );
    feed.stop();
  });

  it("slows while hidden and reads at once when looked at again", async () => {
    const feed = pageFeed(deps, at)!;
    await feed.ready;
    look("hidden");
    await run(10_000);
    sinceNow();
    await run(60_000);
    expect(sleeperCalls().length).toBeLessThanOrEqual(17);
    sinceNow();
    look("visible");
    await run(1);
    expect(sleeperCalls().length).toBe(3); // picks, draft, trades
    expect(posts()).toHaveLength(1);
    feed.stop();
  });

  it(`gives up after ${PAGE_GIVE_UP} unreadable tries, tells the server, and tries again when seen`, async () => {
    world.blocked = true;
    const feed = pageFeed(deps, at)!;
    await feed.ready;
    await run(10 * 60_000);
    expect(sleeperCalls().filter((c) => c.url.includes("/picks?"))).toHaveLength(PAGE_GIVE_UP);
    expect(posts()).toHaveLength(1);
    expect(JSON.parse(posts()[0]!.init.body as string)).toEqual({ unreadable: true });
    world.blocked = false;
    sinceNow();
    window.dispatchEvent(new Event("online"));
    await run(1);
    expect(posts()).toHaveLength(1);
    feed.stop();
  });

  it("stops at a finished draft, after handing it over", async () => {
    world.status = "complete";
    const feed = pageFeed(deps, at)!;
    await feed.ready;
    expect(posts()).toHaveLength(1);
    await run(60_000);
    window.dispatchEvent(new Event("online"));
    await run(60_000);
    expect(posts()).toHaveLength(1);
  });

  it("stops with the channel and starts again with it", async () => {
    const feed = pageFeed(deps, at)!;
    await feed.ready;
    feed.follow({ phase: "stopped", reason: "refused", detail: "" });
    sinceNow();
    await run(60_000);
    window.dispatchEvent(new Event("online"));
    await run(1);
    expect(world.calls).toHaveLength(0);
    feed.follow({ phase: "connecting", attempt: 1 });
    await run(1);
    expect(sleeperCalls().length).toBeGreaterThan(0);
    feed.stop();
    sinceNow();
    await run(60_000);
    expect(world.calls).toHaveLength(0);
  });

  it("does not hold the channel back for a Sleeper that never answers", async () => {
    world.hang = true;
    const feed = pageFeed(deps, at)!;
    let ready = false;
    void feed.ready.then(() => (ready = true));
    await run(PRIME_WAIT_MS);
    expect(ready).toBe(true);
    feed.stop();
  });

  it("reads an auction's draft as often as its picks", async () => {
    world.type = "auction";
    const feed = pageFeed(deps, at)!;
    await feed.ready;
    await run(5_000);
    sinceNow();
    await run(10_000);
    const drafts = sleeperCalls().filter((c) => /draft\/\d+\?/.test(c.url));
    expect(drafts.length).toBe(4);
    expect(posts().length).toBe(4);
    feed.stop();
  });
});
