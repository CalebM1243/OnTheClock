/** Which rows of the pick card wait under "Show more" (issue #2462). */
import { describe, expect, it } from "vitest";

import { waitsUnderMore, waitsWhileWorking } from "../src/core/view";

const row = (behind: number | null, chance: number | null) => ({ behind, chance });

describe("waitsUnderMore", () => {
  it("holds a row that is well behind and very likely to last", () => {
    expect(waitsUnderMore(row(70, 1))).toBe(true);
    expect(waitsUnderMore(row(5.1, 0.895))).toBe(true); // 90% as shown
  });

  it("keeps a row that is close, or may be gone", () => {
    expect(waitsUnderMore(row(0, 1))).toBe(false);
    expect(waitsUnderMore(row(5, 1))).toBe(false);
    expect(waitsUnderMore(row(70, 0.894))).toBe(false);
  });

  it("keeps a row whose gap or chance isn't known", () => {
    expect(waitsUnderMore(row(null, 1))).toBe(false);
    expect(waitsUnderMore(row(70, null))).toBe(false);
  });
});

describe("waitsWhileWorking", () => {
  const at = (position: "K" | "DEF" | "RB", behind: number | null) => ({
    behind,
    chance: 0.2,
    position,
  });
  it("holds back a kicker and a defense well behind, until the pick is worked out", () => {
    expect(waitsWhileWorking(at("DEF", 28))).toBe(true);
    expect(waitsWhileWorking(at("K", 30))).toBe(true);
  });
  it("keeps one that is close, and every other position", () => {
    expect(waitsWhileWorking(at("DEF", 5))).toBe(false);
    expect(waitsWhileWorking(at("K", null))).toBe(false);
    expect(waitsWhileWorking(at("RB", 28))).toBe(false);
  });
});
