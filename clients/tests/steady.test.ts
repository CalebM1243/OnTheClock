import { describe, expect, it } from "vitest";

import type { PlayerGame } from "../src/core/api.gen";
import { missedWords, steady, steadyPair, type Steady } from "../src/player/steady";

/** Weeks from 1; `null` is a game he missed, "bye" a week off. */
const games = (...weeks: (number | null | "bye")[]): PlayerGame[] =>
  weeks.map((points, i) => ({
    week: i + 1,
    points: points === "bye" ? null : points,
    bye: points === "bye",
  }));

const of = (position: string, ...weeks: (number | null | "bye")[]): Steady => {
  const found = steady(games(...weeks), position);
  if (found === null) throw new Error("no games");
  return found;
};

const counts = (one: Steady): [number, number][] =>
  one.levels.map((level) => [level.at, level.reached]);

describe("steady", () => {
  it("is nothing before his first game", () => {
    expect(steady([], "RB")).toBeNull();
    expect(steady(games(null, "bye"), "RB")).toBeNull();
  });

  it("gives the figures but no sentence for three games", () => {
    const one = of("RB", 4, 12, 21);
    expect(counts(one)).toEqual([
      [10, 2],
      [15, 1],
      [20, 1],
    ]);
    expect([one.middle, one.best, one.worst]).toEqual([12, 21, 4]);
    expect([one.usually, one.sentence]).toEqual([null, null]);
  });

  it("leaves out a quarter at each end of four games", () => {
    const one = of("WR", 2, 8, 17, 30);
    expect(one.middle).toBe(12.5);
    expect(one.sentence).toBe("10 or more in 2 of 4 games. Usually between 8 and 17.");
  });

  it("counts fourteen games, a game he left early among them", () => {
    const one = of("TE", 1, 3, 8, 8, 9, 10, 11, 12, 13, 14, 17, 18, 22, 26);
    expect(one.headline).toEqual({ at: 10, reached: 9 });
    expect(one.usually).toEqual([8, 17]);
  });

  it("counts a zero, a score below zero, and no missed week", () => {
    const one = of("DEF", 0, -3, 6, null, "bye", 12, null);
    expect([one.games.length, one.missed, one.worst, one.middle]).toEqual([4, 2, -3, 3]);
    expect(counts(one)).toEqual([
      [5, 2],
      [10, 1],
      [15, 0],
    ]);
    expect(missedWords(one.missed)).toBe("Missed 2 games.");
    expect([missedWords(0), missedWords(1)]).toEqual([null, "Missed 1 game."]);
  });

  it("asks a quarterback for more", () => {
    expect(of("QB", 14, 19, 24, 31).levels.map((level) => level.at)).toEqual([15, 20, 25]);
  });

  it("says one game, every game and no game", () => {
    expect(of("RB", 12, 3, 4, 5).sentence).toMatch(/^10 or more in 1 of 4 games\./);
    // All equal: nothing can split them, so the usual level is kept.
    expect(of("RB", 12, 12, 12, 12).sentence).toBe("10 or more in all 4 games. Usually around 12.");
    expect(of("RB", 0, 0, 0, 0).sentence).toBe("10 or more in none of 4 games. Usually around 0.");
  });

  it("moves to the nearest five when the league's scoring makes its levels useless", () => {
    const high = of("WR", 31, 36, 44, 52);
    expect(high.headline).toEqual({ at: 35, reached: 3 });
    expect(counts(high)).toEqual([[35, 3]]);
    const low = of("RB", 1, 2, 6, 8);
    expect(low.headline).toEqual({ at: 5, reached: 2 });
  });

  it("starts the sentence at the first level that splits the games", () => {
    expect(of("RB", 11, 13, 16, 24).headline).toEqual({ at: 15, reached: 2 });
  });

  it("puts two players on one scale and one level", () => {
    const a = of("RB", 4, 12, 21, 9);
    const b = of("QB", -1, 18, 22, 33);
    expect(steadyPair(a, b, ["RB", "QB"])).toEqual({
      scale: [-1, 33],
      words: "10 or more: 2 of 4, 3 of 4.",
    });
    expect(steadyPair(a, a, ["RB", "RB"]).scale).toEqual([0, 21]);
  });
});
