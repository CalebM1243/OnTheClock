/** The extension where a wrong step would show nothing: a finished league's last read, a
 * server that never answers, another draft's block, the panel's own wires. */
import { waitFor } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { blockFromDraft } from "../src/core/auction-block";
import { demoMessages } from "../src/demo/scenario";
import { BackgroundLeagues, HISTORY_MS, NORMAL_MS } from "../src/extension/espn-background";
import { LEAGUES_KEY, readLeagues } from "../src/extension/espn-background-state";
import type { ReadReport } from "../src/extension/espn-league";
import { googleOffered, signIn, testConnection } from "../src/extension/options-logic";
import { Overlay, type OverlayDeps } from "../src/extension/overlay";
import type { ToPage, ToWorker } from "../src/extension/protocol";
import { BEHIND_BEFORE_OFFER_MS } from "../src/ui/LivePanel";
import { FakeStorage, FakeTimers, demo, settle } from "./helpers";
import recording from "./fixtures/sleeper-auction-frames.json";

beforeEach(() => vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] }));
afterEach(() => vi.useRealTimers());

describe("ESPN leagues read with no tab open", () => {
  const WEDNESDAY = Date.UTC(2026, 11, 23, 15, 0);

  function setup() {
    const local = new FakeStorage();
    const session = new FakeStorage();
    let now = WEDNESDAY;
    const reads: { id: string; history: boolean }[] = [];
    const answers: ReadReport[] = [];
    const leagues = new BackgroundLeagues({
      local,
      session,
      now: () => now,
      signedIn: () => Promise.resolve(true),
      mayRead: () => Promise.resolve(true),
      draftOpen: () => Promise.resolve(false),
      read: (league, history) => {
        reads.push({ id: league.leagueId, history });
        const sent: ReadReport = { kind: "sent", text: "sent", historySent: history };
        return Promise.resolve(answers.shift() ?? sent);
      },
      log: () => undefined,
    });
    return {
      leagues,
      reads,
      answers,
      visit: (leagueId: string) => leagues.visited({ leagueId, season: 2026, teamId: 3 }),
      wakeAfter: async (ms: number) => {
        now += ms;
        reads.length = 0;
        await leagues.wake();
        return [...reads];
      },
      kept: (leagueId: string) =>
        readLeagues(local.data[LEAGUES_KEY]).find((league) => league.leagueId === leagueId),
    };
  }

  it("a league found finished has its last results read in the same wake", async () => {
    const t = setup();
    await t.visit("111");
    await t.wakeAfter(NORMAL_MS); // its history goes: none is due for a day
    t.answers.push(
      { kind: "season-over", text: "over", historySent: false, deferred: true },
      { kind: "season-over", text: "over", historySent: true },
    );
    expect(await t.wakeAfter(NORMAL_MS)).toEqual([
      { id: "111", history: false },
      { id: "111", history: true },
    ]);
    expect(t.kept("111")?.problem).toBe("Season over.");
  });

  it("waits longer each time a finished league's last results can't be sent", async () => {
    const t = setup();
    await t.visit("111");
    await t.wakeAfter(NORMAL_MS);
    const failed: ReadReport = { kind: "season-over", text: "over", historySent: false };
    t.answers.push(failed, failed, failed);
    expect(await t.wakeAfter(NORMAL_MS)).toHaveLength(1);
    expect(await t.wakeAfter(NORMAL_MS)).toHaveLength(1); // the first wait: 30 minutes
    expect(await t.wakeAfter(NORMAL_MS)).toHaveLength(0); // the second: an hour
    expect(await t.wakeAfter(NORMAL_MS)).toHaveLength(1);
  });

  it("opening one league does not end another's wait", async () => {
    const t = setup();
    await t.visit("111");
    t.answers.push({ kind: "failed", text: "ESPN is down", historySent: false });
    expect(await t.wakeAfter(NORMAL_MS)).toHaveLength(1);
    await t.visit("222");
    expect(await t.wakeAfter(NORMAL_MS - 1)).toEqual([]);
  });

  it("notes a history sent from a tab with other leagues kept too", async () => {
    const t = setup();
    await t.visit("111");
    await t.visit("222");
    await t.leagues.historySentFromTab("111", 2026);
    expect(t.kept("111")?.lastHistoryAt).toBe(WEDNESDAY);
    expect(t.kept("222")?.lastHistoryAt).toBeNull();
    const due = await t.wakeAfter(HISTORY_MS - 1);
    expect(due).toContainEqual({ id: "111", history: false });
  });
});

describe("the player on the block", () => {
  it("is never another draft's", () => {
    const { draft } = recording.apiDraft;
    expect(blockFromDraft(draft, recording.draftId)).not.toBeNull();
    expect(blockFromDraft({ ...draft, draft_id: "42" }, recording.draftId)).toBeNull();
  });
});

describe("a server that never answers", () => {
  /** As the browser's: it ends only when it is told to give up. */
  const silent = (_url: string, init: { signal: AbortSignal }): Promise<never> =>
    new Promise((_resolve, reject) => {
      init.signal.addEventListener("abort", () => reject(new Error("aborted")));
    });
  const deps = {
    storage: new FakeStorage(),
    requestOrigin: () => Promise.resolve(true),
    fetch: silent,
  };

  it("does not keep the settings page waiting", async () => {
    const offered = googleOffered(deps, "");
    const tested = testConnection(deps, "");
    await vi.advanceTimersByTimeAsync(6000);
    expect(await offered).toBeNull();
    expect(await tested).toEqual({ kind: "bad", text: "The server did not answer in time." });
  });

  it("does not leave a sign-in hanging", async () => {
    const home = "https://abc.chromiumapp.org/signin";
    const signing = signIn({
      ...deps,
      hasOrigin: () => Promise.resolve(true),
      redirectUrl: () => home,
      launchWebAuthFlow: (url) => {
        const state = new URL(url).searchParams.get("state") ?? "";
        return Promise.resolve(`${home}?state=${state}&code=c`);
      },
      randomBytes: (count) => new Uint8Array(count),
      sha256: () => Promise.resolve(new ArrayBuffer(32)),
    });
    await vi.advanceTimersByTimeAsync(6000);
    expect(await signing).toEqual({ kind: "bad", text: "The server did not answer in time." });
    expect(deps.storage.data).toEqual({});
  });
});

describe("the panel on a draft page", () => {
  function setup() {
    const timers = new FakeTimers();
    const said: ToWorker[] = [];
    const heard: ((message: unknown) => void)[] = [];
    const gone: (() => void)[] = [];
    const storage = new FakeStorage();
    storage.data = { slots: { "123": 7 } };
    const page = { href: "https://sleeper.com/draft/nfl/123", now: 1_000_000 };
    const deps: OverlayDeps = {
      document,
      href: () => page.href,
      connect: () => ({
        postMessage: (message) => said.push(message),
        disconnect: () => undefined,
        onMessage: (listener) => heard.push(listener),
        onDisconnect: (listener) => gone.push(listener),
      }),
      storage,
      setInterval: () => 0,
      clearInterval: () => undefined,
      setTimeout: (callback, ms) => timers.set(callback, ms),
      clearTimeout: (handle) => timers.clear(handle),
      now: () => page.now,
    };
    const overlay = new Overlay(deps);
    return {
      overlay,
      timers,
      said,
      page,
      ports: heard,
      send: (message: ToPage) => heard.at(-1)?.(message),
      drop: () => gone.at(-1)?.(),
      start: async () => {
        overlay.start();
        await settle();
      },
      text: () => overlay.panel?.textContent ?? "",
    };
  }
  let panel: ReturnType<typeof setup>;
  beforeEach(async () => {
    vi.useRealTimers();
    panel = setup();
    await panel.start();
  });
  afterEach(() => panel.overlay.stop());

  function board(stale: boolean): string {
    panel.send({ kind: "status", status: { phase: "open" } });
    let best = "";
    for (const message of demoMessages(demo())) {
      if (message.type === "advice") best = message.advice?.advice.options[0]?.playerId ?? "";
      const shown =
        message.type === "live"
          ? { ...message, snapshot: { ...message.snapshot, stale } }
          : message;
      panel.send({ kind: "message", message: shown });
    }
    return best;
  }

  it("shows the person's own word on a player from their prep board", async () => {
    const best = board(false);
    panel.send({ kind: "tags", tags: [{ playerId: best, tag: "avoid", note: "bad knee" }] });
    await waitFor(() => expect(panel.text()).toContain("bad knee"));
  });

  it("opens the practice page for this draft and team when a board that is behind is left", async () => {
    board(true);
    await waitFor(() => expect(panel.text()).toContain("Behind"));
    panel.page.now += BEHIND_BEFORE_OFFER_MS;
    board(true);
    const button = await waitFor(() => {
      const all = [...(panel.overlay.panel?.querySelectorAll("button") ?? [])];
      const found = all.find((b) => b.textContent === "Go on by hand");
      if (found === undefined) throw new Error("no button yet");
      return found;
    });
    button.click();
    expect(panel.said.at(-1)).toMatchObject({ kind: "openPractice", slot: 7 });
  });

  it("connects once to the next draft when the last one was waiting to connect again", async () => {
    panel.drop();
    expect(panel.timers.waiting).toBeGreaterThan(0);
    panel.page.href = "https://sleeper.com/draft/nfl/456";
    panel.overlay.sync();
    await settle();
    panel.timers.advance(600_000);
    expect(panel.ports).toHaveLength(2);
  });
});
