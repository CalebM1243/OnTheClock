/** Where a guillotine week stands (#1462): the card's line, a decided week, the list of
 * teams, and an answer from a server that sends none of it. */
import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { LineupOut, LineupRiskOut, LineupSurviveOut, WaiverAdvice } from "../src/core/api.gen";
import { decidesLeague, standingLine } from "../src/league/guillotine-week";
import { LineupView } from "../src/league/Lineup";
import { MatchupCard } from "../src/league/MatchupCard";
import { stageOf } from "../src/league/matchup-words";
import { workOut } from "../src/league/this-week";
import committed from "./fixtures/lineup-recorded.json";

afterEach(cleanup);

const team = (
  name: string,
  projected: number,
  points: number | null = null,
  left: number | null = null,
): LineupRiskOut => ({
  team: name,
  teamId: String(name.length),
  chanceOut: 0.2,
  mine: name === "Mine",
  projected,
  points,
  left,
});

const week = (teams: LineupRiskOut[], more: Partial<LineupSurviveOut> = {}): LineupSurviveOut => ({
  chanceSet: 0.8,
  chanceBest: 0.8,
  chanceIfTheyFix: null,
  teamsLeft: teams.length,
  lastWeek: false,
  teams,
  ...more,
});

const lineup = (survive: LineupSurviveOut): LineupOut => ({
  ...(committed.knockout as unknown as LineupOut),
  survive,
});

const before = week([team("Mine", 95), team("Gang", 101), team("Touchdown Town", 88.8)]);
const on = week([team("Mine", 95, 61, 1), team("Gang", 101, 70, 0), team("Town", 88.8, 40, 2)]);
const done = (mine: number, other: number): LineupSurviveOut =>
  week([team("Mine", mine, mine, 0), team("Town", other, other, 0), team("Gang", 99, 99, 0)]);

describe("the line under the matchup", () => {
  it("says how many scores there are before the games", () => {
    expect(standingLine(before, "espn")).toBe("The lowest of 3 scores is out.");
  });

  it("gives the gap to the lowest team by projected score, either way", () => {
    expect(standingLine(on, "espn")).toBe("Projected 6.2 above the lowest, Town.");
    const behind = week([team("Mine", 85.4, 40, 1), team("Town", 88.8, 50, 1)]);
    expect(standingLine(behind, "espn")).toBe("Projected lowest, 3.4 behind Town.");
    const level = week([team("Mine", 88.8, 40, 1), team("Town", 88.8, 50, 1)]);
    expect(standingLine(level, "espn")).toBe("Projected level with the lowest, Town.");
  });

  it("says how a decided week went, naming the league's own site", () => {
    expect(standingLine(done(80, 60), "espn")).toBe("You're through. Town had the lowest score.");
    expect(standingLine(done(50, 60), "sleeper")).toBe(
      "You had the lowest score. Sleeper makes it official on Tuesday.",
    );
    expect(standingLine(done(60, 60), "espn")).toBe(
      "Tied for the lowest score. ESPN decides who is out.",
    );
  });

  it("calls two teams in the last week the league, and only then", () => {
    const two = [team("Mine", 90, 90, 0), team("Town", 80, 80, 0)];
    expect(standingLine(week(two, { lastWeek: true }), "espn")).toBe(
      "You won the league. Town had the lower score.",
    );
    expect(decidesLeague(week(two))).toBe(false);
  });

  it("decides nothing while a score or a player is unknown", () => {
    const unread = week([team("Mine", 90, 90, 0), team("Town", 80, 80, null)]);
    expect(standingLine(unread, "espn")).toMatch(/^Projected/);
    // A rival whose score didn't come (Sleeper): no "You're through", and no gap to a 0.
    const missing = week([team("Mine", 5, 5, 0), team("Town", 0, null, null)]);
    expect(standingLine(missing, "sleeper")).toBeNull();
  });
});

describe("the card", () => {
  it("draws no mark on the bar, and says the last week decides the league", () => {
    const two = week([team("Mine", 90), team("Town", 80)], { lastWeek: true });
    render(<MatchupCard lineup={lineup(two)} changes={0} site="espn" />);
    expect(document.querySelector(".otl-chance")?.getAttribute("data-solo")).toBe("true");
    expect(document.querySelector(".otl-odds-line")?.textContent).toBe("80% to win the league.");
  });

  it("is Final once decided, with no percentage and no bar", () => {
    const decided = lineup(done(50, 60));
    expect(stageOf(decided)).toBe("final");
    render(<MatchupCard lineup={decided} changes={0} site="espn" />);
    expect(screen.getByText("Final")).toBeTruthy();
    expect(document.querySelector(".otl-chance")).toBeNull();
    expect(document.body.textContent).not.toContain("%");
  });
});

const lineupPage = (survive: LineupSurviveOut): void => {
  render(<LineupView lineup={lineup(survive)} platform="espn" now={0} onRefresh={() => {}} />);
};
const rows = (): string[] =>
  [...document.querySelectorAll(".otl-risk")].map((row) => row.textContent ?? "");

describe("the list of teams", () => {
  it("has each score so far, the projection, who is left and the chance", () => {
    lineupPage(on);
    expect(rows()[0]).toContain("Mine (you)projected 95.0 · 1 left61.020% out");
  });

  it("has only the projection before the games", () => {
    lineupPage(before);
    expect(rows()[1]).toContain("Gangprojected 101.020% out");
  });

  it("lists the final scores, lowest first, with no chances", () => {
    lineupPage(done(80, 60));
    expect(screen.getByRole("heading", { name: "How the week ended" })).toBeTruthy();
    expect(rows().map((row) => row.replace(/^\D*/, ""))).toEqual(["60.0", "80.0", "99.0"]);
    expect(document.body.textContent).not.toMatch(/\d% out/);
  });

  it("keeps today's table for an answer without the new numbers", () => {
    const old = week([
      { team: "Mine", chanceOut: 0.2, mine: true },
      { team: "Town", chanceOut: 0.8, mine: false },
    ] as LineupRiskOut[]);
    lineupPage(old);
    expect(document.querySelector(".otl-risk")).toBeNull();
    expect(screen.getByRole("columnheader", { name: "Chance out" })).toBeTruthy();
    expect(document.body.textContent).toContain("No opponent: the lowest of 2 scores is out.");
  });
});

describe("the team that had the lowest score", () => {
  it("is offered no pickups", () => {
    const advice = {
      week: 9,
      moves: [{ add: { playerId: "1" }, drop: null }],
      streams: [],
      lockHold: "",
    } as unknown as WaiverAdvice;
    const read = (survive: LineupSurviveOut) =>
      workOut({ kind: "ok", lineup: lineup(survive) }, { kind: "ok", advice }).picked;
    expect(read(done(50, 60))).toBeNull();
  });
});
