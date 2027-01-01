import { describe, expect, it, vi } from "vitest";

import {
  aheadOfSleeper,
  DraftStore,
  EMPTY_STATE,
  reduce,
  SLEEPER_LAG_SAMPLES,
} from "../src/core/state";
import { demoMessages } from "../src/demo/scenario";
import { demo, demoState } from "./helpers";

describe("reduce", () => {
  it("keeps the last board, predictions and advice", () => {
    const state = demoState();
    expect(state.live?.snapshot.version).toBe(30);
    expect(state.report?.engineVersion).toBe(30);
    expect(state.advice?.advice.engineVersion).toBe(30);
    expect(state.advice).not.toHaveProperty("type");
    expect(state.connection).toEqual({ phase: "open" });
  });

  it("remembers when the trouble began and when the status last changed", () => {
    const waiting = { phase: "waiting", attempt: 1, retryInMs: 1000, why: "" } as const;
    const open = reduce(EMPTY_STATE, { kind: "status", status: { phase: "open" }, at: 1_000 });
    expect(open).toMatchObject({ statusAt: 1_000, troubleSince: null });
    const lost = reduce(open, { kind: "status", status: waiting, at: 5_000 });
    expect(lost).toMatchObject({ statusAt: 5_000, troubleSince: 5_000 });
    // Trying again and failing again is the same trouble.
    const trying = reduce(lost, {
      kind: "status",
      status: { phase: "connecting", attempt: 2 },
      at: 6_000,
    });
    const again = reduce(trying, { kind: "status", status: { ...waiting, attempt: 2 }, at: 6_500 });
    expect(again).toMatchObject({ statusAt: 6_500, troubleSince: 5_000 });
    // A first connect, a clean end and an open channel are not trouble.
    const first = reduce(EMPTY_STATE, {
      kind: "status",
      status: { phase: "connecting", attempt: 1 },
      at: 1,
    });
    expect(first.troubleSince).toBeNull();
    const over = reduce(again, {
      kind: "status",
      status: { phase: "stopped", reason: "finished", detail: "" },
      at: 9_000,
    });
    expect(over.troubleSince).toBeNull();
    const gaveUp = reduce(open, {
      kind: "status",
      status: { phase: "stopped", reason: "gaveUp", detail: "" },
      at: 9_000,
    });
    expect(gaveUp.troubleSince).toBe(9_000);
    // Back: cleared.
    expect(
      reduce(again, { kind: "status", status: { phase: "open" }, at: 7_000 }).troubleSince,
    ).toBeNull();
    // An event without a time leaves the clocks unknown.
    expect(reduce(open, { kind: "status", status: waiting })).toMatchObject({
      statusAt: null,
      troubleSince: null,
    });
  });

  it("keeps the latest word on an auction's block, whichever way it came", () => {
    const up = { playerId: "4034", bid: 3, bidderSlot: 1, nominatorSlot: 2, endsAt: 9 };
    const base = demoState();
    const raised = reduce(base, { kind: "block", news: { block: up, at: 200 } });
    expect(raised.block).toEqual({ block: up, at: 200 });
    // An older copy (the API's answer, slower than the socket) changes nothing.
    const late = { block: { ...up, bid: 1, bidderSlot: 2 }, at: 100 };
    expect(reduce(raised, { kind: "block", news: late })).toBe(raised);
    const sold = reduce(raised, { kind: "block", news: { block: null, at: 300 } });
    expect(sold.block).toEqual({ block: null, at: 300 });
    // The same moment told twice is taken (the two copies agree).
    expect(reduce(sold, { kind: "block", news: { block: null, at: 300 } }).block!.at).toBe(300);
    expect(reduce(sold, { kind: "reset" }).block).toBeNull();
    // The board and the advice are left as they were.
    expect(raised.live).toBe(base.live);
    expect(raised.advice).toBe(base.advice);
  });

  it("learns how far this clock runs ahead of Sleeper's from the socket's news", () => {
    const up = { playerId: "4034", bid: 3, bidderSlot: 1, nominatorSlot: 2, endsAt: 9 };
    const base = demoState();
    expect(aheadOfSleeper(base)).toBe(0); // nothing heard: take the clocks as one
    // The API's answer has no moment heard: its action may be minutes old.
    const seeded = reduce(base, { kind: "block", news: { block: up, at: 1_000 } });
    expect(seeded.sleeperLag).toEqual([]);
    // The socket's: heard 30.3 s after Sleeper's time for it (fast clock + the trip).
    const heard = reduce(seeded, {
      kind: "block",
      news: { block: up, at: 2_000 },
      heardAt: 32_300,
    });
    expect(aheadOfSleeper(heard)).toBe(30_300);
    // A copy that took longer on the way says less; the quickest one is kept.
    const slow = reduce(heard, { kind: "block", news: { block: up, at: 3_000 }, heardAt: 34_000 });
    expect(aheadOfSleeper(slow)).toBe(30_300);
    // An older word is left out of the block but still tells the clock.
    const old = reduce(slow, { kind: "block", news: { block: null, at: 2_500 }, heardAt: 32_700 });
    expect(old.block).toBe(slow.block);
    expect(aheadOfSleeper(old)).toBe(30_200);
    // No time from Sleeper: nothing to learn.
    expect(reduce(old, { kind: "block", news: { block: null, at: 0 }, heardAt: 9 })).toBe(old);
    // Only the last few count, so a clock set right mid-draft soon shows.
    let fixed = old;
    for (let i = 1; i <= SLEEPER_LAG_SAMPLES; i += 1) {
      fixed = reduce(fixed, {
        kind: "block",
        news: { block: up, at: 10_000 * i },
        heardAt: 10_000 * i + 150,
      });
    }
    expect(fixed.sleeperLag).toHaveLength(SLEEPER_LAG_SAMPLES);
    expect(aheadOfSleeper(fixed)).toBe(150);
    // Another team keeps what the page said about the draft; another draft does not.
    const other = reduce(fixed, { kind: "otherTeam" });
    expect(other.block).toBe(fixed.block);
    expect(other.sleeperLag).toBe(fixed.sleeperLag);
    expect(other.advice).toBeNull();
    expect(other.live).toBeNull();
    expect(reduce(fixed, { kind: "reset" })).toBe(EMPTY_STATE);
  });

  it("takes the server's word on the block, behind the page's own, and its clock", () => {
    const base = demoState();
    const block = {
      platformId: "4034",
      playerKey: "sleeper:4034",
      bid: 3,
      bidderSlot: 1,
      nominatorSlot: 2,
      endsAt: "2026-12-13T00:12:48.330Z",
    };
    const at = "2026-12-13T00:12:18.000Z";
    const sentAt = "2026-12-13T00:12:20.000Z";
    const server = { type: "block" as const, block, nominatingSlot: null, at, sentAt };
    // Heard on a phone whose clock is 40 s fast, 0.25 s after the server sent it.
    const heardAt = Date.parse(sentAt) + 40_250;
    const told = reduce(base, { kind: "message", message: server, heardAt });
    expect(told.block).toEqual({
      block: {
        playerId: "4034",
        bid: 3,
        bidderSlot: 1,
        nominatorSlot: 2,
        endsAt: Date.parse(block.endsAt),
      },
      at: Date.parse(at),
    });
    expect(aheadOfSleeper(told)).toBe(40_250);
    // The page's socket said something later: the server's older word doesn't undo it.
    const sold = reduce(told, { kind: "block", news: { block: null, at: Date.parse(at) + 5_000 } });
    expect(reduce(sold, { kind: "message", message: server, heardAt }).block).toBe(sold.block);
    // Without a moment heard, nothing is learned of the clocks.
    expect(reduce(base, { kind: "message", message: server }).sleeperLag).toEqual([]);
    // Nobody up, with no time from Sleeper.
    const nobody = reduce(base, { kind: "message", message: { ...server, block: null, at: null } });
    expect(nobody.block).toEqual({ block: null, at: 0 });
    // Nobody up, and the server says whose turn it is to put someone up.
    const choosing = reduce(base, {
      kind: "message",
      message: { ...server, block: null, nominatingSlot: 4 },
    });
    expect(choosing.block?.nominatingSlot).toBe(4);
  });

  it("a new board keeps the old predictions until new ones arrive", () => {
    const before = demoState();
    const [live] = demoMessages(demo({ picksMade: 31 }));
    const after = reduce(before, { kind: "message", message: live });
    expect(after.live?.snapshot.version).toBe(31);
    expect(after.report).toBe(before.report);
    expect(after.advice).toBe(before.advice);
  });

  it("drops predictions and advice when the server's feed starts over", () => {
    const before = demoState();
    const [restarted] = demoMessages(demo({ picksMade: 30, version: 0 }));
    const after = reduce(before, { kind: "message", message: restarted });
    expect(after.live?.snapshot.version).toBe(0);
    expect(after.report).toBeNull();
    expect(after.advice).toBeNull();
  });

  it("forgets what the person said about the teams when the server's feed starts over", () => {
    // The restarted server no longer knows it: the panel must show what the new
    // feed's reports say, not the old word, which the predictions now ignore.
    let state = demoState();
    state = reduce(state, { kind: "saying", slot: 3 });
    state = reduce(state, { kind: "said", teams: [{ slot: 3, presence: "autopick" }] });
    expect(state.said).toEqual({ 3: "autopick" });
    expect(state.saidAt).toBe(30);
    const [next] = demoMessages(demo({ picksMade: 31 }));
    const later = reduce(state, { kind: "message", message: next });
    expect(later.said).toEqual({ 3: "autopick" }); // the same feed: kept
    const [restarted] = demoMessages(demo({ picksMade: 31, version: 0 }));
    const after = reduce(later, { kind: "message", message: restarted });
    expect(after.said).toBeNull();
    expect(after.saidAt).toBeNull();
  });

  it("a busy server keeps the board and says why there is no advice yet", () => {
    let state = demoState();
    state = reduce(state, {
      kind: "message",
      message: { type: "busy", detail: "Busy right now: the board works, advice is waiting." },
    });
    expect(state).toMatchObject({
      advice: null,
      noAdvice: "Busy right now: the board works, advice is waiting.",
    });
    expect(state.live).not.toBeNull();
    state = demoState({}, state); // advice comes once a place is free
    expect(state.noAdvice).toBeNull();
  });

  it("a refusal replaces what it refuses, and the next answer clears the refusal", () => {
    let state = demoState();
    state = reduce(state, {
      kind: "message",
      message: { type: "unavailable", detail: "an auction" },
    });
    state = reduce(state, {
      kind: "message",
      message: { type: "adviceUnavailable", detail: "no projections" },
    });
    expect(state).toMatchObject({
      report: null,
      noReport: "an auction",
      advice: null,
      noAdvice: "no projections",
    });
    state = demoState({}, state);
    expect(state.noReport).toBeNull();
    expect(state.noAdvice).toBeNull();
    expect(state.report).not.toBeNull();
  });

  it("a status change keeps the board, and reset forgets everything", () => {
    const state = reduce(demoState(), {
      kind: "status",
      status: { phase: "connecting", attempt: 2 },
    });
    expect(state.live).not.toBeNull();
    expect(reduce(state, { kind: "reset" })).toBe(EMPTY_STATE);
  });
});

describe("DraftStore", () => {
  it("tells its listeners, until they leave", () => {
    const store = new DraftStore();
    const first = vi.fn();
    const second = vi.fn();
    const leave = store.subscribe(first);
    store.subscribe(() => leave());
    store.subscribe(second);
    store.dispatch({ kind: "status", status: { phase: "open" } });
    store.dispatch({ kind: "status", status: { phase: "idle" } });
    expect(first).toHaveBeenCalledTimes(1);
    expect(second).toHaveBeenCalledTimes(2);
    expect(store.state.connection).toEqual({ phase: "idle" });
  });

  it("says nothing when nothing changed", () => {
    const store = new DraftStore();
    const listener = vi.fn();
    store.subscribe(listener);
    store.dispatch({ kind: "reset" });
    expect(listener).not.toHaveBeenCalled();
  });
});
