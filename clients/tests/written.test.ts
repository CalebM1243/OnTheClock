import { describe, expect, it } from "vitest";

import { written } from "../src/board/written";

describe("a value as it is written (#3221)", () => {
  it("has no minus on a nought", () => {
    expect(written(-0.3)).toBe("0");
    expect(written(-0.04, 1)).toBe("0.0");
    expect(written(-1.2)).toBe("-1");
    expect(written(12.6)).toBe("13");
  });
});
