import { describe, expect, it } from "vitest";

import { twoColumns } from "../src/league/split-cards";

const cut = (heights: number[]): number[][] =>
  twoColumns(heights, (n) => n).map((part) => [...part]);

describe("cards in two columns", () => {
  it("breaks where the taller column is shortest, keeping the order", () => {
    expect(cut([9, 2, 2, 2, 2])).toEqual([[9], [2, 2, 2, 2]]);
    expect(cut([2, 2, 2, 9])).toEqual([[2, 2, 2], [9]]);
    expect(cut([3, 3, 3])).toEqual([[3, 3], [3]]);
  });

  it("makes no empty column", () => {
    expect(cut([])).toEqual([]);
    expect(cut([5])).toEqual([[5]]);
  });
});
