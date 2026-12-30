/** What a side still needs to win (#2873). Every player is made up. */
import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { LineupNameOut, LineupOut } from "../src/core/api.gen";
import { cardNeed, needOf, stepOf, type Need } from "../src/league/need";
import { NeedLine } from "../src/league/NeedLine";

afterEach(cleanup);

const who = (name: string, more: Partial<LineupNameOut> = {}): LineupNameOut => ({
  name,
  position: "WR",
  playerId: name,
  team: "BUF",
  ...more,
});
const settled = (): boolean => false;
const A = who("Ada Quarles");
const B = who("Bo Jessup");
const C = who("Cy Larkin");

function lineup(
  points: number,
  theirs: number,
  mine: LineupNameOut[],
  rivals: LineupNameOut[],
  more: Record<string, unknown> = {},
): LineupOut {
  const live = {
    points,
    opponentPoints: theirs,
    left: mine.length,
    opponentLeft: rivals.length,
    leftNames: mine,
    opponentLeftNames: rivals,
    known: true,
    rough: true,
    unscored: false,
    ended: false,
    asOf: null,
  };
  return { live, opponent: "Them", noOdds: null, ...more } as unknown as LineupOut;
}

const words = (need: Need | null): string =>
  need === null
    ? ""
    : need.said
        .map((part) => (typeof part === "string" ? part : part.map((p) => p.name).join("+")))
        .join("");
const said = (...args: Parameters<typeof lineup>): string =>
  words(needOf(lineup(...args), settled));

describe("what is needed", () => {
  it("has one decimal, as the scores beside it, but where the hundredths decide", () => {
    // 130.92 less 98.71: 32.2 on the card, and 32.2 more would not be enough.
    expect(said(98.71, 130.92, [A], [])).toBe("You need 32.3 from Ada Quarles.");
    expect(said(98.71, 130.92, [A], [B])).toContain("32.3");
    expect(said(98.71, 98.75, [A], [])).toBe("You need 0.05 from Ada Quarles.");
    expect(said(98.71, 98.71, [A], [])).toBe("You need 0.01 from Ada Quarles.");
  });

  it("steps by hundredths only where the scores have them", () => {
    expect(stepOf([80, 93.5])).toBe(0.1);
    expect(stepOf([80.22, 93.5])).toBe(0.01);
  });

  it("says what mine need when only they are left", () => {
    expect(said(80, 93.5, [A], [])).toBe("You need 13.6 from Ada Quarles.");
    expect(said(80, 93.52, [A, B], [])).toBe("You need 13.6 from Ada Quarles+Bo Jessup together.");
    expect(said(90, 90, [A, B, C], [])).toBe(
      "You need 0.1 from Ada Quarles+Bo Jessup+Cy Larkin together.",
    );
    expect(said(95, 90, [A], [])).toBe("You win unless you lose points.");
  });

  it("says what theirs need when only they are left", () => {
    expect(said(99.2, 90, [], [B])).toBe("They need 9.3 from Bo Jessup to pass you.");
    expect(said(90, 90, [], [B, C])).toBe(
      "They need 0.1 from Bo Jessup+Cy Larkin together to pass you.",
    );
    expect(said(80, 90, [], [B])).toBe("They win unless they lose points.");
  });

  it("sets one side against the other when both have players", () => {
    expect(said(80, 93.5, [A], [B])).toBe("Your Ada Quarles has to beat their Bo Jessup by 13.6.");
    expect(said(95, 90, [A], [B])).toBe(
      "Their Bo Jessup has to beat your Ada Quarles by 5.1 to pass you.",
    );
    expect(said(80, 93.5, [A, C], [B])).toBe("Yours need 13.6 more than theirs from here.");
    expect(said(95, 90, [A], [B, C])).toBe(
      "Theirs need 5.1 more than yours from here to pass you.",
    );
  });

  it("counts the games of the one man left, his whole game once he is on", () => {
    const fresh = who("Ada Quarles", { reached: 4, games: 11 });
    expect(needOf(lineup(80, 93.5, [fresh], []), settled)?.counted).toBe(
      "He has scored that in 4 of 11 games this season.",
    );
    const on = who("Ada Quarles", { reached: 1, games: 11, scored: 6.1 });
    expect(needOf(lineup(80, 93.5, [on], []), settled)?.counted).toBe(
      "That is a 19.7 game. He has had one in 1 of 11 games this season.",
    );
    expect(needOf(lineup(80, 93.5, [A], []), settled)?.counted).toBeNull();
    expect(needOf(lineup(80, 93.5, [fresh, B], []), settled)?.counted).toBeNull();
    expect(needOf(lineup(95, 90, [fresh], []), settled)?.counted).toBeNull();
  });

  it("copes with scores under zero", () => {
    expect(said(-1.5, 2, [A], [])).toBe("You need 3.6 from Ada Quarles.");
  });

  it("holds its tongue where the scores don't decide it", () => {
    const four = [A, B, C, who("Di Vance")];
    expect(said(80, 90, four, [])).toBe("");
    expect(said(80, 90, [], [])).toBe("");
    expect(said(80, 90, [A], [], { noOdds: "two weeks" })).toBe("");
    expect(said(80, 90, [A], [], { bestBall: true })).toBe("");
    expect(said(80, 90, [A], [], { survive: {} })).toBe("");
    expect(said(80, 90, [A], [], { opponent: null })).toBe("");
    expect(needOf(lineup(80, 90, [A], []), () => true)).toBeNull();
    const old = lineup(80, 90, [A], []);
    expect(needOf({ ...old, live: { ...old.live!, unscored: true } }, settled)).toBeNull();
  });

  it("draws the sentence with names that open, and the record after it", () => {
    const one = who("Ada Quarles", { reached: 4, games: 11 });
    const need = needOf(lineup(80, 93.5, [one], []), settled)!;
    const { container } = render(<NeedLine need={need} />);
    expect(container.textContent?.replaceAll("\u00a0", " ")).toBe(
      "You need 13.6 from A. Quarles. He has scored that in 4 of 11 games this season.",
    );
    expect(screen.getByText("A. Quarles")).toBeTruthy();
  });
});

describe("the line on the TV", () => {
  const team = (name: string, points: number, left: number, last?: LineupNameOut) => ({
    teamId: name,
    name,
    points,
    left,
    projected: null,
    chance: 0.5,
    ...(last ? { last } : {}),
  });

  it("says what the side behind needs from its one man", () => {
    expect(cardNeed([team("Owls", 93.5, 0), team("Hawks", 80, 1, A)])).toBe(
      "Hawks need 13.6 from A. Quarles.",
    );
    expect(cardNeed([team("Owls", 90, 0), team("Hawks", 90, 1, A)])).toBe(
      "Hawks need 0.1 from A. Quarles.",
    );
  });

  it("sets the two last men against each other", () => {
    expect(cardNeed([team("Owls", 80, 1, B), team("Hawks", 90, 1, A)])).toBe(
      "B. Jessup has to beat A. Quarles by 10.1.",
    );
  });

  it("says nothing with nobody to need, two left, or no chance to tell", () => {
    expect(cardNeed([team("Owls", 80, 0), team("Hawks", 90, 1, A)])).toBe("");
    expect(cardNeed([team("Owls", 80, 2), team("Hawks", 90, 1, A)])).toBe("");
    const two = { ...team("Hawks", 70, 1, A), chance: null };
    expect(cardNeed([two, team("Owls", 80, 0)])).toBe("");
  });
});
