/**
 * Boundaries of "this starting spot is still open, and why the advice passes it over"
 * (found by breaking the code on purpose): who counts as level with the best pick, how
 * many picks are "few", and the words for one, two and three open positions.
 */
import { describe, expect, it } from "vitest";

import type { Option } from "../src/core/api.gen";
import { TOSS_UP_POINTS, openSpotReason, openSpots } from "../src/core/view";

const option = (change: Partial<Option>): Option =>
  ({
    playerId: "p",
    name: "A Player",
    position: "RB",
    role: "bench",
    behindBest: 0,
    ...change,
  }) as Option;

const best = option({ name: "Best", position: "RB" });

describe("which option is level with the best", () => {
  it("is the first later option at an open position within the toss-up margin, exactly", () => {
    const at = (behindBest: number | null, position: Option["position"] = "WR") =>
      openSpots(best, [best, option({ name: "Rival", position, behindBest })], { WR: 1, TE: 1 }, 3)
        ?.rival?.name ?? null;
    expect(at(TOSS_UP_POINTS)).toBe("Rival");
    expect(at(TOSS_UP_POINTS + 0.01)).toBeNull();
    expect(at(null)).toBeNull(); // no gap known: not called level
    expect(at(0.5, "RB")).toBeNull(); // a position with no open spot
    expect(at(0.5, null)).toBeNull();
  });

  it("is never the best pick itself, even when it is at an open position", () => {
    const wrBest = option({ name: "Best", position: "WR", role: "bench", behindBest: 0 });
    expect(openSpots(wrBest, [wrBest], { WR: 1 }, 2)).toEqual({ positions: ["WR"], rival: null });
  });

  it("takes the first of two level options, in order", () => {
    const options = [
      best,
      option({ name: "First", position: "TE", behindBest: 0.9 }),
      option({ name: "Second", position: "WR", behindBest: 0.1 }),
    ];
    expect(openSpots(best, options, { WR: 1, TE: 1 }, 3)?.rival).toEqual({
      name: "First",
      position: "TE",
    });
  });
});

describe("how many picks are few", () => {
  it("is the open starting spots (the bench left out) plus 3, and not one more", () => {
    // Open: WR 1, FLEX 2, K 1 and a bench of 9: four starting spots, so 7 picks at most.
    const open = { WR: 1, FLEX: 2, K: 1, BN: 9 };
    expect(openSpots(best, [best], open, 7)).not.toBeNull();
    expect(openSpots(best, [best], open, 8)).toBeNull();
    // A slot with none, or an unlisted count, adds nothing.
    expect(openSpots(best, [best], { WR: 1, FLEX: undefined, BN: 4 }, 4)).not.toBeNull();
    expect(openSpots(best, [best], { WR: 1, FLEX: undefined, BN: 4 }, 5)).toBeNull();
  });

  it("is said for QB, RB, WR and TE spots only, and for a starter pick never", () => {
    expect(openSpots(best, [best], { FLEX: 1, K: 1, DEF: 1 }, 2)).toBeNull();
    expect(openSpots(best, [best], { QB: 0 }, 2)).toBeNull();
    expect(openSpots(best, [best], { QB: 1, RB: 1, WR: 1, TE: 1 }, 3)?.positions).toEqual([
      "QB",
      "RB",
      "WR",
      "TE",
    ]);
    expect(openSpots(option({ role: "starter" }), [best], { WR: 1 }, 1)).toBeNull();
  });
});

describe("the words for an open spot", () => {
  it("says the level option when there is one", () => {
    expect(openSpotReason({ positions: ["WR"], rival: { name: "Rival", position: "WR" } })).toBe(
      "WR is still open: Rival is as good a pick.",
    );
  });

  it("says one position alone, two with 'and', three with commas", () => {
    expect(openSpotReason({ positions: ["WR"], rival: null })).toBe(
      "WR is still open, but no WR left helps your team more than this pick.",
    );
    expect(openSpotReason({ positions: ["WR", "TE"], rival: null })).toBe(
      "WR and TE are still open, but nobody left there helps your team more than this pick.",
    );
    expect(openSpotReason({ positions: ["QB", "WR", "TE"], rival: null })).toBe(
      "QB, WR and TE are still open, but nobody left there helps your team more than this pick.",
    );
  });
});
