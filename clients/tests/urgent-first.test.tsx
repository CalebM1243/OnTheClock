/**
 * The job that is due first comes first, on This week and on "Your leagues" (issue #1713):
 * when each kind of job is due, ties, games that have begun, and the order that follows.
 */
import { describe, expect, it } from "vitest";

import type {
  LineupOut,
  LineupPlayerOut,
  LineupSwapOut,
  WaiverAdvice,
  WaiverMove,
  WaiverPlayer,
} from "../src/core/api.gen";
import { inOrder, jobsOf, type LeagueWeek, type MyLeague } from "../src/league/all-leagues";
import { dueFirst, dueOf, lineupFirst, workOut, type Job } from "../src/league/this-week";

const NOW = Date.parse("2026-12-22T01:00:00Z"); // Monday evening in Chicago
const THURSDAY = "2026-12-25T01:15:00Z";
const SUNDAY = "2026-12-27T18:00:00Z";
const PLAYED = "2026-12-21T18:00:00Z";

const lp = (name: string, kickoff: string | null, team = "KC"): LineupPlayerOut => ({
  playerId: name,
  name,
  position: "RB",
  team,
  injury: null,
  projected: 10,
  low: 3,
  high: 18,
  locked: false,
  rain: false,
  counted: null,
  ...(kickoff === null ? {} : { kickoff }),
});

const swap = (start: string, kickoff: string | null): LineupSwapOut => ({
  start: lp(start, kickoff),
  sit: lp(`${start} sits`, kickoff),
  pointsChange: 3,
  oddsChange: null,
  moves: [],
});

const lineup = (more: Partial<LineupOut> = {}): LineupOut => ({
  week: 16,
  team: "Lambs",
  opponent: "Rams",
  noOdds: null,
  notes: [],
  startersKnown: true,
  fine: false,
  oddsSet: 0.5,
  oddsBest: 0.6,
  oddsIfTheyFix: null,
  pointsSet: 90,
  pointsBest: 100,
  weeklySource: "sleeper",
  opponentPoints: 99,
  holes: [],
  changes: [],
  upside: null,
  closeCalls: [],
  best: [{ slot: "RB", player: lp("Anyone", SUNDAY, "BUF") }],
  projectionsAt: null,
  rainPending: false,
  ...more,
});

const wp = (name: string, team = "BUF"): WaiverPlayer => ({
  playerId: name,
  name,
  position: "WR",
  team,
  injury: null,
  perGame: 10,
  updatedAt: null,
  statusChanged: false,
  averaged: false,
  counted: null,
  projected: 11,
});

const move = (name: string, more: Partial<WaiverMove> = {}): WaiverMove => ({
  add: wp(name),
  drop: wp(`${name} out`),
  after: [],
  dropStarts: false,
  bid: null,
  overLimit: null,
  weeksLeft: null,
  gain: 9,
  toIr: null,
  fromNextWeek: false,
  addable: "now",
  ...more,
});

const claim = (name: string): WaiverMove => move(name, { addable: "claim" });

const advice = (more: Partial<WaiverAdvice> = {}): WaiverAdvice => ({
  season: 2026,
  week: 16,
  played: [],
  lookAgain: null,
  guillotine: null,
  budgetLeft: null,
  projectionsAt: null,
  starters: [],
  roster: [],
  moves: [],
  streams: [],
  linesAt: null,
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
  ...more,
});

const back = { player: wp("Iris"), drop: null, toIr: null, noRoom: false };

const work = (mine: LineupOut, theirs: WaiverAdvice) =>
  workOut({ kind: "ok", lineup: mine }, { kind: "ok", advice: theirs });

const first = (w: ReturnType<typeof work>) => dueFirst(jobsOf(w), NOW)?.first.text;
const due = (job: Job | undefined) => (job === undefined ? undefined : dueOf(job, NOW));
const at = (time: string) => Date.parse(time);

describe("when each kind of job is due", () => {
  it("is the kickoff for a change and for a spot to fix, filled or not", () => {
    const hole = (fix: LineupSwapOut | null) => ({
      slot: "RB",
      player: lp("Hurt", THURSDAY),
      reason: "Out",
      fix,
    });
    const w = work(
      lineup({ changes: [swap("Change", SUNDAY)], holes: [hole(swap("Fix", SUNDAY)), hole(null)] }),
      advice(),
    );
    expect(w.jobs.map((job) => job.due)).toEqual([at(THURSDAY), at(THURSDAY), at(SUNDAY)]);
  });

  it("is a free player's kickoff, only when his points are for this week and it is known", () => {
    const moves = [move("Now"), move("Later", { fromNextWeek: true }), move("Unknown")];
    const unknown = { ...(moves[2] as WaiverMove), add: wp("Unknown", "SEA") };
    const w = work(lineup(), advice({ moves: [moves[0]!, moves[1]!, unknown] }));
    expect(w.picked?.pickups.map(due)).toEqual([at(SUNDAY), Infinity, Infinity]);
  });

  it("is the first pickup an IR move holds up, else nothing", () => {
    const held = work(lineup(), advice({ irReturns: [back], moves: [move("Now"), claim("C")] }));
    expect(due(held.ir[0])).toBe(at(SUNDAY));
    expect(due(work(lineup(), advice({ irReturns: [back] })).ir[0])).toBe(Infinity);
  });

  it("is the earlier of the two for a change and a pickup in one row, none for a claim", () => {
    const hole = { slot: "WR", player: lp("Hurt", THURSDAY), reason: "Out", fix: null };
    const joined = (how: WaiverMove) =>
      work(lineup({ holes: [hole] }), advice({ moves: [how] })).jobs[0];
    expect(due(joined(move("Now")))).toBe(at(THURSDAY));
    expect(due(joined(claim("C")))).toBe(Infinity);
  });

  it("is nothing for a claim", () => {
    const w = work(lineup(), advice({ moves: [claim("A")] }));
    expect(w.picked?.pickups.map(due)).toEqual([Infinity]);
  });

  it("is not first once the game has begun", () => {
    const w = work(lineup({ changes: [swap("Gone", PLAYED), swap("Next", SUNDAY)] }), advice());
    expect(first(w)).toBe("Start Next");
    expect(due(w.jobs[0])).toBe(Infinity);
  });
});

describe("the job due first", () => {
  it("keeps the listed order between ties and jobs without a time", () => {
    const tied = work(lineup({ changes: [swap("A", SUNDAY), swap("B", SUNDAY)] }), advice());
    expect(first(tied)).toBe("Start A");
    const none = work(lineup(), advice({ moves: [claim("B"), claim("C")] }));
    expect(first(none)).toBe("Claim B");
  });

  it("is the lineup change for a starter out tonight, above the IR move", () => {
    const w = work(lineup({ changes: [swap("Sub", THURSDAY)] }), advice({ irReturns: [back] }));
    expect(first(w)).toBe("Start Sub");
    expect(lineupFirst(w.ir, w.jobs, NOW)).toBe(true);
  });
});

describe("the order of the leagues", () => {
  const league = (name: string): MyLeague => ({
    platform: "sleeper",
    leagueId: name,
    name,
    teams: 12,
    username: "me",
    undrafted: false,
    draftAt: null,
    over: false,
    readAt: null,
  });
  const week = (mine: LineupOut, theirs: WaiverAdvice): LeagueWeek => ({
    kind: "ok",
    work: work(mine, theirs),
    missing: null,
  });
  const weeks: Record<string, LeagueWeek> = {
    sunday: week(lineup({ changes: [swap("S", SUNDAY)] }), advice()),
    unknown: week(lineup(), advice({ moves: [claim("U")] })),
    thursday: week(lineup({ changes: [swap("T", THURSDAY)] }), advice()),
  };

  it("puts the job due first on top, and a claim, with no time, behind the timed ones", () => {
    const order = inOrder(Object.keys(weeks).map(league), (l) => weeks[l.name] ?? null, NOW);
    expect(order.map((l) => l.name)).toEqual(["thursday", "sunday", "unknown"]);
  });
});
