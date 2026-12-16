import { describe, expect, it } from "vitest";

import {
  type HistorySnapshot,
  historySnapshot,
  movesOf,
  parseTransactions,
  rosterUrl,
  teamWeeks,
  transactionsUrl,
} from "../src/core/espn-history";
import {
  LEAGUE_MESSAGE,
  LeagueReader,
  sendSnapshot,
  snapshotMessage,
  type ReaderFetch,
  type SnapshotMessage,
} from "../src/extension/espn-league";

const PAGE = { leagueId: "1111", season: 2026 };

function entry(playerId: number, slot: number, period: number, points: number) {
  return {
    playerId,
    lineupSlotId: slot,
    playerPoolEntry: {
      player: {
        fullName: `Player ${playerId}`,
        defaultPositionId: 2,
        stats: [
          {
            seasonId: 2026,
            scoringPeriodId: period,
            statSourceId: 0,
            statSplitTypeId: 1,
            appliedTotal: points,
          },
          {
            seasonId: 2026,
            scoringPeriodId: period,
            statSourceId: 1,
            statSplitTypeId: 1,
            appliedTotal: 99,
          },
          {
            seasonId: 2025,
            scoringPeriodId: period,
            statSourceId: 0,
            statSplitTypeId: 1,
            appliedTotal: 98,
          },
        ],
      },
    },
  };
}

function rosters(period: number, a: number[], b: number[]) {
  const team = (id: number, ids: number[]) => ({
    id,
    roster: {
      entries: ids.map((p, i) => entry(p, i === 0 ? 2 : i === 1 ? 20 : 21, period, p / 10)),
    },
  });
  return { teams: [team(1, a), team(2, b)] };
}

const known = () => new Map<number, { id: number; fullName: string; defaultPositionId: number }>();

describe("espn history reading", () => {
  it("builds the urls", () => {
    expect(rosterUrl(PAGE, 3)).toContain("/leagues/1111?view=mRoster&scoringPeriodId=3");
    expect(transactionsUrl(PAGE, 3)).toContain("view=mTransactions2&scoringPeriodId=3");
  });

  it("reads rosters, starters and only the real points of that period", () => {
    const names = known();
    const [first] = teamWeeks(rosters(3, [10, 20, 30], [40]), 2026, 3, names);
    expect(first).toEqual({
      id: 1,
      players: [10, 20, 30],
      starters: [10],
      points: { "10": 1, "20": 2, "30": 3 },
    });
    expect(names.get(10)).toEqual({ id: 10, fullName: "Player 10", defaultPositionId: 2 });
    expect(teamWeeks(null, 2026, 3, names)).toEqual([]);
    expect(teamWeeks({ teams: [{ roster: {} }] }, 2026, 3, names)).toEqual([]);
  });

  it("finds completed waiver and free-agent moves, once each", () => {
    const tx = {
      transactions: [
        {
          id: "a",
          type: "WAIVER",
          status: "EXECUTED",
          teamId: 2,
          scoringPeriodId: 3,
          items: [
            { type: "ADD", fromTeamId: 0, toTeamId: 2, playerId: 5 },
            { type: "DROP", fromTeamId: 2, toTeamId: 0, playerId: 6 },
          ],
        },
        {
          id: "b",
          type: "FREEAGENT",
          status: "EXECUTED",
          teamId: 1,
          scoringPeriodId: 3,
          items: [{ type: "ADD", fromTeamId: 0, toTeamId: 1, playerId: 7 }],
        },
        {
          id: "c",
          type: "WAIVER",
          status: "FAILED_ROSTERLIMIT",
          teamId: 1,
          scoringPeriodId: 3,
          items: [{ type: "ADD", fromTeamId: 0, toTeamId: 1, playerId: 8 }],
        },
        { id: "d", type: "WAIVER", status: "EXECUTED", teamId: 1, scoringPeriodId: 3, items: [] },
        {
          id: "e",
          type: "ROSTER",
          status: "EXECUTED",
          teamId: 1,
          scoringPeriodId: 3,
          items: [{ type: "LINEUP", fromTeamId: 0, toTeamId: 0, playerId: 9 }],
        },
        { type: "WAIVER", status: "EXECUTED" },
      ],
    };
    const parsed = [...parseTransactions(tx), ...parseTransactions(tx)];
    const moves = movesOf(parsed, []);
    expect(moves).toEqual([
      { kind: "waiver", week: 3, sides: [{ team: 2, gets: [5], gives: [6] }] },
      { kind: "free_agent", week: 3, sides: [{ team: 1, gets: [7], gives: [] }] },
    ]);
  });

  it("finds a trade from who moved, only where a trade was accepted", () => {
    const weeks = [
      { week: 2, teams: teamWeeks(rosters(2, [10, 11, 12], [20, 21]), 2026, 2, known()) },
      { week: 3, teams: teamWeeks(rosters(3, [20, 12, 40], [10, 11, 21]), 2026, 3, known()) },
    ];
    const accepted = parseTransactions({
      transactions: [
        {
          id: "t",
          type: "TRADE_ACCEPT",
          status: "EXECUTED",
          teamId: 1,
          scoringPeriodId: 3,
          items: [],
        },
      ],
    });
    const moves = movesOf(accepted, weeks);
    expect(moves).toHaveLength(1);
    const trade = moves[0];
    expect(trade?.kind).toBe("trade");
    const sides = Object.fromEntries((trade?.sides ?? []).map((s) => [s.team, s]));
    expect(sides[1]).toEqual({ team: 1, gets: [20], gives: [10, 11] });
    expect(sides[2]).toEqual({ team: 2, gets: [10, 11], gives: [20] });
    // Without an accepted trade nobody moving is a trade; and a waiver add is not one.
    expect(movesOf([], weeks)).toEqual([]);
    const claim = parseTransactions({
      transactions: [
        {
          id: "t",
          type: "TRADE_ACCEPT",
          status: "EXECUTED",
          teamId: 1,
          scoringPeriodId: 3,
          items: [],
        },
        {
          id: "w",
          type: "WAIVER",
          status: "EXECUTED",
          teamId: 1,
          scoringPeriodId: 3,
          items: [{ type: "ADD", fromTeamId: 0, toTeamId: 1, playerId: 20 }],
        },
      ],
    });
    const trades = movesOf(claim, weeks).filter((m) => m.kind === "trade");
    // Player 20 came by waiver, so team 1 does not "get" him in a trade.
    expect(
      trades.flatMap((m) => m.sides.filter((x) => x.team === 1).flatMap((x) => x.gets)),
    ).toEqual([]);
  });

  it("makes the snapshot, or says why not", () => {
    const names = known();
    const teams = teamWeeks(rosters(1, [10, 11], [20]), 2026, 1, names);
    const league = {
      settings: { rosterSettings: { lineupSlotCounts: { "2": 1, "20": 6, x: 3, "21": 99 } } },
    };
    const made = historySnapshot(2026, league, [{ period: 1, teams }], [], names);
    expect("snapshot" in made && made.snapshot.lineupSlotCounts).toEqual({ "2": 1, "20": 6 });
    expect("snapshot" in made && made.snapshot.players).toHaveLength(3);
    expect(historySnapshot(2026, league, [{ period: 1, teams: [] }], [], names)).toEqual({
      problem: "no week has been played yet",
    });
    expect(historySnapshot(2026, {}, [{ period: 1, teams }], [], names)).toEqual({
      problem: "the league has no lineup",
    });
  });
});

describe("the history in the reader and the worker", () => {
  const LEAGUE = {
    scoringPeriodId: 3,
    seasonId: 2026,
    settings: { rosterSettings: { lineupSlotCounts: { "2": 1 } } },
    teams: [{ id: 1, owners: ["{11111111-1111-4111-8111-111111111111}"], roster: { entries: [] } }],
  };

  function run(history: boolean) {
    const urls: string[] = [];
    const sent: SnapshotMessage[] = [];
    const fetch: ReaderFetch = (url) => {
      urls.push(url);
      const body = url.includes("mRoster&scoringPeriodId")
        ? rosters(Number(url.split("scoringPeriodId=")[1]), [10, 11], [20])
        : url.includes("mTransactions2")
          ? { transactions: [] }
          : LEAGUE;
      return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(body) });
    };
    const reader = new LeagueReader({
      href: () => "https://fantasy.espn.com/football/team?leagueId=1111",
      cookies: () => "SWID={11111111-1111-4111-8111-111111111111}",
      fetch,
      send: (m) => {
        sent.push(m);
        return Promise.resolve("sent");
      },
      setTimeout: () => 0,
      clearTimeout: () => undefined,
      setInterval: () => 0,
      now: () => 0,
      today: () => new Date("2026-12-15T00:00:00Z"),
      history,
    });
    return { reader, urls, sent };
  }

  it("reads each finished week once and sends the history to the report card", async () => {
    const { reader, urls, sent } = run(true);
    await reader.check();
    expect(urls.filter((u) => u.includes("mRoster&scoringPeriodId"))).toHaveLength(2);
    expect(urls.filter((u) => u.includes("mTransactions2"))).toHaveLength(2);
    expect(sent.map((m) => m.route)).toEqual([undefined, "transactions"]);
    expect(reader.historyOutcome).toBe("sent");
  });

  it("does not read the history unless asked", async () => {
    const { reader, urls } = run(false);
    await reader.check();
    expect(urls.some((u) => u.includes("mTransactions2"))).toBe(false);
  });

  it("posts to the route the message names and rejects unknown routes", async () => {
    const calls: string[] = [];
    const post = (url: string) => {
      calls.push(url);
      return Promise.resolve({ status: 200 });
    };
    const message: SnapshotMessage = {
      kind: LEAGUE_MESSAGE,
      leagueId: "1111",
      snapshot: {} as HistorySnapshot,
      route: "transactions",
    };
    const text = await sendSnapshot({ ok: true, url: "https://s.test", token: "" }, message, post);
    expect(calls).toEqual(["https://s.test/api/v1/espn/leagues/1111/transactions"]);
    expect(text).toBe("history: sent this league to OnTheClock");
    expect(snapshotMessage(message)).not.toBeNull();
    expect(snapshotMessage({ ...message, route: "../x" })).toBeNull();
  });
});
