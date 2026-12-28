/** Which rows of the pick card wait under "Show more" (issue #2462). */
import { describe, expect, it } from "vitest";

import { waitsUnderMore } from "../src/core/view";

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
