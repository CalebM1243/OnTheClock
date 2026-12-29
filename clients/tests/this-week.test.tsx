import { readFileSync } from "node:fs";
import { join } from "node:path";

import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import type {
  LineupOut,
  LineupPlayerOut,
  LineupSwapOut,
  WaiverAdvice,
  WaiverMove,
  WaiverPlayer,
  WaiverStream,
} from "../src/core/api.gen";
import type { TextStore } from "../src/dashboard/remembered";
import { AdviceView } from "../src/league/Waivers";
import { LineupView } from "../src/league/Lineup";
import { LeagueApp } from "../src/league/LeagueApp";
import { ESPN_CHOICE_KEY, saveChoice, type LeagueFetch, type Loaded } from "../src/league/load";
import { waitsForLineup } from "../src/league/ThisWeek";
import { SEASON_OVER_START } from "../src/league/season-over";
import { openTab } from "./more-tabs";
import { MoveRow } from "../src/league/move-row";
import { lineupJobs, MAX_PICKUPS, pickupJobs } from "../src/league/this-week";
import { leagueCode } from "./league-code";

beforeAll(leagueCode);

afterEach(cleanup);

const TOKEN = "league-token-0123456789";
const LEAGUE = "1180208371531350016";
const ESPN_LEAGUE = "1754697";
const NOW = Date.parse("2026-12-27T15:00:00Z");
const KICKOFF = "2026-12-27T18:00:00Z";

function lp(name: string, kickoff: string | null = KICKOFF): LineupPlayerOut {
  // The server leaves `kickoff` out once the game has started.
  return {
    playerId: name,
    name,
    position: "RB",
    team: "KC",
    injury: null,
    projected: 10,
    low: 3,
    high: 18,
    locked: false,
    rain: false,
    counted: null,
    ...(kickoff === null ? {} : { kickoff }),
  };
}

function swap(start: string, sit: string | null, pointsChange: number): LineupSwapOut {
  return {
    start: lp(start),
    sit: sit === null ? null : lp(sit),
    pointsChange,
    oddsChange: 0.02,
    moves: [],
  };
}

const LINEUP: LineupOut = {
  week: 16,
  team: "Little Lambs",
  autoSubs: [],
  opponent: "Rams",
  noOdds: null,
  notes: [],
  startersKnown: true,
  fine: false,
  oddsSet: 0.65,
  oddsBest: 0.68,
  oddsIfTheyFix: null,
  pointsSet: 96.4,
  pointsBest: 110.2,
  weeklySource: "sleeper",
  opponentPoints: 118.6,
  holes: [
    {
      slot: "RB",
      player: { ...lp("Hurt Back"), injury: "Out" },
      reason: "Out",
      fix: swap("Fresh Back", null, 10.2),
    },
  ],
  changes: [swap("Good One", "Poor One", 3.4)],
  upside: null,
  closeCalls: [],
  best: [{ slot: "RB", player: lp("Good One") }],
  projectionsAt: "2026-12-27T12:00:00Z",
  rainPending: false,
};

const wp = (name: string, id = name): WaiverPlayer => ({
  playerId: id,
  name,
  position: "WR",
  team: "KC",
  injury: null,
  perGame: 10,
  updatedAt: null,
  statusChanged: false,
  averaged: false,
  counted: null,
  projected: 11.5,
});

function move(add: string, drop: string | null, gain: number): WaiverMove {
  return {
    add: wp(add),
    drop: drop === null ? null : wp(drop),
    after: [],
    dropStarts: false,
    bid: null,
    overLimit: null,
    weeksLeft: null,
    gain,
    toIr: null,
    fromNextWeek: false,
    addable: null,
  };
}

const STREAM: WaiverStream = {
  add: wp("Def A"),
  addPoints: 8.1,
  addable: null,
  bid: null,
  current: wp("Def B"),
  currentPoints: 5.4,
  drop: wp("Def B"),
  needsDrop: false,
};

const ADVICE: WaiverAdvice = {
  played: [],
  lookAgain: null,
  guillotine: null,
  season: 2026,
  week: 16,
  budgetLeft: null,
  projectionsAt: "2026-12-27T12:00:00Z",
  starters: [],
  roster: [],
  moves: [move("Cal Pickup", "Ben Bench", 8.25)],
  streams: [STREAM],
  linesAt: "2026-12-27T12:00:00Z",
  injuriesAt: null,
  hasDefenders: false,
  weeklySource: "sleeper",
  smallMoves: false,
  wednesdayForecast: false,
  lockHold: "",
  keepsPlayers: false,
  trendingAt: null,
  newsWindow: null,
  refreshSeconds: null,
  alerts: [],
  irReturns: [],
  resting: [],
  trending: [],
};

class Store implements TextStore {
  readonly data = new Map<string, string>();
  getItem(key: string): string | null {
    return this.data.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    this.data.set(key, value);
  }
}

type Reply = { status: number; body?: unknown; wait?: Promise<void> };

/** Answers the lineup and waiver calls (and ESPN's league list) with what each test gives. */
function fake(replies: { lineup: Reply; waivers: Reply }): LeagueFetch {
  return async (url) => {
    const espn = url.endsWith("/api/v1/espn/leagues");
    if (url.endsWith("/format")) return { status: 404, json: () => Promise.resolve({}) };
    const reply = espn
      ? {
          status: 200,
          body: [{ leagueId: ESPN_LEAGUE, season: 2026, readAt: "2026-12-27T12:00:00Z" }],
        }
      : url.includes("/lineup")
        ? replies.lineup
        : replies.waivers;
    await reply.wait;
    return { status: reply.status, json: () => Promise.resolve(reply.body ?? {}) };
  };
}

function app(
  fetch: LeagueFetch,
  platform: "sleeper" | "espn" = "sleeper",
  now: () => number = () => NOW,
) {
  const store = new Store();
  store.setItem("ontheclock.dashboard.v1", JSON.stringify({ token: TOKEN }));
  if (platform === "sleeper") saveChoice(store, { leagueId: LEAGUE, username: "me", name: "L" });
  else {
    store.setItem("ontheclock.league.platform.v1", "espn");
    store.setItem(ESPN_CHOICE_KEY, ESPN_LEAGUE);
  }
  return render(<LeagueApp serverUrl="https://x.test" storage={store} fetch={fetch} now={now} />);
}

const ok = (lineup: LineupOut = LINEUP, advice: WaiverAdvice = ADVICE) =>
  fake({ lineup: { status: 200, body: lineup }, waivers: { status: 200, body: advice } });

const rows = (): string[] =>
  [...document.querySelectorAll(".otl-job")].map((row) =>
    (row.textContent ?? "").replace(/\s+/g, " ").trim(),
  );
const pressed = (name: string): boolean =>
  screen.getByRole("button", { name }).getAttribute("aria-pressed") === "true";

describe.each([["sleeper"], ["espn"]] as const)("the This week tab on %s", (platform) => {
  it("lists lineup holes, then lineup changes, then pickups, then the defense", async () => {
    app(ok(), platform);
    await screen.findByRole("heading", { name: "Do now, week 16" });
    const list = rows();
    expect(list).toHaveLength(4);
    expect(list[0]).toMatch(
      /^Start Fresh Back RB KC 10\.0 pts Fix RB: Hurt Back RB KC Out \+10\.2 pts win chance \+2% Before .*$/,
    );
    expect(list[1]).toMatch(
      /^Start Good One RB KC 10\.0 pts Sit Poor One RB KC 10\.0 pts \+3\.4 pts win chance \+2% Before .*$/,
    );
    expect(list[2]).toMatch(/^Add Cal Pickup WR KC Drop Ben Bench WR KC \+8\.3 pts next weeks$/);
    expect(list[3]).toMatch(/^Add Def A DEF KC Drop Def B WR KC \+2\.7 pts this week$/);
    // The deadline comes from the first kickoff, only where the Lineup tab has one.
    expect(list[0]).toMatch(/Before \w{3} \d{1,2}:\d{2} (AM|PM)$/);
    expect(list[1]).toMatch(/Before \w{3} \d{1,2}:\d{2} (AM|PM)$/);
    expect(list[2]).not.toContain("Before");
  });

  it("says the win chance now, and once the lineup change is made", async () => {
    app(ok(), platform);
    await screen.findByText(/to win this week/);
    expect(document.querySelector(".otl-odds-line")?.textContent).toBe(
      "65% to win this week. 68% once you make the 2 lineup changes.",
    );
  });

  it("opens the tab a row came from", async () => {
    app(ok(), platform);
    await screen.findByRole("heading", { name: "Do now, week 16" });
    fireEvent.click(screen.getAllByRole("button", { name: /Start Good One/ })[0] as HTMLElement);
    expect(pressed("Lineup")).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "This week" }));
    fireEvent.click(await screen.findByRole("button", { name: /^Add Cal Pickup/ }));
    expect(pressed("Waivers")).toBe(true);
  });

  it("lists at most three pickups, then points to all of them", async () => {
    const many = [1, 2, 3, 4, 5].map((n) => move(`Add ${n}`, `Drop ${n}`, 20 - n));
    app(ok(LINEUP, { ...ADVICE, moves: many, streams: [] }), platform);
    await screen.findByRole("heading", { name: "Do now, week 16" });
    expect(rows().filter((r) => r.startsWith("Add Add"))).toHaveLength(MAX_PICKUPS);
    fireEvent.click(screen.getByRole("button", { name: "All pickups" }));
    expect(pressed("Waivers")).toBe(true);
  });

  it("tells you to refresh after a pickup, and not when there is none", async () => {
    app(ok(), platform);
    await screen.findByText("Refresh after you make a pickup: your lineup may change.");
    cleanup();
    app(ok(LINEUP, { ...ADVICE, moves: [], streams: [] }), platform);
    await screen.findByRole("heading", { name: "Do now, week 16" });
    expect(screen.queryByText(/Refresh after you make a pickup/)).toBeNull();
  });

  it("leaves out a pickup that drops a player a lineup change starts", async () => {
    const advice = {
      ...ADVICE,
      moves: [move("Cal Pickup", "Good One", 9), move("Dee Pickup", "Ben Bench", 5)],
      streams: [],
    };
    app(ok(LINEUP, advice), platform);
    await screen.findByText("See Waivers for one more pickup.");
    expect(rows().some((r) => r.includes("Cal Pickup"))).toBe(false);
    expect(rows().some((r) => r.includes("Dee Pickup"))).toBe(true);
  });

  it("counts several left out, and leaves out a defense that drops a started player", async () => {
    const advice = {
      ...ADVICE,
      moves: [move("A", "Good One", 9), move("B", "Fresh Back", 8)],
      streams: [{ ...STREAM, drop: wp("Good One"), current: wp("Good One") }],
    };
    app(ok(LINEUP, advice), platform);
    await screen.findByText("See Waivers for 3 more pickups.");
    expect(rows().some((r) => r.startsWith("Add"))).toBe(false);
    expect(rows().some((r) => r.includes("Def A"))).toBe(false);
  });

  it("keeps the opening shapes while only the waiver moves are in, so nothing is pushed down", async () => {
    let release: () => void = () => undefined;
    const wait = new Promise<void>((resolve) => (release = resolve));
    let waivers = 0;
    const answers = fake({
      lineup: { status: 200, body: LINEUP, wait },
      waivers: { status: 200, body: ADVICE },
    });
    const counting: LeagueFetch = (url, init) => {
      if (url.includes("/waivers")) waivers += 1;
      return answers(url, init);
    };
    const { container } = app(counting, platform);
    await waitFor(() => expect(waivers).toBeGreaterThan(0));
    // Time for the waiver moves to land and be drawn, if they were going to be.
    await new Promise((resolve) => setTimeout(resolve, 50));
    expect(screen.getByText("Reading your lineup and waiver moves…")).toBeTruthy();
    expect(rows()).toHaveLength(0);
    // Neither the jobs' card nor a heading stands where the score card will land.
    expect(container.querySelector(".otl-weekmain")).toBeNull();
    expect(container.querySelector(".otl-weekpage")).toBeNull();
    release();
    await waitFor(() => expect(rows()).toHaveLength(4));
    expect(screen.queryByText("Reading your lineup and waiver moves…")).toBeNull();
  });

  it("says at once that the waiver moves failed, while the lineup is still on the way", async () => {
    let release: () => void = () => undefined;
    const wait = new Promise<void>((resolve) => (release = resolve));
    app(fake({ lineup: { status: 200, body: LINEUP, wait }, waivers: { status: 500 } }), platform);
    await screen.findByText("Waiver moves didn't load.");
    expect(screen.queryByText("Reading your lineup and waiver moves…")).toBeNull();
    release();
    await waitFor(() => expect(rows()).toHaveLength(2));
  });

  it("shows the lineup at once while the waiver moves are still on the way", async () => {
    let release: () => void = () => undefined;
    const wait = new Promise<void>((resolve) => (release = resolve));
    app(
      fake({
        lineup: { status: 200, body: LINEUP },
        waivers: { status: 200, body: ADVICE, wait },
      }),
      platform,
    );
    await waitFor(() => expect(rows()).toHaveLength(2));
    expect(screen.getByText("Reading your waiver moves…")).toBeTruthy();
    release();
    await waitFor(() => expect(rows()).toHaveLength(4));
  });

  it("shows the other part and says which is missing when one fails", async () => {
    app(fake({ lineup: { status: 200, body: LINEUP }, waivers: { status: 500 } }), platform);
    await screen.findByText("Waiver moves didn't load.");
    expect(rows()).toHaveLength(2);
    expect(screen.getByRole("button", { name: "Try again" })).toBeTruthy();
    cleanup();
    app(fake({ lineup: { status: 500 }, waivers: { status: 200, body: ADVICE } }), platform);
    await screen.findByText("Lineup didn't load.");
    await waitFor(() => expect(rows()).toHaveLength(2));
    expect(screen.queryByText("Nothing to do right now.")).toBeNull();
  });

  it("says nothing to do, and when to look again, instead of an empty list", async () => {
    const quiet = { ...LINEUP, holes: [], changes: [] };
    const advice = {
      ...ADVICE,
      moves: [],
      streams: [],
      lookAgain: "2026-12-27T17:00:00Z",
    };
    app(ok(quiet, advice), platform);
    await screen.findByText("Nothing to do right now.");
    expect(document.querySelector(".otl-jobs")).toBeNull();
    expect(screen.getByText(/^Look again \w+ from \d+ (AM|PM)\.$/)).toBeTruthy();
    expect(screen.queryByText(/to win this week.*once you make/)).toBeNull();
  });

  it("gives a guillotine league its chance to survive, and a knocked-out team its own line", async () => {
    const survive = {
      chanceSet: 0.7,
      chanceBest: 0.8,
      chanceIfTheyFix: null,
      teams: [],
      teamsLeft: 8,
      lastWeek: false,
    };
    app(ok({ ...LINEUP, survive }), platform);
    await screen.findByText(/to survive this week/);
    expect(document.querySelector(".otl-odds-line")?.textContent).toBe(
      "70% to survive this week. 80% once you make the 2 lineup changes.",
    );
    cleanup();
    const out = {
      ...LINEUP,
      best: [],
      holes: [],
      changes: [],
      noOdds: "Your team was knocked out in week 9.",
    };
    app(ok(out, { ...ADVICE, moves: [], streams: [] }), platform);
    await screen.findByText("Your team was knocked out in week 9.");
    expect(screen.queryByText("Nothing to do right now.")).toBeNull();
    expect(document.querySelector(".otl-jobs")).toBeNull();
  });

  it("says how many weeks a late guillotine pickup counts for, and what is from next week", async () => {
    const moves = [
      { ...move("Long One", "Ben Bench", 6), weeksLeft: 3 },
      { ...move("Short One", "Dan Bench", 5), weeksLeft: 1 },
      { ...move("Later One", "Eve Bench", 4), fromNextWeek: true },
    ];
    app(ok(LINEUP, { ...ADVICE, moves, streams: [] }), platform);
    await waitFor(() => expect(rows()).toHaveLength(5));
    expect(rows()[2]).toMatch(/Add Long One.*\+.* pts next 3 weeks$/);
    expect(rows()[3]).toMatch(/Add Short One.*\+.* pts this week$/);
    expect(rows()[4]).toMatch(/Add Later One.*\+.* pts next weeks From next week/);
  });

  it("lists no defense from a server that sent no betting lines", async () => {
    app(ok(LINEUP, { ...ADVICE, linesAt: null }), platform);
    await waitFor(() => expect(rows()).toHaveLength(3));
    expect(rows().some((r) => r.includes("Def A"))).toBe(false);
  });

  it("names how sure each part is", async () => {
    app(ok(), platform);
    await screen.findByText(/How sure about your pickups: not proven to beat competitive managers/);
    const lines = [...document.querySelectorAll(".otl-sure")].map((l) => l.textContent ?? "");
    expect(lines).toHaveLength(2);
    expect(lines[0]).toMatch(/^How sure about your lineup: /);
  });

  it("says how sure we are in the tab's one closed fold", async () => {
    app(ok(), platform);
    await screen.findByText(/How sure about your pickups/);
    const folds = document.querySelectorAll("details.ots-about");
    expect(folds).toHaveLength(1);
    expect(folds[0]?.hasAttribute("open")).toBe(false);
    expect(folds[0]?.querySelectorAll(".otl-sure")).toHaveLength(2);
  });

  it("shows the matchup above the jobs and your starters beside them, not the lineup table", async () => {
    app(ok(), platform);
    await screen.findByRole("heading", { name: "Do now, week 16" });
    expect(document.querySelector(".otl-match")?.textContent).toContain("Rams");
    expect(document.querySelector(".otl-starters :is(.otl-faces, .otl-named)")).not.toBeNull();
    expect(document.querySelector(".otl-weekpage table")).toBeNull();
    const match = document.querySelector(".otl-match") as Node;
    expect(match.compareDocumentPosition(document.querySelector(".otl-week") as Node)).toBe(
      Node.DOCUMENT_POSITION_FOLLOWING,
    );
  });

  it("gives each row both players with pictures, a bold title and the points on the right", async () => {
    app(ok(), platform);
    await waitFor(() => expect(rows().length).toBeGreaterThan(2));
    const first = document.querySelector(".otl-job") as HTMLElement;
    expect(first.querySelectorAll(".op-pic")).toHaveLength(2);
    expect(first.querySelector(".op-pos")?.getAttribute("data-pos")).toBe("RB");
    expect(first.querySelector(".otl-half-out")?.textContent).toContain("Hurt Back");
    expect(first.querySelector(".otl-job-title")?.textContent).toBe("Start Fresh Back");
    expect(first.querySelector(".otl-half-out .op-injury")?.textContent).toBe("Out");
    expect(first.querySelector(".otl-job-right")?.textContent).toContain("+10.2 pts");
    expect(first.querySelector(".otl-job-span")?.textContent).toBe("win chance +2%");
    expect(document.querySelectorAll(".otl-job-span")[2]?.textContent).toBe("next weeks");
  });

  it("says how many lineup changes the chance after them counts", async () => {
    const one = { ...LINEUP, holes: [] };
    app(ok(one), platform);
    const odds = (): string => document.querySelector(".otl-odds-line")?.textContent ?? "";
    await waitFor(() =>
      expect(odds()).toBe("65% to win this week. 68% once you make the lineup change."),
    );
    cleanup();
    const three = { ...LINEUP, changes: [swap("A", "B", 1), swap("C", "D", 1)] };
    app(ok(three), platform);
    await waitFor(() =>
      expect(odds()).toBe("65% to win this week. 68% once you make the 3 lineup changes."),
    );
  });

  it("shows a seat nobody on the bench can fill and its pickup as one row", async () => {
    const stuck = {
      ...LINEUP,
      changes: [],
      holes: [{ slot: "WR", player: null, reason: "empty", fix: null }],
    };
    const cover = { ...move("Cal Cover", "Ben Bench", 20), addable: "now" as const };
    app(ok(stuck, { ...ADVICE, moves: [cover], streams: [] }), platform);
    await waitFor(() => expect(rows()[0]).toContain("Add Cal Cover"));
    expect(rows()[0]).toContain("Fills your WR spot. Start him after you add him.");
    expect(rows()).toHaveLength(1);
    expect(document.querySelector(".otl-jobs button")?.getAttribute("aria-label")).toBe(
      "Add Cal Cover, Drop Ben Bench, fills your WR spot, +20.0 pts, next weeks",
    );
    // With no claimable player at that position, the row says no more than before.
    cleanup();
    app(ok(stuck, { ...ADVICE, moves: [], streams: [] }), platform);
    await waitFor(() => expect(rows().length).toBeGreaterThan(0));
    expect(rows()[0]).toMatch(/No one on your bench fits\.$/);
  });
});

describe("the This week tab keeps the caution the other tabs give", () => {
  const quiet = { ...LINEUP, holes: [], changes: [] };
  const none = { ...ADVICE, moves: [], streams: [] };

  it("does not say nothing to do when the set ESPN lineup was not read, and shows its note", async () => {
    app(
      ok({ ...quiet, startersKnown: false, notes: ["We could not read your set lineup."] }, none),
      "espn",
    );
    await screen.findByText("We could not read your set lineup.");
    expect(screen.queryByText("Nothing to do right now.")).toBeNull();
  });

  it("lists a player who must leave IR, and does not say nothing to do", async () => {
    const back = { player: wp("Iris Reserve"), drop: null, toIr: null, noRoom: false };
    const line = /^Move Iris Reserve out of IR WR KC You can't add anyone until this is done$/;
    // A lineup change locks at a kickoff and nothing the IR move holds up has a time.
    app(ok(LINEUP, { ...ADVICE, irReturns: [back] }));
    await waitFor(() => expect(rows().length).toBeGreaterThan(2));
    expect(rows()[0]).not.toMatch(line);
    expect(rows().filter((row) => line.test(row))).toHaveLength(1);
    cleanup();
    app(ok(quiet, { ...none, irReturns: [back] }));
    await waitFor(() => expect(rows()).toHaveLength(1));
    expect(rows()[0]).toMatch(line);
    expect(screen.queryByText("Nothing to do right now.")).toBeNull();
  });

  it("says why the moves are held back by locked players, not nothing to do", async () => {
    app(ok(quiet, { ...none, lockHold: "drops" }));
    await screen.findByText(/The players you would drop have games that have started/);
    expect(screen.queryByText("Nothing to do right now.")).toBeNull();
    cleanup();
    app(ok(quiet, { ...none, lockHold: "ir" }));
    await screen.findByText(/A player in injured reserve has to come out/);
    expect(screen.queryByText("Nothing to do right now.")).toBeNull();
  });

  it("starts a claim with Claim and the bid, and says when a pickup can't be added today", async () => {
    const moves = [
      { ...move("Cal Claim", "Ben Bench", 8), addable: "claim" as const, bid: 12 },
      { ...move("Nan Never", "Dan Bench", 7), addable: "no" as const },
      { ...move("Una Unsure", "Eve Bench", 6), addable: "unknown" as const },
      { ...move("Now Nate", "Fay Bench", 5), addable: "now" as const },
    ];
    app(ok(LINEUP, { ...ADVICE, moves: moves.slice(0, 3), streams: [] }));
    await waitFor(() => expect(rows()).toHaveLength(5));
    expect(rows()[2]).toMatch(
      /^Claim Cal Claim WR KC Drop Ben Bench.*Bid \$12 On waiversClaim Cal Claim$/,
    );
    expect(rows()[3]).toMatch(
      /Add Nan Never.*\+.* next weeks Can't add todayNan Never can't be added today$/,
    );
    expect(rows()[4]).toMatch(/Add Una Unsure.*Check that Una Unsure isn't on waivers/);
    cleanup();
    app(ok(LINEUP, { ...ADVICE, moves: [moves[3] as WaiverMove], streams: [] }));
    await waitFor(() => expect(rows()).toHaveLength(3));
    expect(rows()[2]).toMatch(/^Add Now Nate WR KC Drop Fay Bench/);
  });

  it("says the same for the defense, and when the roster is full", async () => {
    const streams = [{ ...STREAM, addable: "claim" as const, bid: 3 }];
    app(ok(LINEUP, { ...ADVICE, moves: [], streams }));
    await waitFor(() => expect(rows()).toHaveLength(3));
    expect(rows()[2]).toMatch(/^Claim Def A DEF KC Drop Def B.*Bid \$3 On waiversClaim Def A$/);
    cleanup();
    const full = [{ ...STREAM, drop: null, needsDrop: true, addable: "no" as const }];
    app(ok(LINEUP, { ...ADVICE, moves: [], streams: full }));
    await waitFor(() => expect(rows()).toHaveLength(3));
    expect(rows()[2]).toMatch(/^Add Def A /);
    expect(rows()[2]).toContain("Def A can't be added today");
    expect(rows()[2]).toContain("Your roster is full, so drop someone to make room");
  });

  it("counts only changes that can be made for the chance after the changes", async () => {
    const stuck = {
      ...LINEUP,
      changes: [],
      holes: [{ slot: "K", player: null, reason: "empty", fix: null }],
    };
    app(ok(stuck, none));
    await waitFor(() =>
      expect(
        rows().some((r) => /Fill K: the spot is empty\s*No one on your bench fits/.test(r)),
      ).toBe(true),
    );
    expect(document.querySelector(".otl-odds-line")?.textContent).toBe("65% to win this week.");
  });

  it("shows when the ESPN lineup was read, and the lineup's own notes", async () => {
    app(ok({ ...LINEUP, notes: ["Check the weather."] }), "espn");
    await screen.findByText(/Your ESPN lineup as read \w{3} \d{1,2}:\d{2} (AM|PM)\./);
    expect(screen.getByText("Check the weather.")).toBeTruthy();
  });

  it("keeps where the numbers come from in the fold, as the server words it", async () => {
    const source = readFileSync(
      join(import.meta.dirname, "../../backend/src/ontheclock/api/lineup.py"),
      "utf8",
    );
    const note = /^AVERAGED_NOTE = "(.+)"$/m.exec(source)?.[1] ?? "";
    app(ok({ ...LINEUP, notes: [note, "Check the weather."] }));
    const said = await screen.findByText(note);
    expect(said.closest("details")).not.toBeNull();
    expect(screen.getByText("Check the weather.").closest("details")).toBeNull();
  });

  it("asks once more for the rain forecast, as the Lineup tab does", async () => {
    let calls = 0;
    const fetch: LeagueFetch = (url) => {
      if (url.includes("/lineup")) {
        calls += 1;
        const body = calls === 1 ? { ...LINEUP, changes: [], rainPending: true } : LINEUP;
        return Promise.resolve({ status: 200, json: () => Promise.resolve(body) });
      }
      return Promise.resolve({ status: 200, json: () => Promise.resolve(ADVICE) });
    };
    app(fetch);
    await screen.findByRole("heading", { name: "Do now, week 16" });
    await waitFor(() => expect(calls).toBe(2), { timeout: 6000 });
    // The second answer replaces the first: its lineup change is now listed.
    await waitFor(() => expect(rows().some((r) => r.startsWith("Start Good One"))).toBe(true));
  }, 10000);

  it("shows no pickups for a knocked-out team or a league that is over", async () => {
    const guillotine = {
      finalWeek: 16,
      outWeek: null,
      over: false,
      teams: [],
      teamsOut: 3,
      out: [],
      usesFaab: false,
      weeksLeft: 1,
      youAreOut: true,
    };
    app(ok(LINEUP, { ...ADVICE, guillotine }));
    await screen.findByRole("heading", { name: "Your team is out" });
    expect(rows()).toHaveLength(0);
    cleanup();
    app(ok(LINEUP, { ...ADVICE, guillotine: { ...guillotine, youAreOut: false, over: true } }));
    await screen.findByText("This league is over, so there are no more moves to make.");
    cleanup();
    const back = { player: wp("Iris Reserve"), drop: null, toIr: null, noRoom: false };
    app(ok(LINEUP, { ...ADVICE, irReturns: [back], guillotine }));
    await screen.findByRole("heading", { name: "Your team is out" });
    expect(document.body.textContent).not.toContain("out of IR");
    cleanup();
    app(ok(LINEUP, { ...ADVICE, guillotine: { ...guillotine, youAreOut: false, over: true } }));
    await screen.findByText("This league is over, so there are no more moves to make.");
    expect(rows().some((r) => r.startsWith("Add"))).toBe(false);
    expect(screen.queryByText("Nothing to do right now.")).toBeNull();
  });
});

describe("the This week tab when a part cannot be read", () => {
  it("says a league not ready is not ready, not an empty list", async () => {
    app(fake({ lineup: { status: 409 }, waivers: { status: 409 } }));
    await screen.findByText(/isn't ready yet/);
    expect(screen.queryByText("Nothing to do right now.")).toBeNull();
  });

  it("says an old ESPN read is old, with a way to look again", async () => {
    app(fake({ lineup: { status: 409 }, waivers: { status: 409 } }), "espn");
    await screen.findByRole("heading", { name: "A new week has started" });
    expect(screen.getByRole("button", { name: "Look again" })).toBeTruthy();
    expect(screen.queryByText("Nothing to do right now.")).toBeNull();
  });

  it("asks for the key once when either part needs it", async () => {
    app(fake({ lineup: { status: 401 }, waivers: { status: 401 } }));
    await screen.findByLabelText("Access key");
    expect(screen.getAllByLabelText("Access key")).toHaveLength(1);
  });

  it("asks for a league first when none is chosen", () => {
    const store = new Store();
    store.setItem("ontheclock.dashboard.v1", JSON.stringify({ token: TOKEN }));
    render(<LeagueApp serverUrl="https://x.test" storage={store} fetch={ok()} now={() => NOW} />);
    expect(screen.getByLabelText("Your Sleeper username")).toBeTruthy();
  });
});

describe("the deadline on a row", () => {
  const deadlines = (): string[] => {
    cleanup();
    return lineupJobs(LINEUP).map(
      (job) => render(<MoveRow move={job} />).container.textContent ?? "",
    );
  };
  it("names its date when the kickoff is more than 6 days off, and not before", () => {
    try {
      vi.useFakeTimers();
      vi.setSystemTime(Date.parse(KICKOFF) - 8 * 86_400_000);
      expect(deadlines()).toContainEqual(
        expect.stringMatching(/Before \w{3}, \w{3} \d{1,2}, \d{1,2}:\d{2} [AP]M$/),
      );
      vi.setSystemTime(Date.parse(KICKOFF) - 3 * 86_400_000);
      expect(deadlines()).toContainEqual(
        expect.stringMatching(/Before \w{3} \d{1,2}:\d{2} [AP]M$/),
      );
    } finally {
      vi.useRealTimers();
    }
  });
});

describe("every row is on the tab it came from, with the same points", () => {
  it("finds each lineup row's players and points on the Lineup tab", () => {
    const { container } = render(
      <LineupView lineup={LINEUP} now={NOW} onRefresh={() => undefined} />,
    );
    for (const job of lineupJobs(LINEUP)) {
      expect(job.points).not.toBeNull();
      expect(container.textContent).toContain(job.points?.replace("+", "+") as string);
    }
    expect(container.textContent).toContain("Fresh Back");
    expect(container.textContent).toContain("Good One");
  });

  it("finds each pickup and its points on the Waivers tab", () => {
    const { container } = render(
      <AdviceView advice={ADVICE} now={NOW} onRefresh={() => undefined} />,
    );
    for (const job of pickupJobs(ADVICE, LINEUP).pickups) {
      expect(container.textContent).toContain(job.points as string);
    }
    expect(container.textContent).toContain("Cal Pickup");
    expect(container.textContent).toContain("Def A");
    // Defense: the same number the Waivers tab shows, and who it replaces.
    expect(container.textContent).toContain("+2.7 pts");
  });
});

describe("the This week tab before and after the season's work", () => {
  it("draws the shapes of the page while nothing has arrived, with the sentence", async () => {
    const never = new Promise<void>(() => undefined);
    app(fake({ lineup: { status: 200, wait: never }, waivers: { status: 200, wait: never } }));
    await screen.findByText("Reading your lineup and waiver moves…");
    expect(document.querySelectorAll(".ots-skel")).toHaveLength(1);
    for (const one of document.querySelectorAll(".ots-skel-card > .ots-skel-bar, .ots-skel-row"))
      expect(one.getAttribute("aria-hidden")).toBe("true");
  });

  it("points to the recap once the league's season has ended", async () => {
    const over = { status: 409, body: { detail: `${SEASON_OVER_START} after week 17.` } };
    app(fake({ lineup: over, waivers: over }));
    await screen.findByRole("heading", { name: "This season is over" });
    fireEvent.click(await screen.findByRole("button", { name: "See the season recap" }));
    expect(screen.queryByRole("heading", { name: "This season is over" })).toBeNull();
  });
});

describe("This week and a pickup that only makes sense after another", () => {
  const newQb = move("New QB", "Bench Guy", 6);
  const oldQb = { ...move("Backup RB", "Old QB", 5), after: [wp("New QB")], dropStarts: true };
  const quiet = { ...LINEUP, holes: [], changes: [] };

  it("says what it waits for, on the row", async () => {
    app(ok(quiet, { ...ADVICE, moves: [newQb, oldQb], streams: [] }));
    await waitFor(() => expect(rows()).toHaveLength(2));
    expect(rows()[0]).not.toContain("Only after");
    expect(rows()[1]).toContain("Only after you get New QB: until then you need Old QB.");
  });

  it("never lists it without the pickup it waits for", async () => {
    app(ok(quiet, { ...ADVICE, moves: [oldQb], streams: [] }));
    await screen.findByText("See Waivers for one more pickup.");
    expect(rows()).toHaveLength(0);
  });

  it("leaves it out when the pickup it waits for is left out", () => {
    // New QB would drop a player the lineup change starts, so it is left out, and so is its follower.
    const starts = { ...newQb, drop: wp(LINEUP.changes[0]?.start?.playerId ?? "x") };
    const picked = pickupJobs({ ...ADVICE, moves: [starts, oldQb], streams: [] }, LINEUP);
    expect(picked.pickups).toHaveLength(0);
    expect(picked.leftOut).toBe(2);
  });

  it("lists it only below the pickup it waits for", () => {
    const picked = pickupJobs({ ...ADVICE, moves: [oldQb, newQb], streams: [] }, quiet);
    expect(picked.pickups.map((p) => p.key)).toEqual(["add-New QB"]);
    expect(picked.leftOut).toBe(1);
  });
});

describe("This week when the phone wakes", () => {
  const visibility = (state: "visible" | "hidden"): void => {
    Object.defineProperty(document, "visibilityState", { configurable: true, get: () => state });
    document.dispatchEvent(new Event("visibilitychange"));
  };
  afterEach(() => visibility("visible"));

  it("reads both answers again after a long sleep, and shows what changed", async () => {
    let clock = NOW;
    let lineup: LineupOut = LINEUP;
    const calls = { lineup: 0, waivers: 0 };
    const base = ok();
    const fetch: LeagueFetch = (url, init) => {
      if (url.includes("/lineup")) calls.lineup += 1;
      else if (url.includes("/waivers")) calls.waivers += 1;
      return url.includes("/lineup")
        ? Promise.resolve({ status: 200, json: () => Promise.resolve(lineup) })
        : base(url, init);
    };
    app(fetch, "sleeper", () => clock);
    await waitFor(() => expect(rows().some((r) => r.includes("Fresh Back"))).toBe(true));
    expect(calls).toEqual({ lineup: 1, waivers: 1 });
    visibility("hidden");
    clock += 10 * 60_000;
    lineup = { ...LINEUP, holes: [], changes: [] };
    visibility("visible");
    await waitFor(() => expect(rows().some((r) => r.includes("Fresh Back"))).toBe(false));
    expect(calls.lineup).toBe(2);
    expect(calls.waivers).toBe(2);
  });

  it("does not read again for a wake soon after the last read", async () => {
    const calls = { n: 0 };
    const base = ok();
    const fetch: LeagueFetch = (url, init) => {
      calls.n += 1;
      return base(url, init);
    };
    app(fetch, "sleeper");
    await waitFor(() => expect(rows().length).toBeGreaterThan(0));
    const before = calls.n;
    visibility("hidden");
    visibility("visible");
    await Promise.resolve();
    expect(calls.n).toBe(before);
  });

  it("says it is checking once, not once for each answer", async () => {
    let clock = NOW;
    let release: () => void = () => undefined;
    let hold: Promise<void> | null = null;
    const base = ok();
    const fetch: LeagueFetch = async (url, init) => {
      if (hold !== null) await hold;
      return base(url, init);
    };
    app(fetch, "sleeper", () => clock);
    await waitFor(() => expect(rows().length).toBeGreaterThan(2));
    hold = new Promise<void>((resolve) => (release = resolve));
    clock += 10 * 60_000;
    visibility("hidden");
    visibility("visible");
    await waitFor(() => expect(screen.getAllByText(/Checking for newer news/)).toHaveLength(1));
    expect(screen.getByText(/Checking for newer news\. This is from/)).toBeTruthy();
    release();
    await waitFor(() => expect(screen.queryByText(/Checking for newer news/)).toBeNull());
  });

  it("says so when a newer read fails, and keeps what was shown", async () => {
    let clock = NOW;
    let fail = false;
    let holdNext: Promise<void> | null = null;
    const base = ok();
    const fetch: LeagueFetch = async (url, init) => {
      if (holdNext !== null) await holdNext;
      return fail && url.includes("/lineup")
        ? Promise.reject(new Error("offline"))
        : base(url, init);
    };
    app(fetch, "sleeper", () => clock);
    await waitFor(() => expect(rows().length).toBeGreaterThan(2));
    const shown = rows();
    fail = true;
    clock += 10 * 60_000;
    visibility("hidden");
    visibility("visible");
    await screen.findByText(/Couldn't get a newer lineup/);
    expect(rows()).toEqual(shown);
    // Trying again: the failure notice gives way to the checking line while that read runs.
    let release: () => void = () => undefined;
    const hold = new Promise<void>((resolve) => (release = resolve));
    fail = false;
    holdNext = hold;
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await screen.findByText(/Checking for newer news/);
    expect(screen.queryByText(/Couldn't get a newer lineup/)).toBeNull();
    release();
  });
});

describe.each([
  ["sleeper", "Sleeper", `https://sleeper.com/leagues/${LEAGUE}/team`],
  ["espn", "ESPN", `https://fantasy.espn.com/football/team?leagueId=${ESPN_LEAGUE}`],
] as const)("the link to where the change is made, on %s", (platform, site, href) => {
  const link = (name: string) => screen.queryByRole("link", { name });
  const setIt = () => screen.queryByRole("button", { name: `Set it on ${site}` });
  /** The tab's button lists the moves first (issue #2003); the link is in that sheet. */
  const throughSheet = async (): Promise<string | null | undefined> => {
    expect(link(`Open ${site}`)).toBeNull();
    fireEvent.click(setIt() as HTMLElement);
    return (await screen.findByRole("link", { name: `Open ${site}` })).getAttribute("href");
  };
  const quiet = { ...LINEUP, holes: [], changes: [] };
  const nothing = { ...ADVICE, moves: [], streams: [] };

  it("ends the This week list, opens in a new tab and says where it goes", async () => {
    app(ok(), platform);
    await waitFor(() => expect(rows().length).toBeGreaterThan(2));
    const a = link(`Open ${site}`);
    expect(a?.getAttribute("href")).toBe(href);
    expect(a?.getAttribute("target")).toBe("_blank");
    expect(a?.getAttribute("rel")).toBe("noopener noreferrer");
    expect(a?.getAttribute("data-kind")).toBe("primary");
    expect(document.querySelectorAll('a.ot-btn[data-kind="primary"]')).toHaveLength(1);
    const list = [...document.querySelectorAll(".otl-jobs")].at(-1);
    expect(list?.compareDocumentPosition(a as Node)).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
  });

  it("is not shown on This week when there is nothing to do", async () => {
    app(ok(quiet, nothing), platform);
    await screen.findByText("Nothing to do right now.");
    expect(link(`Open ${site}`)).toBeNull();
  });

  it("is shown on the Lineup tab with changes to make, and not without", async () => {
    app(ok(), platform);
    await screen.findByRole("heading", { name: "Do now, week 16" });
    await openTab("Lineup");
    await screen.findByRole("heading", { name: "Changes to make" });
    expect(await throughSheet()).toBe(href);
    cleanup();
    app(ok(quiet, nothing), platform);
    await screen.findByRole("heading", { name: "Do now, week 16" });
    await openTab("Lineup");
    await screen.findByText(/already has the most projected points|Your lineup is fine/);
    expect(link(`Open ${site}`)).toBeNull();
    expect(setIt()).toBeNull();
  });

  it("is shown on the Waivers tab under the moves, and not without any", async () => {
    app(ok(), platform);
    await screen.findByRole("heading", { name: "Do now, week 16" });
    await openTab("Waivers");
    await screen.findByRole("heading", { name: /waiver moves/ });
    expect(await throughSheet()).toBe(href);
    cleanup();
    app(ok(LINEUP, nothing), platform);
    await screen.findByRole("heading", { name: "Do now, week 16" });
    await openTab("Waivers");
    await screen.findByRole("heading", { name: /waiver moves/ });
    expect(link(`Open ${site}`)).toBeNull();
    expect(setIt()).toBeNull();
  });
});

describe("how points look on This week", () => {
  it("makes a gain green and leaves a plain projection in the text color", async () => {
    app(ok(), "sleeper");
    await waitFor(() => expect(rows().length).toBeGreaterThan(2));
    const points = [...document.querySelectorAll(".otl-job-pts")];
    expect(points.length).toBeGreaterThan(0);
    for (const el of points) {
      const text = el.textContent ?? "";
      expect(el.classList.contains("ot-up")).toBe(text.startsWith("+"));
    }
  });
});

describe("the player who can't stay in his spot (issues #1196 and #1385)", () => {
  const first = (player: { name: string; injury?: string } | null, reason: string) =>
    lineupJobs({
      ...LINEUP,
      changes: [],
      holes: [{ slot: "QB", player, reason, fix: null }] as unknown as LineupOut["holes"],
    })[0]?.first;
  it("is named by his spot, and his tag or a few words say why", () => {
    expect(first(null, "empty")?.text).toBe("Fill QB: the spot is empty");
    for (const injury of ["Out", "IR", "PUP", "Sus", "Doubtful"]) {
      expect(first({ name: "Ann", injury }, injury)).toMatchObject({
        text: "Fix QB: Ann",
        note: null,
      });
    }
    expect(first({ name: "Cy" }, "no game or no points projected")).toMatchObject({
      text: "Fix QB: Cy",
      note: "no points projected",
    });
  });
});

describe("Your starters on a phone", () => {
  beforeEach(() => {
    vi.stubGlobal("matchMedia", () => ({
      matches: false,
      addEventListener: () => undefined,
      removeEventListener: () => undefined,
    }));
  });
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("waits for the first kickoff while there are moves to make", async () => {
    app(ok());
    await screen.findByText(/Start Fresh Back/);
    expect(screen.queryByText("Your starters")).toBeNull();
    cleanup();
    app(ok({ ...LINEUP, holes: [], changes: [] }));
    await screen.findByText("Your starters");
  });
});

describe("This week on a computer: the pickups beside the lineup moves (issue #1629)", () => {
  beforeEach(() => {
    vi.stubGlobal("matchMedia", (query: string) => ({
      matches: /^\(min-width: (900|1200)px\)$/.test(query),
      addEventListener: () => undefined,
      removeEventListener: () => undefined,
    }));
  });
  afterEach(() => {
    vi.unstubAllGlobals();
  });
  const headings = (): (string | null)[] =>
    [...document.querySelectorAll(".otl-weekpage h2")].map((one) => one.textContent).slice(-3);
  const listed = (card: string): number =>
    document.querySelectorAll(`[aria-labelledby="${card}"] .otl-job`).length;

  it("reads lineup, pickups, starters, with the count and the button once, by the lineup", async () => {
    app(ok());
    await screen.findByText("Your starters");
    expect(headings()).toEqual(["Do now, week 16", "Pickups", "Your starters"]);
    expect(listed("otl-week-title")).toBe(2);
    expect(listed("otl-pickups-title")).toBeGreaterThan(0);
    expect(screen.getAllByRole("link", { name: "Open Sleeper" })).toHaveLength(1);
    const main = document.querySelector(".otl-weekmain");
    expect(main?.textContent).toMatch(/\d changes to make, pickups included/);
  });

  it("says who must leave injured reserve with the pickups, so the lineup moves stay put", async () => {
    const [move] = ADVICE.moves;
    if (move === undefined) throw new Error("no pickup to copy");
    const back = { player: move.add, drop: null, toIr: null, noRoom: false };
    app(ok(LINEUP, { ...ADVICE, moves: [], streams: [], irReturns: [back] }));
    await screen.findByText("Your starters");
    expect(listed("otl-week-title")).toBe(2);
    expect(listed("otl-pickups-title")).toBe(1);
    expect(screen.getByText(/out of IR/).closest("section")?.textContent).toMatch(/^Pickups/);
    expect(document.querySelector(".otl-weekmain")?.textContent).not.toMatch(/pickups included/);
  });

  it("keeps the pickups' place while they are on their way, and the starters wait", async () => {
    const wait = new Promise<void>(() => undefined);
    app(
      fake({ lineup: { status: 200, body: LINEUP }, waivers: { status: 200, body: ADVICE, wait } }),
    );
    await screen.findByText("Pickups");
    expect(screen.getByText("Reading your waiver moves…")).toBeTruthy();
    expect(document.querySelector(".otl-weekside .ots-skel")).toBeNull();
    expect(screen.queryByText("Your starters")).toBeNull();
  });

  it("is one list with only one kind of move", async () => {
    app(ok({ ...LINEUP, holes: [], changes: [] }));
    await screen.findByText("Your starters");
    expect(headings()).not.toContain("Pickups");
    cleanup();
    app(ok(LINEUP, { ...ADVICE, moves: [], streams: [] }));
    await screen.findByText("Your starters");
    expect(headings()).not.toContain("Pickups");
  });
});

describe("waiver moves that are in before the lineup", () => {
  const ok = (advice: object): Loaded => ({ kind: "ok", advice }) as Loaded;

  it("wait for it, unless they say the team is out or are no moves at all", () => {
    expect(waitsForLineup(ok(ADVICE))).toBe(true);
    expect(waitsForLineup(ok({ ...ADVICE, addsOff: true }))).toBe(true);
    // A league that is over shows its week as any other.
    const out = { youAreOut: true, over: false, outWeek: 9 };
    expect(waitsForLineup(ok({ ...ADVICE, guillotine: out }))).toBe(false);
    expect(waitsForLineup(ok({ ...ADVICE, guillotine: { ...out, over: true } }))).toBe(true);
    expect(waitsForLineup(ok({ ...ADVICE, guillotine: { ...out, youAreOut: false } }))).toBe(true);
    for (const kind of ["needs-key", "stale", "problem"])
      expect(waitsForLineup({ kind, message: "x" } as unknown as Loaded)).toBe(false);
  });
});

describe("an alert that reached no phone", () => {
  const line = () => document.querySelector(".otl-missed");

  it.each([["sleeper"], ["espn"]] as const)(
    "is said above the %s jobs on the day it was sent",
    async (platform) => {
      app(ok({ ...LINEUP, missedAlertAt: NOW / 1000 - 60 }), platform);
      await screen.findByRole("heading", { name: "Do now, week 16" });
      expect(line()?.textContent).toBe("An alert didn't reach your phone. Read it.");
      expect(line()?.querySelector("a")?.getAttribute("href")).toBe("/app/account/#alert-messages");
    },
  );

  it.each([
    ["none was missed", undefined],
    ["it was two days ago", NOW / 1000 - 2 * 86400],
  ])("says nothing when %s", async (_why, missedAlertAt) => {
    app(ok(missedAlertAt === undefined ? LINEUP : { ...LINEUP, missedAlertAt }));
    await screen.findByRole("heading", { name: "Do now, week 16" });
    expect(line()).toBeNull();
  });
});

describe("the number on the app's icon (issue #2041)", () => {
  afterEach(() => Reflect.deleteProperty(navigator, "setAppBadge"));

  const badge = () => {
    const set = vi.fn((_n: number) => Promise.resolve());
    Object.defineProperty(navigator, "setAppBadge", { value: set, configurable: true });
    return set;
  };
  const claims: WaiverAdvice = {
    ...ADVICE,
    moves: [
      { ...move("Claim Me", "Drop Me", 3), addable: "claim", claimRuns: "2026-12-30T09:00:00Z" },
    ],
    irReturns: [{ player: wp("Back Again"), drop: null, toIr: null, noRoom: true }],
  };

  it.each([
    ["holes, lineup changes, pickups and a defense", ADVICE],
    ["a claim and a player to take out of IR", claims],
  ])("is the number of jobs listed: %s", async (_what, advice) => {
    const set = badge();
    app(ok(LINEUP, advice));
    await screen.findByRole("heading", { name: "Do now, week 16" });
    await waitFor(() => expect(rows().length).toBeGreaterThan(2));
    await waitFor(() => expect(set).toHaveBeenLastCalledWith(rows().length));
  });
});
