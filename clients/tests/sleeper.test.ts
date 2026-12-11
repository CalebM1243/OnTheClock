import { describe, expect, it } from "vitest";

import { draftIdFromInput, draftIdFromUrl } from "../src/core/sleeper";

describe("draftIdFromInput", () => {
  it("takes a draft's number, or its link in any way a person might paste it", () => {
    expect(draftIdFromInput("1234567890")).toBe("1234567890");
    expect(draftIdFromInput("  1234567890\n")).toBe("1234567890");
    expect(draftIdFromInput("https://sleeper.com/draft/nfl/1234567890")).toBe("1234567890");
    expect(draftIdFromInput(" https://sleeper.com/draft/nfl/1234567890?ftue=1 ")).toBe(
      "1234567890",
    );
    expect(draftIdFromInput("sleeper.com/draft/nfl/42/")).toBe("42");
    expect(draftIdFromInput("sleeper.app/draft/nfl/42")).toBe("42");
  });

  it("refuses everything else", () => {
    for (const text of [
      "",
      "   ",
      "abc",
      "12 34",
      "-5",
      "1".repeat(26),
      "https://example.com/draft/nfl/42",
      "https://sleeper.com.example.com/draft/nfl/42",
      "https://sleeper.com/draft/nba/42",
      "https://sleeper.com/leagues/42",
      "javascript:alert(1)",
      "42/../../admin",
      "42?x=1",
    ]) {
      expect(draftIdFromInput(text), text).toBeNull();
    }
  });

  it("agrees with the page's own address", () => {
    expect(draftIdFromUrl("https://sleeper.com/draft/nfl/42")).toBe("42");
    expect(draftIdFromUrl("not an address")).toBeNull();
  });
});
