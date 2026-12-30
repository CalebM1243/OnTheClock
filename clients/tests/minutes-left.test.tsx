/** Minutes of play left for each side, beside who is still to play. */
import { describe, expect, it } from "vitest";

import type { LineupOut } from "../src/core/api.gen";
import { leftLine, minutesLine } from "../src/league/matchup-words";

type Live = NonNullable<LineupOut["live"]>;

const live = (more: Partial<Live>): Live =>
  ({ points: 50, opponentPoints: 40, left: 5, opponentLeft: 6, known: true, ...more }) as Live;

const lineup = (more: Partial<Live>): LineupOut =>
  ({
    week: 16,
    opponent: "Theirs",
    best: [{ slot: "RB", player: {} }],
    live: live(more),
  }) as unknown as LineupOut;

const named = (...names: string[]) => names.map((name) => ({ name, position: "RB" }));

describe("the minutes as a sentence", () => {
  it("says both sides, or the one side that has any", () => {
    expect(minutesLine(live({ minutesLeft: 142, opponentMinutesLeft: 300 }))).toBe(
      "Minutes left: 142 yours, 300 theirs.",
    );
    expect(minutesLine(live({ minutesLeft: 142, opponentLeft: 0, opponentMinutesLeft: 0 }))).toBe(
      "142 minutes left.",
    );
    expect(minutesLine(live({ left: 0, minutesLeft: 0, opponentMinutesLeft: 1 }))).toBe(
      "1 minute left.",
    );
    // Their lineup wasn't sent: only yours can be said.
    expect(minutesLine(live({ minutesLeft: 90, opponentLeft: null }))).toBe("90 minutes left.");
  });

  it("says nothing without the minutes of a side that still plays, or when none are left", () => {
    expect(minutesLine(live({}))).toBeNull();
    expect(minutesLine(live({ minutesLeft: 142 }))).toBeNull();
    expect(minutesLine(live({ opponentMinutesLeft: 300 }))).toBeNull();
    expect(minutesLine(live({ minutesLeft: 0, opponentMinutesLeft: 0 }))).toBeNull();
  });
});

describe("who is left, with the minutes", () => {
  it("puts them beside each count while both sides play", () => {
    expect(leftLine(lineup({ minutesLeft: 142, opponentMinutesLeft: 300 }))).toBe(
      "5 of yours (142 min) and 6 of theirs (300 min) left.",
    );
    // One line on a phone, and beside how the chance has moved.
    for (const [short, phone] of [
      [true, false],
      [false, true],
    ] as const)
      expect(leftLine(lineup({ minutesLeft: 142, opponentMinutesLeft: 300 }), short, phone)).toBe(
        "5 of yours (142 min), 6 of theirs (300 min) left",
      );
  });

  it("counts only the men on a phone until a game is on", () => {
    const at = (minutesLeft: number, opponentMinutesLeft: number): string =>
      leftLine(lineup({ minutesLeft, opponentMinutesLeft }), false, true);
    expect(at(300, 360)).toBe("5 of yours, 6 of theirs left");
    // One man of either side playing is enough.
    expect(at(299, 360)).toBe("5 of yours (299 min), 6 of theirs (360 min) left");
    expect(at(300, 341)).toBe("5 of yours (300 min), 6 of theirs (341 min) left");
  });

  it("keeps its words on a phone where one side is done", () => {
    expect(
      leftLine(lineup({ opponentLeft: 0, opponentMinutesLeft: 0, minutesLeft: 142 }), true, true),
    ).toBe("They are done. 5 of yours left. 142 minutes left.");
    expect(
      leftLine(lineup({ left: 0, minutesLeft: 0, opponentMinutesLeft: 88 }), false, true),
    ).toBe("You are done. 6 of theirs left. 88 minutes left.");
  });

  it("is as before without them", () => {
    expect(leftLine(lineup({}))).toBe("5 of yours and 6 of theirs left.");
    expect(leftLine(lineup({}), true)).toBe("5 of yours, 6 of theirs left");
    expect(leftLine(lineup({}), false, true)).toBe("5 of yours, 6 of theirs left");
    // One side's minutes alone say nothing beside two counts.
    expect(leftLine(lineup({ minutesLeft: 142 }))).toBe("5 of yours and 6 of theirs left.");
    expect(leftLine(lineup({ minutesLeft: 142 }), true)).toBe("5 of yours, 6 of theirs left");
  });

  it("follows the names, and the lines for a side that is done", () => {
    const few = lineup({
      left: 1,
      opponentLeft: 1,
      leftNames: named("Jo Williams"),
      opponentLeftNames: named("Al Gibbs"),
      minutesLeft: 23,
      opponentMinutesLeft: 60,
    });
    expect(leftLine(few).replaceAll("\u00a0", " ")).toBe(
      "Still to play: J. Williams. Theirs: A. Gibbs. Minutes left: 23 yours, 60 theirs.",
    );
    expect(leftLine(few, true)).toBe(leftLine(few));
    expect(leftLine(lineup({ opponentLeft: 0, opponentMinutesLeft: 0, minutesLeft: 142 }))).toBe(
      "They are done. 5 of yours left. 142 minutes left.",
    );
    expect(leftLine(lineup({ left: 0, minutesLeft: 0, opponentMinutesLeft: 88 }))).toBe(
      "You are done. 6 of theirs left. 88 minutes left.",
    );
    expect(leftLine(lineup({ opponentLeft: null, minutesLeft: 142 }))).toBe(
      "5 of yours left. 142 minutes left.",
    );
  });

  it("is nothing once nobody is left", () => {
    expect(
      leftLine(lineup({ left: 0, opponentLeft: 0, minutesLeft: 0, opponentMinutesLeft: 0 })),
    ).toBe("");
  });
});
