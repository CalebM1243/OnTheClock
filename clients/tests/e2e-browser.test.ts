/** tests/e2e/browser.mjs: which engine a browser check launches (OTC_ENGINE). */
import { describe, expect, it } from "vitest";

import { engineName } from "./e2e/browser.mjs";

describe("engineName", () => {
  it("is chromium unless OTC_ENGINE says otherwise", () => {
    expect(engineName({})).toBe("chromium");
    expect(engineName({ OTC_ENGINE: "chromium" })).toBe("chromium");
    expect(engineName({ OTC_ENGINE: "webkit" })).toBe("webkit");
  });

  it("refuses a name it does not know, so a typo cannot quietly run Chromium", () => {
    expect(() => engineName({ OTC_ENGINE: "safari" })).toThrow(/OTC_ENGINE/);
    expect(() => engineName({ OTC_ENGINE: "" })).toThrow(/OTC_ENGINE/);
  });
});
