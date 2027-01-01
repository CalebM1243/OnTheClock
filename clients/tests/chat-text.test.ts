/** The league pages as text for a group chat (issue #2315). */
import { describe, expect, it } from "vitest";

import type { LuckTeamOut, OddsTeamOut, PlayoffOdds, PowerTeamOut } from "../src/core/api.gen";
import { chatName, luckText, oddsText, powerText, standingsText } from "../src/league/chat-text";

const head = { league: "Sunday League", address: "https://x.test/app/league/" };
const NAMES = ["Tackle Box", "Hail Marys", "Punt Intended", "Goal Line", "Bye Weekers", "Red Zone"];
const label = (team: number): string => NAMES[team - 1] ?? `Team ${team}`;

const record = (team: number, wins: number, luck: number): LuckTeamOut => ({
  team,
  wins,
  losses: 14 - wins,
  ties: 0,
  pointsFor: 1612.44 - team,
  pointsAgainst: 1500,
  luck,
  expectedWins: wins - luck,
  allPlayWins: 0,
  allPlayLosses: 0,
  allPlayTies: 0,
  byWeek: [],
});

const RECORDS = [record(1, 11, 2.14), record(2, 9, -1.3), record(3, 8, 0.02)];

it("does without a bracket field, as the page does", () => {
  const odds = { weeks: [1], inSeason: true, teams: [], teamNames: {} } as unknown as PlayoffOdds;
  expect(oddsText(head, odds).split("\n")[0]).toBe("Sunday League: playoff odds after week 1");
});

describe("standings", () => {
  it("is a line a team, in the page's order", () => {
    expect(standingsText(head, RECORDS, label, { after: 14 })).toBe(
      [
        "Sunday League: standings after 14 weeks",
        "1. Tackle Box 11-3, 1,611.4 pts",
        "2. Hail Marys 9-5, 1,610.4 pts",
        "3. Punt Intended 8-6, 1,609.4 pts",
        "https://x.test/app/league/",
      ].join("\n"),
    );
  });

  it("says when it is as if scores hold, and does without a league name", () => {
    const text = standingsText({ ...head, league: null }, RECORDS, label, { after: 9, held: 10 });
    expect(text.split("\n")[0]).toBe("Standings, week 10 if scores hold");
  });

  it("keeps fourteen long names under 1,000 characters", () => {
    const teams = Array.from({ length: 14 }, (_, at) => record(at + 1, 7, 0));
    const text = standingsText(head, teams, () => "A".repeat(40), { after: 14 });
    expect(text.length).toBeLessThan(1000);
    expect(text).not.toContain("(you)");
  });
});

it("keeps a name to one line of 30 letters", () => {
  expect(chatName("Two\nLines  here")).toBe("Two Lines here");
  expect(chatName("B".repeat(40))).toBe(`${"B".repeat(30)}…`);
});

it("says power rankings with the move in words", () => {
  const team = (rank: number, movement: number, previousRank: number | null): PowerTeamOut => ({
    team: rank,
    rank,
    name: label(rank),
    movement,
    previousRank,
    rating: 0,
    blurb: "",
    history: [],
    streak: 0,
    allPlayGames: 0,
    allPlayWins: 0,
    averagePoints: 0,
    recentPoints: 0,
  });
  expect(powerText(head, [team(2, -1, 1), team(1, 1, 2), team(3, 0, 3)], 9)).toBe(
    [
      "Sunday League: power rankings after week 9",
      "1. Tackle Box (up 1)",
      "2. Hail Marys (down 1)",
      "3. Punt Intended",
      "https://x.test/app/league/",
    ].join("\n"),
  );
});

// Only what the text reads.
const row = (team: number, playoffs: number[], title: number[]): OddsTeamOut => ({
  team,
  playoffs,
  title,
  places: [],
});

const odds = (more: Partial<PlayoffOdds>): PlayoffOdds => ({
  ahead: [],
  bracket: null,
  inSeason: true,
  medianGame: false,
  mine: 1,
  playoffTeams: 4,
  readAt: "2026-12-01T00:00:00Z",
  regularWeeks: 14,
  swings: [],
  teamNames: { "1": "Tackle Box", "2": "Hail Marys", "3": "Punt Intended" },
  teams: [
    row(1, [0.5, 0], [0.1, 0]),
    row(2, [0.6, 0.91], [0.1, 0.14]),
    row(3, [0.6, 1], [0.1, 0.5]),
  ],
  weeks: [8, 9],
  ...more,
});

describe("playoff odds", () => {
  it("lists the best chance first, and calls nothing certain while games are left", () => {
    expect(oddsText(head, odds({}))).toBe(
      [
        "Sunday League: playoff odds after week 9",
        "Punt Intended >99% playoffs, 50% title",
        "Hail Marys 91% playoffs, 14% title",
        "Tackle Box <1% playoffs, <1% title",
        "https://x.test/app/league/",
      ].join("\n"),
    );
  });

  it('says "in" and "out" once every game is played', () => {
    const lines = oddsText(head, odds({ inSeason: false })).split("\n");
    expect(lines[1]).toBe("Punt Intended in, 50% title");
    expect(lines[3]).toBe("Tackle Box out");
  });

  it("gives the bracket's title chances once the playoffs have started", () => {
    const bracket = {
      teams: [
        { team: 1, state: "out", title: 0 },
        { team: 2, state: "in", title: 0.42 },
      ],
    } as unknown as PlayoffOdds["bracket"];
    expect(oddsText(head, odds({ bracket }))).toBe(
      "Sunday League: title odds\nHail Marys 42% title\nTackle Box out\nhttps://x.test/app/league/",
    );
  });
});

it("names the three luckiest and the three unluckiest", () => {
  const teams = [1, 2, 3, 4, 5, 6].map((team) => record(team, 7, (team - 3.5) / 2));
  expect(luckText(head, teams, label, 9)).toBe(
    [
      "Sunday League: luck after 9 weeks",
      "Luckiest:",
      "Red Zone +1.3 wins",
      "Bye Weekers +0.8 wins",
      "Goal Line +0.3 wins",
      "Unluckiest:",
      "Tackle Box -1.3 wins",
      "Hail Marys -0.8 wins",
      "Punt Intended -0.3 wins",
      "https://x.test/app/league/",
    ].join("\n"),
  );
});
