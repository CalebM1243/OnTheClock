import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type {
  PlayoffOdds,
  PowerRankings,
  StrengthsOut,
  TransactionCard,
} from "../src/core/api.gen";
import type { LeagueFetch } from "../src/league/load";
import { compareTab } from "../src/league/TwoTeams";
import { aheadOf, compareRows, lastMet, pairOf, seriesOf } from "../src/league/two-teams";
import { takeTradeTeam, wishCompareTeam } from "../src/player/trade-wish";

const LEAGUE = "123456789012345678";

const luck = (team: number, wins: number, pointsFor: number, won: number, value: number) => ({
  team,
  wins,
  losses: 4 - wins,
  ties: 0,
  pointsFor,
  pointsAgainst: 400,
  allPlayWins: won,
  allPlayLosses: 8 - won,
  allPlayTies: 0,
  luck: value,
  expectedWins: 2,
  byWeek: [],
});

const weeks = (points: readonly number[], opponent: number) =>
  points.map((actual, at) => ({ week: at + 1, actual, opponent, best: actual, regret: 0 }));

const CARD = {
  moves: [],
  teams: [],
  weeksGraded: 4,
  mine: 1,
  teamNames: { "1": "My Guys", "2": "Sunday Scaries", "3": "Third" },
  luck: { teams: [luck(1, 3, 480, 6, 0.5), luck(2, 1, 400, 2, -0.5), luck(3, 2, 440, 4, 0)] },
  regret: {
    opponentsKnown: true,
    teams: [
      { team: 1, weeks: weeks([100, 120, 130, 130], 2) },
      { team: 2, weeks: weeks([90, 100, 100, 110], 1) },
      { team: 3, weeks: weeks([110, 110, 110, 110], 2) },
    ],
  },
} as unknown as TransactionCard;

const power = (team: number, averagePoints: number) => ({
  team,
  averagePoints,
  name: `Team ${team}`,
  rank: team,
  blurb: "",
  history: [],
});
const POWER = {
  week: 4,
  teams: [power(1, 120), power(2, 100), power(3, 110)],
} as unknown as PowerRankings;

const strength = (team: number, QB: number, WR: number) => ({
  team,
  positions: [
    { position: "QB", points: QB, place: 1 },
    { position: "WR", points: WR, place: 1 },
  ],
});
const STRENGTHS = {
  week: 5,
  weeks: 10,
  teams: [strength(1, 20, 30), strength(2, 20.2, 40), strength(3, 18, 35)],
} as unknown as StrengthsOut;

const ODDS = {
  inSeason: true,
  mine: 1,
  weeks: [4],
  swings: [],
  playoffTeams: 2,
  teamNames: CARD.teamNames,
  teams: [
    { team: 1, playoffs: [0.8], title: [0.4] },
    { team: 2, playoffs: [0.25], title: [0.1] },
    { team: 3, playoffs: [0.5], title: [0.2] },
  ],
  ahead: [
    { week: 5, team: 1, opponent: 3, chance: 0.6 },
    { week: 5, team: 2, opponent: 1, chance: 0.4 },
    { week: 6, team: 2, opponent: 3, chance: 0.4 },
  ],
} as unknown as PlayoffOdds;

const RIVALRIES = {
  teams: [1, 2, 3],
  myTeam: 1,
  pairs: [
    { teamA: 1, teamB: 2, winsA: 3, winsB: 1, ties: 0, pointsA: 500, pointsB: 450, streak: 1 },
  ],
  closest: [],
  blowouts: [],
  games: 4,
  seasons: 1,
  leftOut: 0,
  teamNames: {},
};

const ANSWERS = {
  card: CARD,
  power: POWER,
  strengths: STRENGTHS,
  odds: ODDS,
  rivalries: RIVALRIES as never,
};

const rows = (teams: readonly [number, number], headToHead = true, answers = ANSWERS) =>
  compareRows(answers, teams, headToHead).map((r) => [r.label, r.a.text, r.b.text, r.ahead]);

describe("the rows", () => {
  it("say each page's own number and which side is ahead", () => {
    expect(rows([1, 2])).toEqual([
      ["Record", "3-1", "1-3", "a"],
      ["Points a game", "120.0", "100.0", "a"],
      ["Last four weeks", "120.0", "100.0", "a"],
      ["QB a week ahead", "20.0", "20.2", "even"],
      ["WR a week ahead", "30.0", "40.0", "b"],
      ["Against everyone", "6-2", "2-6", "a"],
      ["Luck, in wins", "+0.5", "-0.5", "none"],
      ["Games left", "1", "2", "none"],
      ["Opponents left score", "110.0", "115.0", "a"],
      ["Playoff chance", "80%", "25%", "a"],
    ]);
  });

  it("leave out only what a missing answer held", () => {
    const labels = (answers: typeof ANSWERS) => rows([1, 2], true, answers).map(([label]) => label);
    const all = labels(ANSWERS);
    const without = (key: keyof typeof ANSWERS) =>
      all.filter((label) => !labels({ ...ANSWERS, [key]: null as never }).includes(label));
    expect(without("card")).toEqual([
      "Record",
      "Last four weeks",
      "Against everyone",
      "Luck, in wins",
    ]);
    expect(without("power")).toEqual(["Points a game", "Opponents left score"]);
    expect(without("strengths")).toEqual(["QB a week ahead", "WR a week ahead"]);
    expect(without("odds")).toEqual(["Games left", "Opponents left score", "Playoff chance"]);
    expect(without("rivalries")).toEqual([]);
  });

  it("have no schedule rows without head-to-head games", () => {
    expect(rows([1, 2], false).map(([label]) => label)).not.toContain("Games left");
  });

  it("wait for three weeks before the last four", () => {
    const early = {
      ...CARD,
      regret: { ...CARD.regret, teams: [{ team: 1, weeks: weeks([1, 2], 2) }] },
    } as unknown as TransactionCard;
    const labels = rows([1, 1], true, { ...ANSWERS, card: early }).map(([label]) => label);
    expect(labels).not.toContain("Last four weeks");
  });

  it("call close numbers even", () => {
    expect(aheadOf(100, 101, "more")).toBe("even");
    expect(aheadOf(100, 110, "more")).toBe("b");
    expect(aheadOf(100, 110, "less")).toBe("a");
    expect(aheadOf(1, 2, "neither")).toBe("none");
  });

  it("turn the series to the left team", () => {
    expect(seriesOf(RIVALRIES as never, 2, 1)).toEqual({ winsA: 1, winsB: 3, ties: 0 });
    expect(seriesOf(RIVALRIES as never, 1, 3)).toBeNull();
    expect(lastMet(CARD, 1, 2)?.week).toBe(4);
    expect(lastMet(CARD, 1, 3)).toBeNull();
  });

  it("never put one team on both sides", () => {
    expect(pairOf([1, 2, 3], 2, [null, null])).toEqual([2, 1]);
    expect(pairOf([1, 2, 3], 2, [null, 3])).toEqual([2, 3]);
    expect(pairOf([1, 2, 3], 2, [null, 2])).toEqual([1, 2]);
    expect(pairOf([1, 2, 3], null, [3, 3])).toEqual([3, 1]);
    expect(pairOf([1], 1, [null, null])).toBeNull();
  });
});

const storage = {
  getItem: (key: string): string | null =>
    key === "ontheclock.league.v1" ? JSON.stringify({ username: "me", leagueId: LEAGUE }) : null,
  setItem: (): void => undefined,
  removeItem: (): void => undefined,
};

function server(answers: Record<string, unknown>) {
  return vi.fn<LeagueFetch>((url: string) => {
    const body = answers[new URL(url).pathname.split("/").pop() ?? ""];
    return Promise.resolve({
      status: body === undefined ? 500 : 200,
      json: () => Promise.resolve(body ?? {}),
    });
  });
}

const ALL = {
  transactions: CARD,
  power: POWER,
  strengths: STRENGTHS,
  "playoff-odds": ODDS,
  rivalries: RIVALRIES,
};

const show = (fetch: LeagueFetch, onOpenTab: (id: string) => void = () => undefined) =>
  render(
    compareTab.panel({
      fetch,
      serverUrl: "https://x.test",
      token: "league-token-0123456789",
      platform: "sleeper",
      storage,
      now: () => 0,
      onKey: () => undefined,
      onOpenTab,
    }),
  );

describe("the page", () => {
  afterEach(cleanup);

  it("puts your team beside the one asked for, with the series", async () => {
    wishCompareTeam(3);
    show(server(ALL));
    await screen.findByRole("heading", { name: "My Guys and Third" });
    expect(screen.getByRole("table", { name: "My Guys and Third, side by side" })).toBeTruthy();
    const right = screen.getByRole<HTMLSelectElement>("combobox", { name: "Right team" });
    expect([...right.options].filter((o) => o.disabled).map((o) => o.value)).toEqual(["1"]);
    fireEvent.change(right, { target: { value: "2" } });
    await screen.findByText("3-1 to My Guys.");
    expect(screen.getByText(/Last met in week 4/).textContent).toContain("Sunday Scaries 110.0");
  });

  it("opens Trades with the other team chosen", async () => {
    const onOpenTab = vi.fn();
    show(server(ALL), onOpenTab);
    fireEvent.click(await screen.findByRole("button", { name: "See trades with them" }));
    expect(onOpenTab).toHaveBeenCalledWith("trade");
    expect(takeTradeTeam()).toBe("2");
  });

  it("stands on what answered when the others fail", async () => {
    show(server({ power: POWER }));
    await screen.findByRole("table");
    await waitFor(() => expect(screen.queryByText("Reading the rest…")).toBeNull());
    expect(screen.getAllByRole("rowheader").map((c) => c.textContent)).toEqual(["Points a game"]);
  });

  it("says so when nothing answers", async () => {
    show(server({}));
    await screen.findByRole("button", { name: /try again/i });
  });
});
