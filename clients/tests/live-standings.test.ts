/** The standings if this week's scores hold: the card's records with the week added (#1982). */
import { describe, expect, it } from "vitest";

import type { AroundOut, LineupOut, LuckOut, TeamScoreOut } from "../src/core/api.gen";
import { liveStandings } from "../src/league/live-standings";

function team(id: number, wins: number, losses: number, pointsFor: number, ties = 0) {
  return {
    team: id,
    wins,
    losses,
    ties,
    allPlayWins: 0,
    allPlayLosses: 0,
    allPlayTies: 0,
    expectedWins: wins,
    luck: 0,
    pointsFor,
    pointsAgainst: 500,
    byWeek: [],
  };
}

const LUCK: LuckOut = {
  weeks: [1, 2, 3, 4],
  teams: [team(1, 2, 2, 400), team(2, 4, 0, 600), team(3, 2, 2, 450), team(4, 1, 3, 300)],
};

function score(id: number, points: number | null): TeamScoreOut {
  return { teamId: String(id), name: `Team ${id}`, points, left: 1, chance: null, projected: null };
}

function around(over: Partial<AroundOut> = {}): AroundOut {
  return {
    asOf: null,
    before: false,
    idle: [],
    ranked: [],
    games: [
      { first: score(1, 120), second: score(2, 90) },
      { first: score(3, 100), second: score(4, 100) },
    ],
    ...over,
  };
}

const lineup = (over: Partial<AroundOut> = {}, week = 5): Pick<LineupOut, "week" | "around"> => ({
  week,
  around: around(over),
});

const rows = (held: ReturnType<typeof liveStandings>): string[] =>
  held!.teams.map(
    (t) => `${t.team} ${t.wins}-${t.losses}-${t.ties} ${t.pointsFor}/${t.pointsAgainst}`,
  );

describe("the standings if the scores hold", () => {
  it("adds a win, a loss and a tie, the points and who moved", () => {
    const held = liveStandings(LUCK, lineup(), 14)!;
    expect(held.week).toBe(5);
    expect(rows(held)).toEqual([
      "2 4-1-0 690/620",
      "1 3-2-0 520/590",
      "3 2-2-1 550/600",
      "4 1-3-1 400/600",
    ]);
    expect([...held.moved]).toEqual([
      [2, 0],
      [1, 1],
      [3, -1],
      [4, 0],
    ]);
  });

  it("breaks a tie in records by points for, this week's included", () => {
    const luck: LuckOut = { weeks: [1], teams: [team(1, 1, 0, 100), team(2, 1, 0, 90)] };
    const games = [{ first: score(1, 50), second: score(2, 80) }];
    const even: LuckOut = { weeks: [1], teams: [team(1, 0, 1, 100), team(2, 1, 0, 90)] };
    expect(rows(liveStandings(luck, lineup({ games }, 2), 14))[0]).toMatch(/^2 2-0/);
    expect(liveStandings(even, lineup({ games }, 2), 14)!.teams.map((t) => t.team)).toEqual([2, 1]);
    const swapped = [{ first: score(1, 200), second: score(2, 80) }];
    expect(
      liveStandings(even, lineup({ games: swapped }, 2), 14)!.teams.map((t) => t.team),
    ).toEqual([1, 2]);
  });

  it("adds the result against the league's median, the median itself a tie", () => {
    // Scores 120, 90, 100, 100: the median is 100.
    const held = liveStandings({ ...LUCK, medianGame: true }, lineup(), 14);
    expect(rows(held)).toEqual([
      "2 4-2-0 690/620",
      "1 4-2-0 520/590",
      "3 2-2-2 550/600",
      "4 1-3-2 400/600",
    ]);
  });

  it("has no median while a team has a bye, its score not sent", () => {
    const luck: LuckOut = { ...LUCK, medianGame: true, teams: LUCK.teams.slice(0, 3) };
    const games = [{ first: score(1, 10), second: score(2, 30) }];
    // Three teams, one of them without a game: its score isn't known, so no median.
    expect(liveStandings(luck, lineup({ games, idle: ["Team 3"] }), 14)).toBeNull();
  });

  it("leaves a team with a bye as it was, in a league without a median", () => {
    const luck: LuckOut = { ...LUCK, teams: LUCK.teams.slice(0, 3) };
    const games = [{ first: score(1, 10), second: score(2, 30) }];
    const held = liveStandings(luck, lineup({ games, idle: ["Team 3"] }), 14);
    expect(rows(held)).toContain("3 2-2-0 450/500");
  });

  it.each([
    ["no scores of the league", { week: 5, around: undefined }],
    ["no game has started", lineup({ before: true })],
    ["a team is missing", lineup({ games: around().games.slice(0, 1) })],
    [
      "a team has no score",
      lineup({ games: [around().games[0]!, { first: score(3, null), second: score(4, 1) }] }),
    ],
    [
      "a team it doesn't know",
      lineup({ games: [around().games[0]!, { first: score(3, 1), second: score(9, 1) }] }),
    ],
    ["a team twice", lineup({ games: [around().games[0]!, around().games[0]!] })],
    ["the week's games aren't known", lineup({ ranked: [score(3, 1)] })],
    ["no games at all", lineup({ games: [], idle: ["a", "b", "c", "d"] })],
    ["a week the card already has", lineup({}, 4)],
    ["a week too far on", lineup({}, 6)],
    [
      "a playoff week of yours",
      { ...lineup(), playoffs: { round: "final", state: "in" as const } },
    ],
  ])("says nothing when %s", (_, given) => {
    expect(liveStandings(LUCK, given as LineupOut, 14)).toBeNull();
  });

  it("says nothing after the regular season, or where the site's records differ", () => {
    expect(liveStandings(LUCK, lineup(), 4)).toBeNull();
    expect(liveStandings({ ...LUCK, standingsDiffer: true }, lineup(), 14)).toBeNull();
  });
});
