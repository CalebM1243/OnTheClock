import { describe, expect, it } from "vitest";

import { spacedTicks, spreadLabels } from "../src/league/Charts";

describe("spreadLabels", () => {
  it("leaves labels that are far enough apart where they are", () => {
    expect(spreadLabels([20, 60, 100], 14, 0, 200)).toEqual([20, 60, 100]);
  });

  it("pushes labels that end together apart, keeping their order", () => {
    const placed = spreadLabels([50, 51, 49], 14, 0, 200);
    expect([...placed].sort((a, b) => a - b)).toEqual([49, 63, 77]);
    expect(placed[2]).toBeLessThan(placed[0] ?? 0);
    expect(placed[0]).toBeLessThan(placed[1] ?? 0);
  });

  it("keeps every label inside the chart, even when they bunch at an edge", () => {
    const placed = spreadLabels([199, 200, 200, 198], 14, 10, 200);
    for (const y of placed) {
      expect(y).toBeGreaterThanOrEqual(10);
      expect(y).toBeLessThanOrEqual(200);
    }
    const sorted = [...placed].sort((a, b) => a - b);
    for (let i = 1; i < sorted.length; i += 1)
      expect((sorted[i] ?? 0) - (sorted[i - 1] ?? 0)).toBeGreaterThanOrEqual(14);
  });

  it("handles no labels", () => {
    expect(spreadLabels([], 14, 0, 100)).toEqual([]);
  });
});

describe("spacedTicks", () => {
  const y = (value: number) => 200 - value / 10;

  it("drops a tick whose label would sit on zero's", () => {
    expect(spacedTicks([-30, 0, 1200], y, 14)).toEqual([0, 1200]);
  });

  it("keeps all three when there is room, and each value once", () => {
    expect(spacedTicks([-500, 0, 1200], y, 14).sort((a, b) => a - b)).toEqual([-500, 0, 1200]);
    expect(spacedTicks([0, 0, 1], (v) => v * 100, 14)).toEqual([0, 1]);
  });
});
