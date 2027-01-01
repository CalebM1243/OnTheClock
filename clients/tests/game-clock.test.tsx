/** The real score and game clock beside players whose game is on (issue #1501). */
import { describe, expect, it } from "vitest";

import type { LineupPlayerOut, PlayerGameOut } from "../src/core/api.gen";
import { clockLine } from "../src/league/clock-line";
import { faceScore } from "../src/league/Starters";

const game = (more: Partial<PlayerGameOut> = {}): PlayerGameOut => ({
  opponent: "TB",
  points: 17,
  against: 10,
  state: "on",
  time: "Q3 4:12",
  asOf: new Date().toISOString(),
  ...more,
});

const words = (...args: Parameters<typeof clockLine>): string => {
  const line = clockLine(...args);
  return line === null ? "" : `${line.score} · ${line.time}`;
};

describe("the score line", () => {
  it.each([
    [{}, "PHI 17-10 TB · Q3 4:12"],
    [{ time: "Half" }, "PHI 17-10 TB · Half"],
    [{ time: "OT 6:20" }, "PHI 17-10 TB · OT 6:20"],
    [{ state: "over" as const, time: null, points: 24, against: 17 }, "PHI 24-17 TB · final"],
  ])("says %o", (more, said) => {
    expect(words("PHI", game(more), "playing", true)).toBe(said);
  });

  it("is left out without a score read just now", () => {
    const old = game({ asOf: new Date(Date.now() - 181_000).toISOString() });
    expect(words("PHI", old, "playing", true)).toBe("");
    expect(words("PHI", game({ asOf: "soon" }), "playing", true)).toBe("");
    expect(words("PHI", undefined, "playing", true)).toBe("");
    expect(words(null, game(), "playing", true)).toBe("");
  });

  it("never runs on beside an older read, a finished player or one yet to play", () => {
    expect(words("PHI", game(), "playing", false)).toBe("");
    expect(words("PHI", game(), "done", true)).toBe("");
    expect(words("PHI", game(), "before", true)).toBe("");
    const over = game({ state: "over", time: null });
    expect(words("PHI", over, "playing", false)).toBe("");
    expect(words("PHI", over, "done", false)).toBe("PHI 17-10 TB · final");
  });
});

describe("under a starter's face", () => {
  const player = (more: Partial<LineupPlayerOut>): LineupPlayerOut =>
    ({
      playerId: "a",
      name: "A",
      team: "PHI",
      injury: null,
      projected: 12,
      low: 5,
      high: 20,
      scored: 6,
      locked: true,
      ...more,
    }) as LineupPlayerOut;

  it("says nothing of final for one sitting out while his club still plays", () => {
    const sat = { injury: "IR", scored: 0, low: 0, high: 0, projected: 0 };
    expect(faceScore(player({ ...sat, game: game() }), true).when).toBe("");
    const over = game({ state: "over", time: null });
    expect(faceScore(player({ ...sat, game: over }), true).when).toBe("final");
  });

  it("shows the clock where it said playing", () => {
    expect(faceScore(player({}), true)).toMatchObject({ when: "playing", live: true });
    expect(faceScore(player({ game: game() }), true)).toMatchObject({
      when: "Q3 4:12",
      live: true,
    });
    expect(faceScore(player({ game: game({ state: "over", time: null }) }), true)).toMatchObject({
      when: "final",
      live: false,
    });
    expect(faceScore(player({ game: game() }), false)).toMatchObject({ when: "started" });
  });
});
