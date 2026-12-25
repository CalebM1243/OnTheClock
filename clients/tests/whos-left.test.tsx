/** Who's left (#1465): the race, and what the number beside each team is. */
import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { Guillotine, LineupOut, LineupRiskOut } from "../src/core/api.gen";
import { WhosLeft } from "../src/league/WhosLeft";
import committed from "./fixtures/lineup-recorded.json";

afterEach(cleanup);

const league = (n: number): Guillotine => ({
  weeksLeft: 3,
  finalWeek: 17,
  teams: Array.from({ length: n }, (_, i) => ({
    teamId: i + 1,
    name: `Team ${i + 1}`,
    mine: i === 0,
    budgetLeft: null,
    waiverRank: null,
  })),
  teamsOut: 0,
  out: [],
  youAreOut: false,
  outWeek: null,
  usesFaab: true,
  over: false,
});

const risk = (id: number, chanceOut: number, points: number | null): LineupRiskOut => ({
  team: `Team ${id}`,
  teamId: String(id),
  chanceOut,
  mine: id === 1,
  projected: 90,
  points,
  left: points === null ? null : 0,
});

function show(teams: LineupRiskOut[], lastWeek = false): string[] {
  const survive = {
    chanceSet: 0.8,
    chanceBest: 0.8,
    chanceIfTheyFix: null,
    teamsLeft: teams.length,
    lastWeek,
    teams,
  };
  const lineup = { ...(committed.knockout as unknown as LineupOut), survive };
  render(<WhosLeft league={league(teams.length)} lineup={lineup} />);
  return [...document.querySelectorAll(".otl-who-list li")].map((row) =>
    `${row.querySelector(".otl-who-name")?.textContent} ${row.querySelector(".num")?.textContent}`.replace(
      /\s+/g,
      " ",
    ),
  );
}

describe("who's left", () => {
  it("goes by the chance to survive while the week is open", () => {
    const rows = show([risk(1, 0.3, null), risk(2, 0.1, null), risk(3, 0.6, null)]);
    expect(screen.getByText("Chance to survive this week.")).toBeTruthy();
    expect(rows).toEqual(["Team 2 90%", "Team 1 you 70%", "Team 3 40%"]);
  });

  it("speaks of winning the league when two teams play its last week", () => {
    show([risk(1, 0.3, null), risk(2, 0.7, null)], true);
    expect(screen.getByText("Chance to win the league.")).toBeTruthy();
  });

  it("gives the scores, not a chance, once the week is decided", () => {
    const rows = show([risk(1, 0, 80), risk(2, 1, 60.5), risk(3, 0, 99)]);
    expect(screen.getByText("This week's final scores.")).toBeTruthy();
    expect(rows).toEqual(["Team 3 99.0", "Team 1 you 80.0", "Team 2 60.5"]);
  });
});
