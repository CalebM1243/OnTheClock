/** The few words a Scouting row says of a leaguemate's habits (#1970). */
import { describe, expect, it } from "vitest";

import { shortHabits, shortWords } from "../src/scouting/short-habit";
import LIMITS from "./fixtures/habit-limits.json";

const habit = (key: string, value: number, league: number) => ({ key, value, league });

describe("one habit", () => {
  // The same list is checked against the server's sentence (test_scouting.py).
  it.each(LIMITS)("$key $value against $league says $says", ({ key, value, league, says }) => {
    const words = shortWords({ key, value, league });
    const found =
      words === null
        ? "same"
        : words.includes(" early,")
          ? "earlier"
          : words.includes(" late,")
            ? "later"
            : words.startsWith("Reaches")
              ? "reaches"
              : "falls";
    expect(found).toBe(says);
  });

  it("names the round", () => {
    expect(shortWords(habit("first_qb", 3, 6))).toBe("QB early, round 3.0");
    expect(shortWords(habit("first_te", 9.5, 6))).toBe("TE late, round 9.5");
  });

  it("has no words for a habit it doesn't know", () => {
    expect(shortWords(habit("habit:Takes a K or D/ST early", 1, 0))).toBeNull();
  });
});

describe("the row's line", () => {
  it("puts the furthest from the league first, two at most", () => {
    expect(
      shortHabits([habit("first_te", 7.5, 6), habit("first_qb", 2, 6), habit("adp_gap", 0.9, 0.1)]),
    ).toBe("QB early, round 2.0 · TE late, round 7.5");
  });

  it("names a kicker or defense only when nothing else differs", () => {
    const kicker = habit("first_k", 9, 14);
    expect(shortHabits([kicker, habit("adp_gap", 0.9, 0.1)])).toBe(
      "Reaches ahead of the usual pick",
    );
    expect(shortHabits([kicker, habit("first_qb", 6, 6)])).toBe("Kicker early, round 9.0");
  });

  it("is empty when none differs", () => {
    expect(shortHabits([habit("first_qb", 6, 6.2)])).toBe("");
    expect(shortHabits([])).toBe("");
  });
});
