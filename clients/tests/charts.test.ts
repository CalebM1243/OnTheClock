import { describe, expect, it } from "vitest";

import { niceTicks, tickText } from "../src/league/chartkit";
import { barFraction } from "../src/league/DivergingBars";

describe("niceTicks", () => {
  it("picks round steps and includes zero", () => {
    expect(niceTicks(-490, 5452, 4)).toEqual([0, 2000, 4000]);
    expect(niceTicks(-9.5, 9.5, 4)).toEqual([-5, 0, 5]);
    expect(niceTicks(0, 1, 4)).toEqual([0, 0.5, 1]);
  });

  it("copes with a flat range", () => {
    expect(niceTicks(3, 3)).toEqual([3]);
  });
});

describe("tickText", () => {
  it("writes whole numbers with thousands separators", () => {
    expect(tickText(5452)).toBe("5,452");
    expect(tickText(-2000)).toBe("-2,000");
  });
});

describe("barFraction", () => {
  it("scales to the biggest value, either side of zero", () => {
    expect(barFraction(50, 100)).toBe(0.5);
    expect(barFraction(-100, 100)).toBe(1);
    expect(barFraction(0, 100)).toBe(0);
  });
  it("never exceeds the full length", () => {
    expect(barFraction(150, 100)).toBe(1);
  });
});
