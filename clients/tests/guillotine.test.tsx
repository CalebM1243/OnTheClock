/** The Waivers tab's guillotine card. */
import { render } from "preact";
import { afterEach, describe, expect, it } from "vitest";

import type { Guillotine, WaiverAdvice } from "../src/core/api.gen";
import { GuillotineSection } from "../src/league/Guillotine";
import { AdviceView } from "../src/league/Waivers";

const root = document.createElement("div");
afterEach(() => render(null, root));

const league: Guillotine = {
  weeksLeft: 3,
  finalWeek: 18,
  teamsOut: 8,
  out: [],
  youAreOut: false,
  outWeek: null,
  usesFaab: true,
  over: false,
  teams: [
    { teamId: 1, name: "Alpha", mine: true, budgetLeft: 180, waiverRank: 4 },
    { teamId: 2, name: "Bravo", mine: false, budgetLeft: null, waiverRank: null },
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
    expect(root.textContent).toContain(
      "3 weeks to play, through week 18. 2 still in, 8 out so far.",
    );
  });

  it("says when it is the last week and your team is out", () => {
    render(<GuillotineSection league={{ ...league, weeksLeft: 1, youAreOut: true }} />, root);
    expect(root.textContent).toContain("This is the last week.");
    expect(root.textContent).toContain("its roster is empty");
    render(<GuillotineSection league={{ ...league, youAreOut: true, outWeek: 12 }} />, root);
    expect(root.textContent).toContain("Your team went out in week 12.");
  });

  it("says the season is over, and shows no money without FAAB", () => {
    render(<GuillotineSection league={{ ...league, over: true, usesFaab: false }} />, root);
    expect(root.textContent).toContain("The season is over");
    expect(root.textContent).not.toContain("to play");
    expect(root.textContent).not.toContain("Money left");
    expect(rows()[1]).toEqual(["Bravo", "unknown"]);
  });
});

describe("a knocked-out team", () => {
  const advice: WaiverAdvice = {
    season: 2026,
    week: 16,
    played: [],
    lookAgain: null,
    starters: [],
    roster: [],
    moves: [],
    budgetLeft: null,
    projectionsAt: null,
    resting: [],
    trending: [],
    trendingAt: null,
    newsWindow: null,
    refreshSeconds: null,
    alerts: [],
    linesAt: null,
    injuriesAt: null,
    streams: [],
    irReturns: [],
    guillotine: null,
    hasDefenders: false,
    weeklySource: "sleeper",
    smallMoves: false,
    wednesdayForecast: false,
    lockHold: "",
    keepsPlayers: false,
  };

  const hurt = {
    playerId: "7",
    name: "Back Seven",
    position: "RB",
    team: null,
    injury: null,
    projected: 0,
    perGame: 0,
    updatedAt: null,
    statusChanged: false,
    averaged: false,
    counted: null,
  };
  const irReturns = [{ player: hurt, drop: null, toIr: null, noRoom: false }];

  it("says what a late bid's points cover and where the bid comes from", () => {
    const move = {
      add: hurt,
      drop: null,
      gain: 24,
      bid: 45,
      overLimit: null,
      toIr: null,
      fromNextWeek: false,
      after: [],
      dropStarts: false,
      addable: null,
    };
    const show = (weeksLeft: number | null): void =>
      render(
        <AdviceView
          advice={{ ...advice, moves: [{ ...move, weeksLeft }] }}
          now={0}
          onRefresh={() => undefined}
        />,
        root,
      );
    show(3);
    expect(root.textContent).toContain("+24.0 pts over 3 weeks");
    expect(root.textContent).toContain("A bid is a quarter of the money");
    show(1);
    expect(root.textContent).toContain("+24.0 pts this week");
    show(null);
    expect(root.textContent).toContain("+24.0 pts");
    expect(root.textContent).not.toContain("pts over");
    expect(root.textContent).toContain("over the next few weeks");
  });

  it("gets no moves card or IR notice, while a team still in does", () => {
    const view = (youAreOut: boolean): void =>
      render(
        <AdviceView
          advice={{ ...advice, irReturns, guillotine: { ...league, youAreOut } }}
          now={0}
          onRefresh={() => undefined}
        />,
        root,
      );
    view(false);
    expect(root.textContent).toContain("Week 16 waiver moves");
    expect(root.textContent).toContain("Back Seven");
    // Your own moves lead while you're in; once out, the table of teams does.
    const headings = (): string[] =>
      [...root.querySelectorAll("h2")].map((h) => h.textContent ?? "");
    const at = (start: string): number => headings().findIndex((h) => h.startsWith(start));
    expect(at("Week 16 waiver moves")).toBeLessThan(at("What the others can bid"));
    view(true);
    expect(at("The teams still in")).toBe(0);
    expect(root.textContent).not.toContain("waiver moves");
    expect(root.textContent).not.toContain("Back Seven");
    expect(root.textContent).toContain("Your team counts as out");
  });
});
