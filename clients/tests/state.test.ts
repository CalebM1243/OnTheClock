import { describe, expect, it, vi } from "vitest";

import { DraftStore, EMPTY_STATE, reduce } from "../src/core/state";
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
