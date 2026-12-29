import { describe, expect, it } from "vitest";

import { howSure } from "../src/record/words";

const total = (advised: number) => ({
  advised,
  right: 0,
  wrong: advised,
  level: 0,
  unknown: 0,
  made: 0,
  points: 0,
  outReplaced: 0,
  outPoints: 0,
});

describe("how much the lineup record can be trusted", () => {
  it("says one swap is, and more are, too few to judge by", () => {
    expect(howSure(total(1))).toBe("1 swap is too few to judge by.");
    expect(howSure(total(2))).toBe("2 swaps are too few to judge by.");
  });
});
