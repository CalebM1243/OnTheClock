/** One empty spot is one job (#1528): the hole and its pickup share a row on This week. */
import { describe, expect, it } from "vitest";

import type { LineupHoleOut, LineupOut, WaiverAdvice, WaiverMove } from "../src/core/api.gen";
import type { LoadedLineup } from "../src/league/lineup-load";
import type { Loaded } from "../src/league/load";
import { lineupJobs, pickupJobs, workOut, type Job } from "../src/league/this-week";

const player = (name: string, position: string) => ({
  playerId: name,
  name,
  position,
  team: "TB",
  injury: null,
  perGame: 18,
  updatedAt: null,
  statusChanged: false,
  averaged: false,
  counted: null,
  projected: 18,
});

function pickup(name: string, position: string, extra: Partial<WaiverMove> = {}): WaiverMove {
  return {
    add: player(name, position),
    drop: player(`Bench for ${name}`, "WR"),
    after: [],
    dropStarts: false,
    bid: null,
    overLimit: null,
    weeksLeft: null,
    gain: 20,
    toIr: null,
    fromNextWeek: false,
    addable: "now",
    ...extra,
  };
}

const hole = (slot: string, fix: LineupHoleOut["fix"] = null): LineupHoleOut => ({
  slot,
  player: null,
  reason: "empty",
  fix,
});

const seat = (name: string, position: string) => ({
  playerId: name,
  name,
  position,
  team: "KC",
  injury: null,
  projected: 12,
  low: 5,
  high: 20,
  counted: null,
  locked: false,
  rain: false,
  kickoff: "2026-12-27T18:00:00Z",
});

function lineup(holes: LineupHoleOut[], extra: Partial<LineupOut> = {}): LineupOut {
  return {
    week: 16,
    team: "Little Lambs",
    opponent: "Rams",
    noOdds: null,
    notes: [],
    startersKnown: true,
    fine: false,
    oddsSet: 0.4,
    oddsBest: 0.5,
    oddsIfTheyFix: null,
    pointsSet: 90,
    pointsBest: 95,
    weeklySource: "sleeper",
    opponentPoints: 100,
    holes,
    changes: [
      {
        start: seat("Good One", "RB"),
        sit: seat("Poor One", "RB"),
        pointsChange: 3,
        oddsChange: 0.01,
        moves: [],
      },
    ],
    upside: null,
    closeCalls: [],
    best: [{ slot: "RB", player: seat("Good One", "RB") }],
    projectionsAt: "2026-12-27T12:00:00Z",
    rainPending: false,
    ...extra,
  };
}

function advice(moves: WaiverMove[], extra: Partial<WaiverAdvice> = {}): WaiverAdvice {
  return {
    played: [],
    lookAgain: null,
    guillotine: null,
    season: 2026,
    week: 16,
    budgetLeft: null,
    projectionsAt: "2026-12-27T12:00:00Z",
    starters: [],
    roster: [],
    moves,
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
    ...extra,
  };
}

const ok = {
  lineup: (value: LineupOut): LoadedLineup => ({ kind: "ok", lineup: value }),
  advice: (value: WaiverAdvice): Loaded => ({ kind: "ok", advice: value }),
};
const title = (job: Job): string => job.first.text;

/** The rows, after checking what holds in every case: the same moves as before the two were
 * joined, none twice, and a count that is the number of rows that can be done. */
function show(mine: LineupOut, theirs: WaiverAdvice) {
  const work = workOut(ok.lineup(mine), ok.advice(theirs));
  const pickups = work.picked?.pickups ?? [];
  const shown = [...work.jobs, ...pickups];
  const before = [...lineupJobs(mine, theirs), ...pickupJobs(theirs, mine).pickups];
  const adds = (rows: readonly Job[]) =>
    rows.filter((row) => row.from === "waivers").map((row) => [row.key, row.points, row.tags]);
  expect([...adds(shown)].sort()).toEqual([...adds(before)].sort());
  const stuck = shown.filter((row) => row.from === "lineup" && row.points === null);
  const later = shown.filter((row) => row.later === true);
  expect(work.todo).toBe(shown.length - stuck.length - later.length);
  expect(work.count).toBe(shown.length);
  return { lineup: work.jobs.map(title), pickups: pickups.map(title), work };
}

describe("a spot nobody on the bench can fill", () => {
  it("is one row with the free pickup for it, in the spot's place", () => {
    const {
      lineup: rows,
      pickups,
      work,
    } = show(lineup([hole("QB")]), advice([pickup("Wide Out", "WR"), pickup("Quinn Back", "QB")]));
    expect(rows).toEqual(["Add Quinn Back", "Start Good One"]);
    expect(pickups).toEqual(["Add Wide Out"]);
    expect(work.jobs[0]?.notes[0]).toBe("Fills your QB spot. Start him after you add him.");
    expect(work.jobs[0]?.points).toBe("+20.0 pts");
    expect(work.jobs[0]?.from).toBe("waivers");
    expect(work.adds).toBe(true);
  });

  it("waits for a claim, and keeps the bid", () => {
    const { work } = show(
      lineup([hole("SUPER_FLEX")]),
      advice([pickup("Quinn Back", "QB", { addable: "claim", bid: 7 })]),
    );
    expect(work.jobs[0]?.notes[0]).toBe("Fills your SUPER FLEX spot once the claim goes through.");
    expect(work.jobs[0]?.tags.map((tag) => tag.short)).toContain("Bid $7");
  });

  it("gets a pickup of its own when there are two, and one covers one spot only", () => {
    const two = show(
      lineup([hole("QB"), hole("K")]),
      advice([pickup("Kick Er", "K"), pickup("Quinn Back", "QB")]),
    );
    expect(two.lineup).toEqual(["Add Quinn Back", "Add Kick Er", "Start Good One"]);
    expect(two.pickups).toEqual([]);
    const one = show(lineup([hole("RB"), hole("FLEX")]), advice([pickup("Run Back", "RB")]));
    expect(one.lineup).toEqual(["Add Run Back", "Fill FLEX: the spot is empty", "Start Good One"]);
  });

  it("stays a row when the pickup is past the third, left out, or there is none", () => {
    const others = ["A", "B", "C"].map((name) => pickup(name, "WR"));
    const past = show(lineup([hole("QB")]), advice([...others, pickup("Quinn Back", "QB")]));
    expect(past.lineup[0]).toBe("Fill QB: the spot is empty");
    expect(past.pickups).toHaveLength(3);
    expect(past.work.picked?.more).toBe(1);
    const drops = { ...pickup("Quinn Back", "QB"), drop: player("Good One", "RB") };
    const left = show(lineup([hole("QB")]), advice([drops]));
    expect(left.lineup[0]).toBe("Fill QB: the spot is empty");
    expect(left.work.picked?.leftOut).toBe(1);
    const none = show(lineup([hole("QB")]), advice([]));
    expect(none.lineup[0]).toBe("Fill QB: the spot is empty");
    expect(none.work.adds).toBe(false);
  });

  it("is not covered by a pickup for next week, or by one that can't be added today", () => {
    const next = pickup("Quinn Back", "QB", { fromNextWeek: true });
    const locked = pickup("Quinn Back", "QB", { addable: "no" });
    for (const move of [next, locked]) {
      const { lineup: rows, pickups } = show(lineup([hole("QB")]), advice([move]));
      expect(rows[0]).toBe("Fill QB: the spot is empty");
      expect(pickups).toHaveLength(1);
    }
  });

  it("never puts a pickup above the one it waits for", () => {
    const first = pickup("Wide Out", "WR");
    const second = pickup("Quinn Back", "QB", { after: [first.add] });
    const { lineup: rows, pickups } = show(lineup([hole("QB")]), advice([first, second]));
    expect(rows[0]).toBe("Fill QB: the spot is empty");
    expect(pickups).toEqual(["Add Wide Out", "Add Quinn Back"]);
  });

  it("stays a row while the waiver answer is missing", () => {
    const work = workOut(ok.lineup(lineup([hole("QB")])), null);
    expect(work.jobs.map(title)).toEqual(["Fill QB: the spot is empty", "Start Good One"]);
    expect(work.todo).toBe(1);
  });

  it("is one row in a guillotine league too, and none once a team is out", () => {
    const chop = { youAreOut: false, over: false } as WaiverAdvice["guillotine"];
    const mine = lineup([hole("QB")]);
    const moves = [pickup("Quinn Back", "QB")];
    expect(show(mine, advice(moves, { guillotine: chop })).lineup[0]).toBe("Add Quinn Back");
    const out = { youAreOut: true, over: false } as WaiverAdvice["guillotine"];
    expect(show(mine, advice(moves, { guillotine: out })).lineup[0]).toBe(
      "Fill QB: the spot is empty",
    );
  });
});
