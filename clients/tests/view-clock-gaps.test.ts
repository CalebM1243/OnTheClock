/**
 * Gaps in the pick clock's estimate and the team sheet's list of what is still open
 * (found by breaking the code on purpose). The clock is the number the person watches
 * on their turn, so what it will not say (a wrong clock, a keeper's old pick) matters.
 */
import { describe, expect, it } from "vitest";

import type { DraftSnapshot } from "../src/core/api.gen";
import type { DraftState } from "../src/core/state";
import { buildView, estimateSecondsLeft } from "../src/core/view";
import { NOW, demoState } from "./helpers";

interface Bits {
  status?: string;
  timer?: number | null;
  startTime?: string | null;
  onTheClock?: number | null;
  picks?: { pickNo: number; isKeeper?: boolean; pickedAt?: string | null; observedAt?: string }[];
}

const T0 = Date.parse("2027-08-28T18:00:00Z");
const iso = (ms: number) => new Date(ms).toISOString();

function board(bits: Bits): DraftSnapshot {
  return {
    status: bits.status ?? "drafting",
    onTheClock: bits.onTheClock === null ? null : { pickNo: bits.onTheClock ?? 5 },
    context: {
      startTime: bits.startTime ?? null,
      settings: { pickTimerSeconds: bits.timer === undefined ? 60 : bits.timer },
    },
    picks: (bits.picks ?? []).map((p) => ({
      isKeeper: false,
      pickedAt: null,
      observedAt: iso(T0),
      ...p,
    })),
  } as unknown as DraftSnapshot;
}

describe("the pick clock's estimate", () => {
  it("counts down from the last pick, in whole seconds, rounded down", () => {
    const snap = board({ picks: [{ pickNo: 4, pickedAt: iso(T0) }] });
    expect(estimateSecondsLeft(snap, T0)).toBe(60);
    expect(estimateSecondsLeft(snap, T0 + 1)).toBe(59);
    expect(estimateSecondsLeft(snap, T0 + 12_500)).toBe(47);
    expect(estimateSecondsLeft(snap, T0 + 59_999)).toBe(0);
  });

  it("says nothing out of a drafting state, or without a timer", () => {
    const picks = [{ pickNo: 4, pickedAt: iso(T0) }];
    expect(estimateSecondsLeft(board({ picks, status: "complete" }), T0)).toBeNull();
    expect(estimateSecondsLeft(board({ picks, status: "paused" }), T0)).toBeNull();
    expect(estimateSecondsLeft(board({ picks, timer: null }), T0)).toBeNull();
    expect(estimateSecondsLeft(board({ picks, timer: 0 }), T0)).toBeNull();
  });

  it("says nothing past zero, or when a clock is far off, and allows 5 s of slack", () => {
    const snap = board({ picks: [{ pickNo: 4, pickedAt: iso(T0) }] });
    expect(estimateSecondsLeft(snap, T0 + 60_000)).toBe(0);
    expect(estimateSecondsLeft(snap, T0 + 60_001)).toBeNull();
    expect(estimateSecondsLeft(snap, T0 - 5_000)).toBe(65);
    expect(estimateSecondsLeft(snap, T0 - 5_001)).toBeNull();
  });

  it("counts from the platform's time for the pick, else from when it was seen", () => {
    const seen = board({
      picks: [{ pickNo: 4, pickedAt: null, observedAt: iso(T0 + 10_000) }],
    });
    expect(estimateSecondsLeft(seen, T0 + 10_000)).toBe(60);
    const told = board({
      picks: [{ pickNo: 4, pickedAt: iso(T0), observedAt: iso(T0 + 10_000) }],
    });
    expect(estimateSecondsLeft(told, T0 + 10_000)).toBe(50);
  });

  it("does not count from a keeper's pick, or from a pick that is not before the one on the clock", () => {
    const snap = board({
      onTheClock: 5,
      picks: [
        { pickNo: 4, pickedAt: iso(T0) },
        { pickNo: 3, pickedAt: iso(T0 - 30_000), isKeeper: true }, // never the last
        { pickNo: 5, pickedAt: iso(T0 + 20_000) }, // the clock's own pick
        { pickNo: 9, pickedAt: iso(T0 + 40_000), isKeeper: true },
      ],
    });
    expect(estimateSecondsLeft(snap, T0)).toBe(60);
    const keepersOnly = board({
      startTime: iso(T0 - 10_000),
      picks: [{ pickNo: 1, pickedAt: iso(T0 - 50_000), isKeeper: true }],
    });
    expect(estimateSecondsLeft(keepersOnly, T0)).toBe(50); // from the draft's start
  });

  it("with no picks counts from the draft's start, and says nothing without one", () => {
    expect(estimateSecondsLeft(board({ startTime: iso(T0) }), T0 + 5_000)).toBe(55);
    expect(estimateSecondsLeft(board({}), T0)).toBeNull();
    expect(estimateSecondsLeft(board({ startTime: "not a time" }), T0)).toBeNull();
    expect(
      estimateSecondsLeft(board({ picks: [{ pickNo: 4, pickedAt: "garbage" }] }), T0),
    ).toBeNull();
  });

  it("treats a draft with nobody on the clock like one with no later pick to exclude", () => {
    const snap = board({ onTheClock: null, picks: [{ pickNo: 40, pickedAt: iso(T0) }] });
    expect(estimateSecondsLeft(snap, T0 + 1_000)).toBe(59);
  });
});

describe("what the team sheet says is still open", () => {
  function withOpen(openSlots: Record<string, number | undefined>): DraftState {
    const state = structuredClone(demoState({ picksMade: 30 })) as {
      live: { snapshot: DraftSnapshot };
    };
    const mine = state.live.snapshot.teams.find((t) => t.managerId === "m7")!;
    (mine as { openSlots: unknown }).openSlots = openSlots;
    return state as unknown as DraftState;
  }

  it("names a single open slot plainly, several with a count, skips the bench and full slots", () => {
    const view = buildView(
      withOpen({ BN: 4, QB: 1, RB: 2, WR: 0, FLEX: 1, TE: undefined }),
      7,
      NOW,
    );
    expect(view.me?.needs).toEqual(["QB", "2 RB", "FLEX"]);
    expect(buildView(withOpen({ BN: 6 }), 7, NOW).me?.needs).toEqual([]);
  });
});
