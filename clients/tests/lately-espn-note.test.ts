import { describe, expect, it } from "vitest";

import { espnNote } from "../src/league/Lately";
import type { ActivityOut } from "../src/core/api.gen";

const NOW = Date.parse("2027-09-22T18:00:00Z");
const move = (at: string | null): ActivityOut => ({
  kind: "free_agent",
  week: 3,
  at,
  paid: null,
  sides: [],
});

describe("how far ESPN's moves reach (#2049)", () => {
  it("says they go by week when no move has a time", () => {
    const read = new Date(NOW).toISOString();
    expect(espnNote({ moves: [move(null)], readAt: read }, NOW)).toContain("listed by week");
  });

  it("names no time when the extension didn't say when it read", () => {
    const at = new Date(NOW).toISOString();
    expect(espnNote({ moves: [move(at)], readAt: null }, NOW)).toBe(
      "As of the last read of your league on ESPN.",
    );
  });

  it("says when the league was last read once moves have times", () => {
    const read = new Date(NOW - 60_000).toISOString();
    expect(espnNote({ moves: [move(read)], readAt: read }, NOW)).toMatch(
      /^As of the last read of your league on ESPN, today at \d/,
    );
  });
});
