/** The Waivers tab's guillotine card. */
import { render } from "preact";
import { afterEach, describe, expect, it } from "vitest";

import type { Guillotine } from "../src/core/api.gen";
import { GuillotineSection } from "../src/league/Guillotine";

const root = document.createElement("div");
afterEach(() => render(null, root));

const league: Guillotine = {
  weeksLeft: 3,
  finalWeek: 18,
  teamsOut: 8,
  youAreOut: false,
  teams: [
    { name: "Alpha", mine: true, budgetLeft: 180, waiverRank: 4 },
    { name: "Bravo", mine: false, budgetLeft: null, waiverRank: null },
  ],
};

function rows(): string[][] {
  return [...root.querySelectorAll("tbody tr")].map((row) =>
    [...row.querySelectorAll("td")].map((cell) => cell.textContent ?? ""),
  );
}

describe("GuillotineSection", () => {
  it("lists who is left with money and waiver rank, unknown said so", () => {
    render(<GuillotineSection league={league} />, root);
    expect(rows()).toEqual([
      ["Alpha (you)", "$180", "4"],
      ["Bravo", "unknown", "unknown"],
    ]);
    expect(root.textContent).toContain("3 weeks to play, through week 18. 8 out so far.");
  });

  it("says when it is the last week and your team is out", () => {
    render(<GuillotineSection league={{ ...league, weeksLeft: 1, youAreOut: true }} />, root);
    expect(root.textContent).toContain("This is the last week.");
    expect(root.textContent).toContain("Your team is out.");
  });
});
