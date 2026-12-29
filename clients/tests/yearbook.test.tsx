/** The yearbook (issue #2877). */
import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { TransactionCard } from "../src/core/api.gen";
import { againstEach, bestPickups, bestTrades, chatLines, seasonOf } from "../src/yearbook/facts";
import { marks } from "../src/yearbook/parts";
import { readBook, type Book } from "../src/yearbook/read";
import { BookView } from "../src/yearbook/YearbookApp";

afterEach(cleanup);

const player = (name: string) => ({ playerId: name, name, position: "RB", team: "KC" });
const side = (team: number, gain: number, got: string) => ({
  team,
  gain,
  gets: [got],
  getsPlayers: [player(got)],
  gives: [],
  givesPlayers: [],
  firstWeek: 2,
  weeks: 1,
  trail: [],
  trailWeeks: [],
});

const week = (w: number, actual: number, opponent: number) => ({
  week: w,
  actual,
  best: actual,
  regret: 0,
  lostWin: false,
  opponent,
});

const luckTeam = (team: number, wins: number, losses: number, pointsFor: number) => ({
  team,
  wins,
  losses,
  ties: 0,
  pointsFor,
  pointsAgainst: 0,
  allPlayWins: 0,
  allPlayLosses: 0,
  allPlayTies: 0,
  expectedWins: wins,
  luck: 0,
  byWeek: [],
});

const CARD = {
  season: 2026,
  weeksGraded: 2,
  readAt: null,
  teamNames: { "1": "Night Owls", "2": "Sunday Scaries" },
  teams: [],
  profiles: [],
  whatif: null,
  moves: [
    { kind: "trade", week: 2, swing: 9, winner: 1, sides: [side(1, 9, "Ann"), side(2, -9, "Bo")] },
    { kind: "waiver", week: 1, swing: 30, winner: 2, sides: [side(2, 30, "Cy")] },
  ],
  luck: { weeks: [1, 2], teams: [luckTeam(1, 2, 0, 250), luckTeam(2, 0, 2, 190)] },
  regret: {
    opponentsKnown: true,
    weeks: 2,
    blunders: [],
    teams: [
      {
        team: 1,
        actual: 250,
        best: 250,
        regret: 0,
        winsLost: 0,
        weeks: [week(1, 150, 2), week(2, 100, 2)],
      },
      {
        team: 2,
        actual: 190,
        best: 190,
        regret: 0,
        winsLost: 0,
        weeks: [week(1, 91, 1), week(2, 99, 1)],
      },
    ],
  },
} as unknown as TransactionCard;

describe("what the book says", () => {
  it("finds the season's marks from its scores", () => {
    const made = seasonOf(CARD);
    expect(made).not.toBeNull();
    expect(marks(CARD, made!).map((m) => m.words)).toEqual([
      "150.00, Night Owls, week 1",
      "91.00, Sunday Scaries, week 1",
      "Night Owls over Sunday Scaries by 59.00, week 1",
      "Night Owls over Sunday Scaries by 1.00, week 2",
    ]);
  });

  it("picks the sides that gained", () => {
    expect(bestTrades(CARD).map((t) => t.gain)).toEqual([9]);
    expect(bestPickups(CARD).map((t) => t.team)).toEqual([2]);
    expect(bestPickups(CARD, 1)).toEqual([]);
  });

  it("counts a record against each team", () => {
    const games = [
      { week: 1, points: 9, opponent: 2, against: 1, result: "W" as const },
      { week: 2, points: 1, opponent: 2, against: 9, result: "L" as const },
    ];
    expect(againstEach(games)).toEqual([{ team: 2, wins: 1, losses: 1, ties: 0 }]);
  });

  it("writes five lines for the chat, leaving out what isn't known", () => {
    const all = chatLines({ card: CARD, champion: "Night Owls", highest: "150", pick: "Di" });
    expect(all.split("\n")).toHaveLength(5);
    const few = chatLines({ card: CARD, champion: null, highest: null, pick: null });
    expect(few.split("\n")).toHaveLength(2);
  });
});

describe("the book on screen", () => {
  it("shows each part that has something, and lists exactly those", () => {
    render(<BookView league="Office" book={{ card: CARD, ended: null, draft: null }} done />);
    const titles = screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent);
    // The cover's own heading is the league's name.
    expect(titles).toContain("Office");
    expect(screen.getAllByRole("link").map((a) => a.getAttribute("href"))).toEqual(
      expect.arrayContaining(["#cover", "#standings", "#line", "#moves", "#records", "#scores"]),
    );
    expect(titles).not.toContain("The draft");
    expect(screen.getByText("The book so far, after week 2")).toBeTruthy();
  });

  it("opens with the champion once the season is over", () => {
    const ended = {
      kind: "over" as const,
      words: null,
      finish: { champion: { team: 1, name: "Night Owls" }, mine: null },
    };
    render(<BookView league="Office" book={{ card: CARD, ended }} done />);
    expect(screen.getByText("Champion: Night Owls")).toBeTruthy();
    expect(screen.getByText("The 2026 season")).toBeTruthy();
  });

  it("holds Print back until everything is read", () => {
    render(<BookView league="Office" book={{ card: CARD }} done={false} />);
    const print = screen.getByRole("button", { name: "Print or save as PDF" });
    expect(print.hasAttribute("disabled")).toBe(true);
  });
});

describe("the reads", () => {
  it("go one after another and leave out what fails", async () => {
    let open = 0;
    let most = 0;
    const asked: string[] = [];
    const fetch = async (url: string) => {
      asked.push(url);
      most = Math.max(most, ++open);
      await Promise.resolve();
      open -= 1;
      const card = url.includes("/transactions");
      return { status: card ? 200 : 404, json: () => Promise.resolve(card ? CARD : {}) };
    };
    let last: Book | null = null;
    let finished = false;
    const failed = await readBook(
      { serverUrl: "", fetch, token: "t", platform: "sleeper", leagueId: "9", username: "me" },
      (book, done) => {
        last = book;
        finished = done;
      },
      () => true,
    );
    expect(failed).toBeNull();
    expect(finished).toBe(true);
    expect(most).toBe(1);
    expect(last!).toMatchObject({ draft: null, awards: null, prizes: null, built: null });
  });
});
