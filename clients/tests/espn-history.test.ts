import { describe, expect, it } from "vitest";

import {
  type HistorySnapshot,
  draftOf,
  draftUrl,
  historySnapshot,
  teamNames,
  movesOf,
  parseBracket,
  parseGames,
  parsePairings,
  scheduleUrl,
  parseActivity,
  parseTransactions,
  rosterUrl,
  teamWeeks,
  transactionsUrl,
} from "../src/core/espn-history";
import {
  HISTORY_REFRESH_MS,
  HISTORY_SENT,
  LEAGUE_MESSAGE,
  LeagueReader,
  REFRESH_MS,
  RIVALRIES_SENT,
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

  it("takes a trade from its proposal when ESPN kept it, once however many teams accepted", () => {
    const item = (player: number, from: number, to: number) => ({
      type: "TRADE",
      fromTeamId: from,
      toTeamId: to,
      playerId: player,
    });
    const accept = (id: string, team: number, related: string, period = 4) => ({
      id,
      type: "TRADE_ACCEPT",
      status: "EXECUTED",
      teamId: team,
      scoringPeriodId: period,
      relatedTransactionId: related,
      items: [],
    });
    const moves = movesOf(
      parseTransactions({
        transactions: [
          {
            id: "p1",
            type: "TRADE_PROPOSAL",
            status: "PENDING",
            teamId: 4,
            scoringPeriodId: 3,
            items: [item(1, 4, 5), item(2, 4, 5), item(3, 5, 4)],
          },
          accept("a1", 4, "p1"),
          accept("a2", 5, "p1"),
        ],
      }),
      [],
    );
    expect(moves).toEqual([
      {
        kind: "trade",
        week: 4,
        sides: [
          { team: 4, gets: [3], gives: [1, 2] },
          { team: 5, gets: [1, 2], gives: [3] },
        ],
      },
    ]);
  });

  it("reads only the trade items, lists the lower team first, and skips a three-team proposal", () => {
    const item = (type: string, player: number, from: number, to: number) => ({
      type,
      fromTeamId: from,
      toTeamId: to,
      playerId: player,
    });
    const run = (items: ReturnType<typeof item>[]) =>
      movesOf(
        parseTransactions({
          transactions: [
            {
              id: "p",
              type: "TRADE_PROPOSAL",
              status: "PENDING",
              teamId: 9,
              scoringPeriodId: 3,
              items,
            },
            {
              id: "a",
              type: "TRADE_ACCEPT",
              status: "EXECUTED",
              teamId: 9,
              scoringPeriodId: 4,
              relatedTransactionId: "p",
              items: [],
            },
          ],
        }),
        [],
      );
    // First item from the higher team, and a stray ADD that is not part of the trade.
    expect(run([item("TRADE", 1, 7, 5), item("ADD", 99, 0, 5), item("TRADE", 2, 5, 7)])).toEqual([
      {
        kind: "trade",
        week: 4,
        sides: [
          { team: 5, gets: [1], gives: [2] },
          { team: 7, gets: [2], gives: [1] },
        ],
      },
    ]);
    // Three teams cannot be told as one swap, and a proposal with no trade items is no trade.
    expect(run([item("TRADE", 1, 4, 5), item("TRADE", 2, 5, 6), item("TRADE", 3, 6, 4)])).toEqual(
      [],
    );
    expect(run([item("ADD", 1, 0, 5)])).toEqual([]);
  });

  it("leaves out a swap where one team got nothing back, and a three-team proposal", () => {
    const weeks = [
      { week: 2, teams: teamWeeks(rosters(2, [10, 11], [20]), 2026, 2, known()) },
      { week: 3, teams: teamWeeks(rosters(3, [11], [20, 10]), 2026, 3, known()) },
    ];
    const accepted = parseTransactions({
      transactions: [
        {
          id: "t",
          type: "TRADE_ACCEPT",
          status: "EXECUTED",
          teamId: 1,
          scoringPeriodId: 3,
          relatedTransactionId: "gone",
          items: [],
        },
      ],
    });
    expect(movesOf(accepted, weeks)).toEqual([]);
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

  it("takes every trade, with its players, from the activity feed", () => {
    const msg = (from: number, to: number, player: number, type = 244) => ({
      messageTypeId: type,
      from,
      to,
      targetId: player,
    });
    const feed = parseActivity({
      topics: [
        { date: 1000, messages: [msg(1, 2, 10), msg(2, 1, 20), msg(2, 1, 21)] },
        { date: 2000, messages: [msg(3, 4, 30), msg(4, 5, 31), msg(5, 3, 32)] }, // three teams
        { date: 3000, messages: [msg(1, 2, 11)] }, // nothing back
        { date: 4000, isDeleted: true, messages: [msg(1, 2, 12), msg(2, 1, 22)] },
        { date: 5000, messages: [msg(0, 1, 40, 178)] }, // an add, not a trade
        { date: 6000, messages: [msg(6, 7, 50), msg(7, 6, 51)] },
      ],
    });
    expect(feed).toHaveLength(4);
    const accepts = parseTransactions({
      transactions: [
        {
          id: "a",
          type: "TRADE_ACCEPT",
          status: "EXECUTED",
          teamId: 1,
          scoringPeriodId: 4,
          processDate: 990,
          items: [],
        },
        {
          id: "b",
          type: "TRADE_ACCEPT",
          status: "EXECUTED",
          teamId: 6,
          scoringPeriodId: 7,
          processDate: 6100,
          items: [],
        },
        {
          id: "c",
          type: "TRADE_ACCEPT",
          status: "EXECUTED",
          teamId: 6,
          scoringPeriodId: 7,
          processDate: 6100,
          items: [],
        },
      ],
    });
    const trades = movesOf(accepts, [], feed);
    expect(trades.map((m) => m.week)).toEqual([4, 7]);
    const first = Object.fromEntries((trades[0]?.sides ?? []).map((x) => [x.team, x]));
    expect(first[1]).toEqual({ team: 1, gets: [20, 21], gives: [10] });
    expect(first[2]).toEqual({ team: 2, gets: [10], gives: [20, 21] });
  });

  it("leaves out a feed trade with no accept near it, such as one of the unread week", () => {
    const feed = parseActivity({
      topics: [
        {
          date: 10_000_000,
          messages: [
            { messageTypeId: 244, from: 1, to: 2, targetId: 10 },
            { messageTypeId: 244, from: 2, to: 1, targetId: 20 },
          ],
        },
      ],
    });
    const accept = (processDate: number) =>
      parseTransactions({
        transactions: [
          {
            id: "a",
            type: "TRADE_ACCEPT",
            status: "EXECUTED",
            teamId: 1,
            scoringPeriodId: 3,
            processDate,
            items: [],
          },
        ],
      });
    const day = 24 * 3600 * 1000;
    expect(movesOf(accept(10_000_000 - day - 1), [], feed)).toEqual([]);
    expect(movesOf(accept(10_000_000 - day), [], feed)).toHaveLength(1);
    expect(movesOf(accept(10_000_000 + day + 1), [], feed)).toEqual([]);
  });

  it("with a feed, keeps a kept-proposal trade the feed lacks, once, and guesses nothing from rosters", () => {
    const item = (from: number, to: number, player: number) => ({
      type: "TRADE",
      fromTeamId: from,
      toTeamId: to,
      playerId: player,
    });
    const accept = (id: string, related: string, processDate: number) => ({
      id,
      type: "TRADE_ACCEPT",
      status: "EXECUTED",
      teamId: 1,
      scoringPeriodId: 3,
      processDate,
      relatedTransactionId: related,
      items: [],
    });
    const proposal = (id: string, a: number, b: number) => ({
      id,
      type: "TRADE_PROPOSAL",
      status: "EXECUTED",
      teamId: 1,
      scoringPeriodId: 3,
      items: [item(1, 2, a), item(2, 1, b)],
    });
    const transactions = parseTransactions({
      transactions: [
        accept("a1", "p1", 1000),
        accept("a2", "p2", 2000),
        accept("a3", "gone", 3000),
        proposal("p1", 10, 20),
        proposal("p2", 11, 21),
      ],
    });
    const feed = parseActivity({
      topics: [
        {
          date: 1000,
          messages: [
            { messageTypeId: 244, from: 1, to: 2, targetId: 10 },
            { messageTypeId: 244, from: 2, to: 1, targetId: 20 },
          ],
        },
      ],
    });
    const weeks = [
      { week: 2, teams: teamWeeks(rosters(2, [10, 11, 12], [20, 21]), 2026, 2, known()) },
      { week: 3, teams: teamWeeks(rosters(3, [20, 21, 12], [10, 11]), 2026, 3, known()) },
    ];
    const trades = movesOf(transactions, weeks, feed);
    // The feed's trade once (not again from its proposal), the proposal-only one, and
    // nothing guessed for the accept with neither.
    expect(
      trades
        .map((m) => m.sides.flatMap((x) => x.gets).sort())
        .sort((a, b) => (a[0] ?? 0) - (b[0] ?? 0)),
    ).toEqual(
      [
        [10, 20],
        [11, 21],
      ].map((x) => x),
    );
  });

  it("matches a proposal to the feed whatever order each lists the players in", () => {
    const transactions = parseTransactions({
      transactions: [
        {
          id: "a",
          type: "TRADE_ACCEPT",
          status: "EXECUTED",
          teamId: 1,
          scoringPeriodId: 3,
          processDate: 1000,
          relatedTransactionId: "p",
          items: [],
        },
        {
          id: "p",
          type: "TRADE_PROPOSAL",
          status: "EXECUTED",
          teamId: 1,
          scoringPeriodId: 3,
          items: [
            { type: "TRADE", fromTeamId: 2, toTeamId: 1, playerId: 21 },
            { type: "TRADE", fromTeamId: 1, toTeamId: 2, playerId: 10 },
            { type: "TRADE", fromTeamId: 2, toTeamId: 1, playerId: 20 },
          ],
        },
      ],
    });
    const msg = (from: number, to: number, player: number) => ({
      messageTypeId: 244,
      from,
      to,
      targetId: player,
    });
    const feed = parseActivity({
      topics: [{ date: 1000, messages: [msg(2, 1, 20), msg(1, 2, 10), msg(2, 1, 21)] }],
    });
    expect(movesOf(transactions, [], feed).filter((m) => m.kind === "trade")).toHaveLength(1);
  });

  it("takes a feed trade's week only from an executed accept", () => {
    const msg = (from: number, to: number, player: number) => ({
      messageTypeId: 244,
      from,
      to,
      targetId: player,
    });
    const feed = parseActivity({
      topics: [{ date: 1000, messages: [msg(1, 2, 10), msg(2, 1, 20)] }],
    });
    const transactions = parseTransactions({
      transactions: [
        {
          id: "x",
          type: "TRADE_ACCEPT",
          status: "CANCELED",
          teamId: 1,
          scoringPeriodId: 9,
          processDate: 1000,
          items: [],
        },
        {
          id: "a",
          type: "TRADE_ACCEPT",
          status: "EXECUTED",
          teamId: 1,
          scoringPeriodId: 3,
          processDate: 5000,
          items: [],
        },
      ],
    });
    expect(movesOf(transactions, [], feed).map((m) => m.week)).toEqual([3]);
  });

  it("dates a feed trade by an accept with only proposedDate, or with no status (real league)", () => {
    const feed = parseActivity({
      topics: [
        {
          date: 1_000_050,
          messages: [
            { messageTypeId: 244, from: 1, to: 2, targetId: 10 },
            { messageTypeId: 244, from: 2, to: 1, targetId: 20 },
          ],
        },
      ],
    });
    const accept = (extra: Record<string, unknown>) =>
      parseTransactions({
        transactions: [
          {
            id: "a",
            type: "TRADE_ACCEPT",
            teamId: 1,
            scoringPeriodId: 6,
            proposedDate: 1_000_000,
            items: [],
            ...extra,
          },
        ],
      });
    expect(accept({ status: "EXECUTED" })[0]?.processed).toBe(1_000_000);
    expect(accept({ processDate: 2_000_000 })[0]?.processed).toBe(2_000_000);
    expect(accept({})[0]?.status).toBeNull();
    expect(movesOf(accept({ status: "EXECUTED" }), [], feed).map((m) => m.week)).toEqual([6]);
    expect(movesOf(accept({}), [], feed).map((m) => m.week)).toEqual([6]);
    expect(movesOf(accept({ status: "CANCELED" }), [], feed)).toEqual([]);
  });

  it("names the teams as ESPN shows them", () => {
    const league = {
      teams: [
        { id: 1, name: "  Little Lambs " },
        { id: 2, location: "Austin", nickname: "Armadillos" },
        { id: 3, name: "x".repeat(90) },
        { id: 4 },
        { id: "5", name: "Not a number" },
        { name: "No id" },
      ],
    };
    expect(teamNames(league)).toEqual([
      { id: 1, name: "Little Lambs" },
      { id: 2, name: "Austin Armadillos" },
      { id: 3, name: "x".repeat(60) },
    ]);
    expect(teamNames(null)).toEqual([]);
    expect(
      teamNames({ teams: Array.from({ length: 40 }, (_, i) => ({ id: i, name: "T" })) }),
    ).toHaveLength(32);
  });

  it("sends the league's name, cut, and whose team is the person's (#1616)", () => {
    const names = known();
    const teams = teamWeeks(rosters(1, [10, 11], [20]), 2026, 1, names);
    const rosterSettings = { lineupSlotCounts: { "2": 1, "20": 6 } };
    const settings = { name: ` ${"\u{1f3c8}".repeat(120)} `, rosterSettings };
    const week = [{ period: 1, teams }];
    const made = historySnapshot(2026, { settings }, week, [], names, [], [], undefined, [], [], 2);
    if (!("snapshot" in made)) throw new Error(made.problem);
    expect(made.snapshot.teamId).toBe(2);
    expect(Array.from(made.snapshot.leagueName ?? "").length).toBeLessThanOrEqual(100);
    expect(made.snapshot.leagueName).toMatch(/^(\u{1f3c8})+$/u);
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
    expect("snapshot" in made && made.snapshot.teams).toEqual([]);
    expect("snapshot" in made && ("leagueName" in made.snapshot || "teamId" in made.snapshot)).toBe(
      false,
    );
    expect(historySnapshot(2026, league, [{ period: 1, teams: [] }], [], names)).toEqual({
      problem: "no week has been played yet",
    });
    expect(historySnapshot(2026, {}, [{ period: 1, teams }], [], names)).toEqual({
      problem: "the league has no lineup",
    });
  });
});

describe("what the reader trusts", () => {
  const stat = (over: Record<string, unknown>) => ({
    seasonId: 2026,
    scoringPeriodId: 3,
    statSourceId: 0,
    statSplitTypeId: 1,
    appliedTotal: 7,
    ...over,
  });
  const one = (stats: unknown[]) => ({
    teams: [
      {
        id: 1,
        roster: {
          entries: [
            {
              playerId: 5,
              lineupSlotId: 2,
              playerPoolEntry: { player: { fullName: "x", defaultPositionId: 2, stats } },
            },
          ],
        },
      },
    ],
  });

  it("takes only this season's actual points for this period", () => {
    const decoys = [
      stat({ statSourceId: 1, appliedTotal: 90 }), // a projection
      stat({ statSplitTypeId: 0, appliedTotal: 91 }), // a season total
      stat({ scoringPeriodId: 2, appliedTotal: 92 }), // another week
      stat({ seasonId: 2025, appliedTotal: 93 }), // another season
      stat({ appliedTotal: Number.NaN }),
    ];
    const [team] = teamWeeks(one([...decoys, stat({})]), 2026, 3, known());
    expect(team?.points).toEqual({ "5": 7 });
    expect(teamWeeks(one(decoys), 2026, 3, known())[0]?.points).toEqual({});
  });

  it("cuts a long name so the server takes the history", () => {
    const names = known();
    const payload = one([stat({})]);
    (payload.teams[0]?.roster.entries[0]?.playerPoolEntry.player as { fullName: string }).fullName =
      "n".repeat(200);
    teamWeeks(payload, 2026, 3, names);
    expect(names.get(5)?.fullName).toHaveLength(80);
  });

  it("counts a trade only when it was executed", () => {
    const weeks = [
      { week: 2, teams: teamWeeks(rosters(2, [10], [20]), 2026, 2, known()) },
      { week: 3, teams: teamWeeks(rosters(3, [20], [10]), 2026, 3, known()) },
    ];
    const accept = (status: string) =>
      parseTransactions({
        transactions: [
          { id: "t", type: "TRADE_ACCEPT", status, teamId: 1, scoringPeriodId: 3, items: [] },
        ],
      });
    expect(movesOf(accept("EXECUTED"), weeks)).toHaveLength(1);
    expect(movesOf(accept("PENDING"), weeks)).toEqual([]);
  });

  it("keeps at most 22 weeks and 800 moves", () => {
    const names = known();
    const teams = teamWeeks(rosters(1, [10, 11], [20]), 2026, 1, names);
    const many = Array.from({ length: 30 }, (_, i) => ({ period: i + 1, teams }));
    const league = { settings: { rosterSettings: { lineupSlotCounts: { "2": 1 } } } };
    const made = historySnapshot(2026, league, many, [], names);
    expect("snapshot" in made && made.snapshot.weeks).toHaveLength(22);
    const claims = parseTransactions({
      transactions: Array.from({ length: 900 }, (_, i) => ({
        id: `w${i}`,
        type: "WAIVER",
        status: "EXECUTED",
        teamId: 1,
        scoringPeriodId: 3,
        items: [{ type: "ADD", fromTeamId: 0, toTeamId: 1, playerId: 100 + i }],
      })),
    });
    expect(movesOf(claims, [])).toHaveLength(800);
  });
});

const detail = (picks: unknown[], drafted = true) => ({ draftDetail: { drafted, picks } });
const leagueOf = (type: string) => ({ settings: { draftSettings: { type } } });
const raw = (n: number, extra: object = {}) => ({
  overallPickNumber: n,
  roundId: 1,
  teamId: n,
  playerId: 100 + n,
  memberId: "{SECRET}",
  ...extra,
});

describe("the league's draft for the draft-vs-reality card", () => {
  it("reads where the draft comes from", () => {
    expect(draftUrl(PAGE)).toBe(
      "https://lm-api-reads.fantasy.espn.com/apis/v3/games/ffl/seasons/2026/segments/0/leagues/1111" +
        "?view=mDraftDetail",
    );
  });

  it("keeps team numbers and player ids only", () => {
    const got = draftOf(detail([raw(1), raw(2, { keeper: true })]));
    expect(got).toEqual({
      picks: [
        { pick: 1, round: 1, team: 1, player: 101 },
        { pick: 2, round: 1, team: 2, player: 102, keeper: true },
      ],
      auction: false,
    });
    expect(JSON.stringify(got)).not.toContain("SECRET");
  });

  it("gives nothing for a draft that is not finished or not there", () => {
    expect(draftOf(detail([raw(1)], false)).picks).toEqual([]);
    expect(draftOf(null).picks).toEqual([]);
    expect(draftOf({ draftDetail: { drafted: true, picks: "x" } }).picks).toEqual([]);
  });

  it("skips picks it can't read: no player, no number, a blank slot", () => {
    const bad = [
      raw(1, { playerId: -1 }),
      raw(2, { playerId: 0 }),
      raw(0),
      raw(3, { roundId: 0 }),
      raw(4, { teamId: "x" }),
      raw(5),
    ];
    expect(draftOf(detail(bad)).picks.map((p) => p.pick)).toEqual([5]);
  });

  it("tells an auction from its type or its prices", () => {
    expect(draftOf(detail([raw(1)]), leagueOf("AUCTION")).auction).toBe(true);
    expect(draftOf(detail([raw(1)]), leagueOf("SNAKE")).auction).toBe(false);
    const priced = draftOf(detail([raw(1, { bidAmount: 45 }), raw(2, { bidAmount: 0 })]));
    expect(priced.auction).toBe(true);
    expect(priced.picks.map((p) => p.amount)).toEqual([45, undefined]);
  });

  it("stops at the server's cap", () => {
    const many = Array.from({ length: 700 }, (_, i) => raw(i + 1));
    expect(draftOf(detail(many)).picks).toHaveLength(600);
  });

  it("adds the draft to the snapshot only when there is one", () => {
    const names = new Map();
    const teams = teamWeeks(rosters(1, [10], [20]), 2026, 1, names);
    const league = { settings: { rosterSettings: { lineupSlotCounts: { "2": 1 } } } };
    const week = [{ period: 1, teams }];
    const none = historySnapshot(2026, league, week, [], names, [], [], {
      picks: [],
      auction: false,
    });
    expect("snapshot" in none && "draft" in none.snapshot).toBe(false);
    const drafted = { picks: [{ pick: 1, round: 1, team: 1, player: 10 }], auction: true };
    const made = historySnapshot(2026, league, week, [], names, [], [], drafted);
    expect("snapshot" in made && made.snapshot.draft).toEqual(drafted.picks);
    expect("snapshot" in made && made.snapshot.draftAuction).toBe(true);
  });
});

describe("the history in the reader and the worker", () => {
  const LEAGUE = {
    scoringPeriodId: 3,
    seasonId: 2026,
    settings: { rosterSettings: { lineupSlotCounts: { "2": 1 } } },
    teams: [{ id: 1, owners: ["{11111111-1111-4111-8111-111111111111}"], roster: { entries: [] } }],
  };

  function run(
    history: boolean,
    opts: {
      failWeeks?: () => boolean;
      reply?: () => string;
      rivalriesReply?: string;
      href?: () => string;
      log?: (text: string) => void;
      feed?: unknown; // the activity feed's reply; null when it fails
      draft?: unknown;
      league?: unknown; // the league read instead of LEAGUE
      knownTeam?: number; // the background reader's remembered team
    } = {},
  ) {
    const urls: string[] = [];
    const feedHeaders: Record<string, string>[] = [];
    const sent: SnapshotMessage[] = [];
    let now = 0;
    const fetch: ReaderFetch = (url, init) => {
      urls.push(url);
      if (url.includes("kona_league_communication")) {
        feedHeaders.push(init.headers);
        const feed = opts.feed ?? null;
        return Promise.resolve(
          feed === null
            ? { ok: false, status: 500, json: () => Promise.resolve(null) }
            : { ok: true, status: 200, json: () => Promise.resolve(feed) },
        );
      }
      if (opts.failWeeks?.() === true && url.includes("mTransactions2")) {
        return Promise.resolve({ ok: false, status: 500, json: () => Promise.resolve(null) });
      }
      if (url.includes("mDraftDetail") && "draft" in opts) {
        return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(opts.draft) });
      }
      const body = url.includes("mRoster&scoringPeriodId")
        ? rosters(Number(url.split("scoringPeriodId=")[1]), [10, 11], [20])
        : url.includes("mTransactions2")
          ? {
              transactions: [
                {
                  id: "acc",
                  type: "TRADE_ACCEPT",
                  status: "EXECUTED",
                  teamId: 1,
                  scoringPeriodId: Number(url.split("scoringPeriodId=")[1]) === 2 ? 2 : 0,
                  processDate: Number(url.split("scoringPeriodId=")[1]) === 2 ? 5000 : 0,
                  items: [],
                },
              ].filter((t) => t.scoringPeriodId === 2),
            }
          : (opts.league ?? LEAGUE);
      return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(body) });
    };
    const reader = new LeagueReader({
      href: opts.href ?? (() => "https://fantasy.espn.com/football/team?leagueId=1111"),
      cookies: () => "SWID={11111111-1111-4111-8111-111111111111}",
      fetch,
      send: (m) => {
        sent.push(m);
        return Promise.resolve(
          m.route === "transactions"
            ? (opts.reply?.() ?? HISTORY_SENT)
            : m.route === "rivalries"
              ? (opts.rivalriesReply ?? RIVALRIES_SENT)
              : m.route === "scouting"
                ? "scouting"
                : "sent",
        );
      },
      setTimeout: () => 0,
      clearTimeout: () => undefined,
      setInterval: () => 0,
      now: () => now,
      today: () => new Date("2026-12-15T00:00:00Z"),
      history,
      ...(opts.knownTeam === undefined ? {} : { knownTeam: opts.knownTeam }),
      ...(opts.log === undefined ? {} : { log: opts.log }),
    });
    const reads = () => urls.filter((u) => u.includes("mRoster&scoringPeriodId")).length;
    return { reader, urls, sent, reads, feedHeaders, tick: (ms: number) => (now += ms) };
  }

  const HALF_HOUR = 30 * 60_000;

  it("reads this season's page at once after last season's, everything again", async () => {
    let href = "https://fantasy.espn.com/football/team?leagueId=1111&seasonId=2025";
    const { reader, sent } = run(true, { href: () => href });
    await reader.check();
    const before = sent.length;
    href = "https://fantasy.espn.com/football/team?leagueId=1111&seasonId=2026";
    await reader.check();
    const second = sent
      .slice(before)
      .map((m) => [m.route ?? "waivers", (m.snapshot as { season?: number }).season]);
    // Not sent again from what was kept for last season: waivers, history and games.
    expect(second).toContainEqual(["waivers", 2026]);
    expect(second).toContainEqual(["transactions", 2026]);
    expect(second.map((s) => s[0])).toContain("rivalries");
  });

  it("asks the activity feed with the page's filter and uses its trades", async () => {
    const msg = (from: number, to: number, player: number) => ({
      messageTypeId: 244,
      from,
      to,
      targetId: player,
    });
    const feed = { topics: [{ date: 5000, messages: [msg(1, 2, 10), msg(2, 1, 20)] }] };
    const { reader, sent, feedHeaders, urls } = run(true, { feed });
    await reader.check();
    expect(urls.filter((u) => u.includes("kona_league_communication"))).toHaveLength(1);
    const filter = JSON.parse(feedHeaders[0]?.["X-Fantasy-Filter"] ?? "null");
    expect(filter.topics.filterIncludeMessageTypeIds.value).toEqual([244]);
    const history = sent.find((m) => m.route === "transactions")?.snapshot as HistorySnapshot;
    const trades = history.moves.filter((m) => m.kind === "trade");
    expect(trades).toHaveLength(1);
    expect(trades[0]?.week).toBe(2);
    // Nothing of ESPN's raw timestamps goes to the server.
    expect(JSON.stringify(history)).not.toContain("acquisition");
  });

  it("still sends the history, without the feed's trades, when the feed can't be read", async () => {
    const { reader, sent } = run(true, { feed: null });
    await reader.check();
    expect(reader.historyOutcome).toBe(HISTORY_SENT);
    const history = sent.find((m) => m.route === "transactions")?.snapshot as HistorySnapshot;
    expect(history.moves.filter((m) => m.kind === "trade")).toEqual([]);
  });

  it("tries a failed week again at the next check, not after six hours", async () => {
    let failing = true;
    const { reader, reads, tick, sent } = run(true, { failWeeks: () => failing });
    await reader.check();
    expect(reader.historyOutcome).toBe("history: couldn't read a week from ESPN");
    expect(sent.filter((m) => m.route === "transactions")).toHaveLength(0);
    failing = false;
    tick(HALF_HOUR);
    const before = reads();
    await reader.check();
    expect(reads()).toBeGreaterThan(before);
    expect(reader.historyOutcome).toBe(HISTORY_SENT);
  });

  it("tries again when the server did not take the history", async () => {
    let answer = "history: the server answered 500";
    const { reader, reads, tick } = run(true, { reply: () => answer });
    await reader.check();
    const first = reads();
    answer = HISTORY_SENT;
    tick(HALF_HOUR);
    await reader.check();
    expect(reads()).toBeGreaterThan(first);
    expect(reader.historyOutcome).toBe(HISTORY_SENT);
  });

  it("never sends one league's kept history under another league", async () => {
    let league = "1111";
    const { reader, reads, sent } = run(true, {
      href: () => `https://fantasy.espn.com/football/team?leagueId=${league}`,
    });
    await reader.check();
    const first = reads();
    league = "2222";
    await reader.check();
    expect(reads()).toBeGreaterThan(first); // read fresh from ESPN, not re-sent
    const history = sent.filter((m) => m.route === "transactions");
    expect(history.map((m) => m.leagueId)).toEqual(["1111", "2222"]);
    expect(history[1]?.snapshot).not.toBe(history[0]?.snapshot);
  });

  it("sends the kept history again every half hour and reads ESPN again after six hours", async () => {
    const { reader, reads, sent, tick } = run(true);
    await reader.check();
    const first = reads();
    tick(HALF_HOUR);
    await reader.check();
    expect(reads()).toBe(first); // ESPN not asked again
    const history = sent.filter((m) => m.route === "transactions");
    expect(history).toHaveLength(2); // but the server was sent it again (it forgets at a deploy)
    expect(history[1]?.snapshot).toBe(history[0]?.snapshot);
    tick(HISTORY_REFRESH_MS);
    await reader.check();
    expect(reads()).toBeGreaterThan(first);
  });

  it("reads each finished week once and sends the history to the report card", async () => {
    const { reader, urls, sent } = run(true);
    await reader.check();
    expect(urls.filter((u) => u.includes("mRoster&scoringPeriodId"))).toHaveLength(2);
    // The two finished weeks, and the running one for "Lately".
    expect(urls.filter((u) => u.includes("mTransactions2"))).toHaveLength(3);
    expect(sent.map((m) => m.route)).toEqual([
      "practice",
      undefined,
      "transactions",
      "rivalries",
      "scouting",
    ]);
    expect(reader.historyOutcome).toBe(HISTORY_SENT);
  });

  describe("a finished league read by the background reader", () => {
    const PAGE = { leagueId: "1111", season: 2026 };
    const over = (final: number) => ({
      ...LEAGUE,
      scoringPeriodId: final + 1,
      status: { finalScoringPeriod: final },
    });
    const weeksSent = (sent: SnapshotMessage[]) =>
      (sent.find((m) => m.route === "transactions")?.snapshot as HistorySnapshot).weeks.map(
        (w) => w.week,
      );

    it.each([17, 18, 16])(
      "sends the history with every week up to the last period (%i) and nothing else",
      async (final) => {
        const { reader, sent, reads } = run(true, { league: over(final), knownTeam: 1 });
        const report = await reader.readNow(PAGE);
        expect(report).toMatchObject({ kind: "season-over", historySent: true });
        expect(weeksSent(sent)).toEqual(Array.from({ length: final }, (_, i) => i + 1));
        expect(reads()).toBe(final);
        // the history, then the Rivalries games; no waiver, practice or scouting send
        expect(sent.map((m) => m.route)).toEqual(["transactions", "rivalries"]);
        expect(reader.rivalriesOutcome).toBe(RIVALRIES_SENT);
      },
    );

    it.each([17, 18, 16])(
      "a page opened after the season sends no week past the league's last one (%i)",
      async (final) => {
        // ESPN's period stands at 19 all winter, whatever week the league ended.
        const league = { ...over(final), scoringPeriodId: 19 };
        const { reader, sent } = run(true, { league });
        await reader.check();
        expect(weeksSent(sent)).toEqual(Array.from({ length: final }, (_, i) => i + 1));
        const history = sent.find((m) => m.route === "transactions")?.snapshot as HistorySnapshot;
        expect(history.finalScoringPeriod).toBe(final);
      },
    );

    it("says the history was not sent when a week can't be read, or the server refuses", async () => {
      const failing = run(true, { league: over(17), knownTeam: 1, failWeeks: () => true });
      expect(await failing.reader.readNow(PAGE)).toMatchObject({
        kind: "season-over",
        historySent: false,
      });
      expect(failing.sent.filter((m) => m.route === "transactions")).toEqual([]);
      const refused = run(true, {
        league: over(17),
        knownTeam: 1,
        reply: () => "history: the server answered 500",
      });
      expect(await refused.reader.readNow(PAGE)).toMatchObject({
        kind: "season-over",
        historySent: false,
      });
    });

    it("leaves the final alone when it was not asked for a history round", async () => {
      const { reader, sent, reads } = run(false, { league: over(17), knownTeam: 1 });
      expect(await reader.readNow(PAGE)).toMatchObject({
        kind: "season-over",
        historySent: false,
        deferred: true,
      });
      expect(sent).toEqual([]);
      expect(reads()).toBe(0);
    });

    it("still reports the final as sent when only the Rivalries games fail", async () => {
      const { reader } = run(true, {
        league: over(17),
        knownTeam: 1,
        rivalriesReply: "rivalries: the server answered 500",
      });
      expect(await reader.readNow(PAGE)).toMatchObject({ kind: "season-over", historySent: true });
      expect(reader.rivalriesOutcome).toBe("rivalries: the server answered 500");
    });

    it("still reads a league in its last period as before (waivers and history)", async () => {
      const last = { ...LEAGUE, scoringPeriodId: 17, status: { finalScoringPeriod: 17 } };
      const { reader, sent } = run(true, { league: last, knownTeam: 1 });
      expect((await reader.readNow(PAGE)).kind).not.toBe("season-over");
      expect(sent.map((m) => m.route)).toContain("rivalries");
    });

    it("a page the person opened is not cut short by a past last period", async () => {
      const { reader, sent } = run(true, { league: over(17) });
      await reader.check();
      expect(sent.map((m) => m.route)).toContain("rivalries");
    });
  });

  it("sends the league's games for the Rivalries tab with the person's own team", async () => {
    const { reader, sent, urls } = run(true);
    await reader.check();
    const rivalries = sent.find((m) => m.route === "rivalries");
    expect(rivalries).toBeDefined();
    const snapshot = rivalries?.snapshot as { myTeam: number | null; teams: number[] };
    expect(snapshot.teams.length).toBeGreaterThan(0);
    expect(snapshot.myTeam).not.toBeNull();
    // This season's games come from the one schedule read the history and Lineup use too.
    expect(urls.filter((u) => u.endsWith("?view=mStandings"))).toHaveLength(1);
    expect(JSON.stringify(rivalries)).not.toContain("11111111-1111");
  });

  it("sends the kept games again between ESPN reads, and reads ESPN again after a while", async () => {
    const { reader, sent, urls, tick } = run(true);
    const games = () => urls.filter((u) => u.endsWith("?view=mStandings")).length;
    await reader.check(); // one schedule read per league read
    tick(REFRESH_MS + 1);
    await reader.check();
    expect(games()).toBe(2);
    expect(sent.filter((m) => m.route === "rivalries")).toHaveLength(2);
    tick(HISTORY_REFRESH_MS);
    await reader.check();
    expect(games()).toBe(3);
  });

  it("sends the draft with the history, and still sends the history without it", async () => {
    const withDraft = run(true, { draft: detail([raw(1)]) });
    await withDraft.reader.check();
    const history = (r: ReturnType<typeof run>) =>
      r.sent.find((m) => m.route === "transactions")?.snapshot as HistorySnapshot;
    const snapshot = history(withDraft);
    expect(snapshot.draft).toHaveLength(1);
    const failed = run(true, { draft: null });
    await failed.reader.check();
    expect(history(failed).draft).toBeUndefined();
    expect(failed.reader.historyOutcome).toBe(HISTORY_SENT);
  });

  it("says what it is doing, the waivers result first and then the history", async () => {
    const lines: string[] = [];
    const { reader } = run(true, { log: (t) => lines.push(t) });
    await reader.check();
    expect(lines).toEqual([
      "sent", // the practice snapshot (the fake worker answers "sent")
      "sent",
      "history: reading 2 weeks from ESPN (about a minute)",
      HISTORY_SENT,
      RIVALRIES_SENT,
      // The league's past drafts for the scouting report come last.
      "scouting",
    ]);
  });

  it("asks for a week's roster and moves together, not one after the other", async () => {
    const waiting = new Map<number, (() => void)[]>();
    const fetch: ReaderFetch = (url) => {
      const week = Number(url.split("scoringPeriodId=")[1]);
      // Week 3 is under way: only its moves are asked for, alone.
      const isWeek =
        week < 3 && (url.includes("mRoster&scoringPeriodId") || url.includes("mTransactions2"));
      const body = url.includes("mRoster&scoringPeriodId")
        ? rosters(week, [10, 11], [20])
        : url.includes("mTransactions2")
          ? { transactions: [] }
          : LEAGUE;
      if (!isWeek) {
        return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(body) });
      }
      // Answers only once both of the week's requests have been asked.
      return new Promise((resolve) => {
        const queue = [
          ...(waiting.get(week) ?? []),
          () => resolve({ ok: true, status: 200, json: () => Promise.resolve(body) }),
        ];
        waiting.set(week, queue);
        if (queue.length === 2) queue.forEach((release) => release());
      });
    };
    const sent: SnapshotMessage[] = [];
    const reader = new LeagueReader({
      href: () => "https://fantasy.espn.com/football/team?leagueId=1111",
      cookies: () => "SWID={11111111-1111-4111-8111-111111111111}",
      fetch,
      send: (m) => {
        sent.push(m);
        return Promise.resolve(HISTORY_SENT);
      },
      setTimeout: () => 0,
      clearTimeout: () => undefined,
      setInterval: () => 0,
      now: () => 0,
      today: () => new Date("2026-12-15T00:00:00Z"),
      history: true,
    });
    await Promise.race([
      reader.check(),
      new Promise((_, reject) => setTimeout(() => reject(new Error("deadlocked")), 1000)),
    ]);
    expect(sent.some((m) => m.route === "transactions")).toBe(true);
  });

  it("says nothing about reading weeks when none has been played", async () => {
    const lines: string[] = [];
    const first = { ...LEAGUE, scoringPeriodId: 1 };
    const fetch: ReaderFetch = () =>
      Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(first) });
    const reader = new LeagueReader({
      href: () => "https://fantasy.espn.com/football/team?leagueId=1111",
      cookies: () => "SWID={11111111-1111-4111-8111-111111111111}",
      fetch,
      send: () => Promise.resolve("sent"),
      setTimeout: () => 0,
      clearTimeout: () => undefined,
      setInterval: () => 0,
      now: () => 0,
      today: () => new Date("2026-12-15T00:00:00Z"),
      history: true,
      log: (t) => lines.push(t),
    });
    await reader.check();
    expect(lines.some((l) => l.includes("reading 0 weeks"))).toBe(false);
    expect(reader.historyOutcome).toBe("history: no week has been played yet");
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
    expect(text).toBe("history: sent this league to Handcuff");
    expect(snapshotMessage(message)).not.toBeNull();
    expect(snapshotMessage({ ...message, route: "../x" })).toBeNull();
  });
});

describe("the schedule", () => {
  const game = (over: Record<string, unknown> = {}) => ({
    matchupPeriodId: 3,
    home: { teamId: 1, totalPoints: 101.234 },
    away: { teamId: 2, totalPoints: 90 },
    ...over,
  });

  it("keeps scored games and drops byes, unplayed weeks and junk", () => {
    const payload = {
      schedule: [
        game(),
        game({ away: undefined }), // a bye
        game({ home: { teamId: 1, totalPoints: 0 }, away: { teamId: 2, totalPoints: 0 } }),
        game({ matchupPeriodId: 99 }),
        game({ home: { teamId: 1, totalPoints: "9" } }),
        game({ home: { teamId: 1, totalPoints: Number.NaN } }),
        "nope",
      ],
    };
    expect(parseGames(payload)).toEqual([
      { week: 3, home: 1, away: 2, homeScore: 101.23, awayScore: 90 },
    ]);
    expect(parseGames(null)).toEqual([]);
  });

  it("leaves out a game that is still being played, and keeps a finished tie", () => {
    const side = (teamId: number, totalPoints: number) => ({ teamId, totalPoints });
    const made = (matchupPeriodId: number, winner: string) => ({
      matchupPeriodId,
      winner,
      home: side(1, 12),
      away: side(2, 31),
    });
    const payload = {
      schedule: [made(1, "HOME"), made(2, "AWAY"), made(3, "TIE"), made(4, "UNDECIDED")],
    };
    expect(parseGames(payload).map((g) => g.week)).toEqual([1, 2, 3]);
  });

  it("lists the pairings of unplayed games without any score", () => {
    const side = (teamId: number) => ({ teamId, totalPoints: 0 });
    const payload = {
      schedule: [
        game({ matchupPeriodId: 5, home: side(1), away: side(2) }),
        game({ matchupPeriodId: 99 }),
        game({ home: { teamId: "1" } }),
        game({ away: undefined }),
        "nope",
      ],
    };
    expect(parsePairings(payload)).toEqual([{ week: 5, home: 1, away: 2 }]);
    expect(parsePairings(null)).toEqual([]);
  });

  it("reads only winners-bracket games, with ESPN's winner and byes", () => {
    const side = (teamId: number) => ({ teamId, totalPoints: 100 });
    const payload = {
      schedule: [
        {
          matchupPeriodId: 4,
          playoffTierType: "WINNERS_BRACKET",
          home: side(1),
          away: side(2),
          winner: "HOME",
        },
        {
          matchupPeriodId: 4,
          playoffTierType: "WINNERS_BRACKET",
          home: side(3),
          winner: "UNDECIDED",
        },
        {
          matchupPeriodId: 4,
          playoffTierType: "LOSERS_CONSOLATION_LADDER",
          home: side(5),
          away: side(6),
          winner: "AWAY",
        },
        { matchupPeriodId: 3, home: side(1), away: side(2), winner: "HOME" },
        { matchupPeriodId: 5, playoffTierType: "WINNERS_BRACKET", away: side(2), winner: "AWAY" },
        {
          matchupPeriodId: 5,
          playoffTierType: "WINNERS_BRACKET",
          home: side(7),
          away: side(8),
          winner: "TIE",
        },
      ],
    };
    expect(parseBracket(payload)).toEqual([
      { week: 4, home: 1, away: 2, winner: "HOME" },
      { week: 4, home: 3, winner: "UNDECIDED" },
      { week: 5, home: 7, away: 8, winner: "UNDECIDED" },
    ]);
    expect(parseBracket(null)).toEqual([]);
  });

  it("sends the bracket, the re-seed rule and the weeks of each playoff round", () => {
    const league = {
      settings: {
        rosterSettings: { lineupSlotCounts: { "2": 1 } },
        scheduleSettings: {
          matchupPeriodCount: 3,
          playoffReseed: true,
          matchupPeriods: { "1": [1], "3": [3], "4": [4], "5": [5, 6] },
        },
      },
    };
    const teams = [{ id: 1, players: [1], starters: [1], points: { "1": 5 } }];
    const bracket = [{ week: 4, home: 1, away: 2, winner: "HOME" as const }];
    const made = historySnapshot(
      2026,
      league,
      [{ period: 1, teams }],
      [],
      new Map(),
      [],
      [],
      undefined,
      [],
      bracket,
    );
    expect("snapshot" in made && made.snapshot.bracket).toEqual(bracket);
    expect("snapshot" in made && made.snapshot.playoffReseed).toBe(true);
    expect("snapshot" in made && made.snapshot.playoffRoundWeeks).toEqual([1, 2]);
    const bare = historySnapshot(2026, league, [{ period: 1, teams }], [], new Map());
    expect("snapshot" in bare && bare.snapshot.bracket).toBeUndefined();
  });

  it("sends only the pairings of unfinished regular-season weeks", () => {
    const league = {
      settings: {
        rosterSettings: { lineupSlotCounts: { "2": 1 } },
        scheduleSettings: { matchupPeriodCount: 3 },
      },
    };
    const teams = [{ id: 1, players: [1], starters: [1], points: { "1": 5 } }];
    const pairings = [1, 2, 3, 4].map((week) => ({ week, home: 1, away: 2 }));
    const made = historySnapshot(
      2026,
      league,
      [{ period: 1, teams }],
      [],
      new Map(),
      [],
      [],
      undefined,
      pairings,
    );
    expect("snapshot" in made && made.snapshot.pairings).toEqual(pairings.slice(1, 3));
  });

  it("keeps the unfinished pairings of two-week matchups", () => {
    const periods = Object.fromEntries(
      [1, 2, 3, 4, 5, 6, 7].map((m) => [String(m), [2 * m - 1, 2 * m]]),
    );
    const league = {
      settings: {
        rosterSettings: { lineupSlotCounts: { "2": 1 } },
        scheduleSettings: { matchupPeriodCount: 7, matchupPeriods: periods },
      },
    };
    const teams = [{ id: 1, players: [1], starters: [1], points: { "1": 5 } }];
    const pairings = [1, 2, 3, 4, 5, 6, 7, 8].map((week) => ({ week, home: 1, away: 2 }));
    const made = historySnapshot(
      2026,
      league,
      [1, 2, 3, 4].map((period) => ({ period, teams })),
      [],
      new Map(),
      [],
      [],
      undefined,
      pairings,
    );
    // Four weeks are played, so matchups 1 and 2 are over and 3 to 7 are ahead.
    expect("snapshot" in made && made.snapshot.pairings).toEqual(pairings.slice(2, 7));
  });

  it("gives each move its time, and the running week's moves a field of their own", () => {
    const league = {
      settings: { rosterSettings: { lineupSlotCounts: { "2": 1 } } },
    };
    const teams = [{ id: 1, players: [1], starters: [1], points: { "1": 5 } }];
    const added = (id: string, period: number, times: object) => ({
      id,
      type: "FREEAGENT",
      status: "EXECUTED",
      scoringPeriodId: period,
      teamId: 1,
      items: [{ type: "ADD", playerId: 7, fromTeamId: 0, toTeamId: 1 }],
      ...times,
    });
    const made = historySnapshot(
      2026,
      league,
      [{ period: 1, teams }],
      parseTransactions({ transactions: [added("a", 1, { proposedDate: 1000 })] }),
      new Map(),
      [],
      [],
      undefined,
      [],
      [],
      undefined,
      parseTransactions({
        transactions: [added("b", 2, { proposedDate: 2000, processDate: 3000 })],
      }),
    );
    if (!("snapshot" in made)) throw new Error(made.problem);
    expect(made.snapshot.moves.map((m) => [m.week, m.at])).toEqual([[1, 1000]]);
    expect(made.snapshot.running?.map((m) => [m.week, m.at])).toEqual([[2, 3000]]);
  });

  it("is read from one request and sent with the season split", () => {
    expect(scheduleUrl(PAGE)).toContain("view=mStandings");
    const league = {
      settings: {
        rosterSettings: { lineupSlotCounts: { "2": 1 } },
        scheduleSettings: { matchupPeriodCount: 14, playoffTeamCount: 6 },
      },
    };
    const teams = [{ id: 1, players: [1], starters: [1], points: { "1": 5 } }];
    const games = parseGames({ schedule: [game()] });
    const made = historySnapshot(2026, league, [{ period: 1, teams }], [], new Map(), [], games);
    expect("snapshot" in made && made.snapshot).toMatchObject({
      games: [{ week: 3 }],
      regularWeeks: 14,
      playoffTeams: 6,
    });
    const bare = historySnapshot(
      2026,
      {
        settings: league.settings.rosterSettings
          ? { rosterSettings: league.settings.rosterSettings }
          : {},
      },
      [{ period: 1, teams }],
      [],
      new Map(),
    );
    expect("snapshot" in bare && "games" in bare.snapshot).toBe(false);
    expect("snapshot" in bare && "regularWeeks" in bare.snapshot).toBe(false);
  });
});
