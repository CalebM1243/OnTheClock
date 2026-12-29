import { describe, expect, it, vi } from "vitest";

import {
  currentPeriod,
  FREE_AGENTS as ASKED,
  FREE_AGENTS_FALLBACK,
  MAX_SNAPSHOT_PLAYERS,
  freeAgentsRequest,
  matchupOf,
  leaguePageFromUrl,
  leagueViewsUrl,
  ownTeam,
  recordOf,
  seasonShape,
  finalPeriod,
  startingLineup,
  teamNames,
  tradeDeadline,
  waiverSnapshot,
} from "../src/core/espn-waivers";
import {
  accountId,
  LEAGUE_MESSAGE,
  PRACTICE_SENT,
  type PracticeSnapshot,
  LeagueReader,
  REFRESH_MS,
  sendSnapshot,
  WAIVERS_LAST_SEASON,
  snapshotMessage,
  type ReaderFetch,
  type SnapshotMessage,
  WAIVERS_SENT,
} from "../src/extension/espn-league";

const ME = "{0A1B2C3D-0000-4000-8000-ABCDEFABCDEF}";
const OTHER = "{99999999-0000-4000-8000-ABCDEFABCDEF}";
const PAGE = { leagueId: "1249989", season: 2026 };

/** A player as ESPN's league answer lists him (shapes seen on 15 Dec 2026). */
function espnPlayer(id: number, position: number, week: number, season: number, extra = {}) {
  return {
    id,
    fullName: `Player ${id}`,
    defaultPositionId: position,
    proTeamId: 12,
    injuryStatus: "ACTIVE",
    lastNewsDate: 1797000000000,
    ownership: { percentOwned: 50, percentChange: 3 },
    stats: [
      { seasonId: 2026, scoringPeriodId: 14, statSourceId: 0, statSplitTypeId: 1, appliedTotal: 9 },
      {
        seasonId: 2026,
        scoringPeriodId: 14,
        statSourceId: 1,
        statSplitTypeId: 1,
        appliedTotal: week,
      },
      // The draft-day entry and last season's: never read.
      {
        seasonId: 2026,
        scoringPeriodId: 0,
        statSourceId: 1,
        statSplitTypeId: 2,
        appliedTotal: 888,
        appliedAverage: 52,
      },
      {
        seasonId: 2026,
        scoringPeriodId: 0,
        statSourceId: 1,
        statSplitTypeId: 0,
        appliedTotal: season,
        appliedAverage: season / 4,
      },
      {
        seasonId: 2025,
        scoringPeriodId: 0,
        statSourceId: 1,
        statSplitTypeId: 0,
        appliedTotal: 999,
        appliedAverage: 58,
      },
    ],
    ...extra,
  };
}

function entry(player: unknown, slot = 20) {
  return { playerId: 0, lineupSlotId: slot, playerPoolEntry: { player } };
}

const LEAGUE = {
  id: 1249989,
  scoringPeriodId: 14,
  members: [{ id: ME, displayName: "secret" }],
  settings: {
    name: "Sunday League",
    acquisitionSettings: { isUsingAcquisitionBudget: true, acquisitionBudget: 1000 },
    rosterSettings: { lineupSlotCounts: { "0": 1, "2": 2, "20": 6, "21": 1, x: 3 } },
    scheduleSettings: { matchupPeriodCount: 14, playoffTeamCount: 6 },
  },
  teams: [
    {
      id: 3,
      name: "My team name",
      owners: [ME.toLowerCase()],
      primaryOwner: ME,
      transactionCounter: { acquisitionBudgetSpent: 120 },
      record: { overall: { wins: 9, losses: 3, ties: 1, pointsFor: 1500.456, streak: 2 } },
      roster: {
        entries: [
          entry(espnPlayer(1, 1, 20.123, 340)),
          entry(espnPlayer(2, 2, 14, 238), 2),
          entry(espnPlayer(6, 2, 0, 200, { injuryStatus: "INJURY_RESERVE" }), 21),
        ],
      },
    },
    { id: 5, owners: [OTHER], roster: { entries: [entry(espnPlayer(11, 2, 30, 510))] } },
  ],
};

const FREE_AGENTS = {
  players: [
    { id: 10, status: "FREEAGENT", onTeamId: 0, player: espnPlayer(10, 3, 15, 255) },
    { id: 11, status: "WAIVERS", player: espnPlayer(11, 2, 30, 510) }, // already listed
    { id: 12, player: { id: 12, defaultPositionId: 3 } }, // no stats: no projection
    { id: "bad", player: { id: "x" } },
  ],
  positionAgainstOpponent: {},
};

describe("startingLineup", () => {
  it("lists the starters with their slot and ESPN's lock, not the bench or IR", () => {
    const locked = entry(espnPlayer(2, 2, 14, 238), 2) as { playerPoolEntry: object };
    locked.playerPoolEntry = { ...locked.playerPoolEntry, lineupLocked: true };
    const entries = [
      entry(espnPlayer(1, 1, 20, 340), 0),
      locked,
      entry(espnPlayer(3, 2, 9, 100), 20),
      entry(espnPlayer(6, 2, 0, 200), 21),
    ];
    const league = { teams: [{ id: 3, roster: { entries } }] };
    expect(startingLineup(league, 3)).toEqual([
      { playerId: 1, slotId: 0, locked: false },
      { playerId: 2, slotId: 2, locked: true },
    ]);
  });

  it("is empty for a team or roster it can't read", () => {
    expect(startingLineup({ teams: [{ id: 3 }] }, 3)).toEqual([]);
    expect(startingLineup({}, 3)).toEqual([]);
  });
});

describe("ESPN league pages", () => {
  const rules = (rosterSettings: unknown, acquisitionSettings: unknown) => {
    const league = {
      ...LEAGUE,
      settings: { ...LEAGUE.settings, rosterSettings, acquisitionSettings },
    };
    const made = waiverSnapshot(league, FREE_AGENTS, 3, 2026);
    expect(made).toHaveProperty("snapshot");
    return "snapshot" in made ? [made.snapshot.positionLimits, made.snapshot.minimumBid] : [];
  };

  it("sends the league's position limits and smallest bid", () => {
    const limits = { "1": 4, "2": 8, "4": 3, "5": -1, "16": 0 };
    expect(rules({ positionLimits: limits }, { minimumBid: 1 })).toEqual([
      { "1": 4, "2": 8, "4": 3 },
      1,
    ]);
    expect(rules({}, { minimumBid: 0 })).toEqual([undefined, 0]);
  });

  it.each([
    [undefined, undefined],
    [{ positionLimits: { "1": -1, "2": "8", "3": 31, x: 2 } }, { minimumBid: -1 }],
    [{ positionLimits: "none" }, { minimumBid: "1" }],
    [{ positionLimits: { "1": 1e12 } }, { minimumBid: 1e12 }],
  ])("leaves out limits it can't read (%j, %j) and still sends the league", (roster, money) => {
    expect(rules(roster, money)).toEqual([undefined, undefined]);
  });

  it("marks the person's own players whose roster spot ESPN has locked", () => {
    const locked = (id: number) => ({
      lineupSlotId: 20,
      playerPoolEntry: { player: espnPlayer(id, 2, 14, 238), rosterLocked: true },
    });
    const [mine, other] = LEAGUE.teams;
    const teams = [
      { ...mine, roster: { entries: [locked(1), entry(espnPlayer(2, 2, 14, 238))] } },
      { ...other, roster: { entries: [locked(11)] } },
    ];
    const answer = waiverSnapshot({ ...LEAGUE, teams }, FREE_AGENTS, 3, 2026);
    if (!("snapshot" in answer)) throw new Error(answer.problem);
    const flags = new Map(answer.snapshot.players.map((p) => [p.id, p.rosterLocked]));
    expect([flags.get(1), flags.get(2), flags.get(11)]).toEqual([true, undefined, undefined]);
  });

  it.each([
    ["  Sunday League  ", "Sunday League"],
    ["\u{1F3C8}".repeat(101), "\u{1F3C8}".repeat(100)],
    ["   ", undefined],
    [7, undefined],
    [undefined, undefined],
  ])("sends the league's own name, trimmed and cut at 100 characters (%#)", (given, sent) => {
    const settings = { ...LEAGUE.settings, name: given };
    const answer = waiverSnapshot({ ...LEAGUE, settings }, null, 3, 2026);
    if (!("snapshot" in answer)) throw new Error(answer.problem);
    expect(answer.snapshot.name).toBe(sent);
    expect("name" in answer.snapshot).toBe(sent !== undefined);
  });

  it("sends the league's scoring rules, leaving out what isn't one", () => {
    const answer = waiverSnapshot(
      {
        ...LEAGUE,
        settings: {
          ...LEAGUE.settings,
          scoringSettings: {
            scoringItems: [
              { statId: 53, points: 1, pointsOverrides: { "6": 1.5, x: 2, "4": "3" }, id: 9 },
              { statId: 4, points: -2, pointsOverrides: {} },
              { statId: "5", points: 1 },
              { statId: 6 },
              null,
            ],
          },
        },
      },
      null,
      3,
      2026,
    );
    if (!("snapshot" in answer)) throw new Error(answer.problem);
    expect(answer.snapshot.scoringItems).toEqual([
      { statId: 53, points: 1, pointsOverrides: { "6": 1.5 } },
      { statId: 4, points: -2 },
    ]);
  });

  it("reads the league from a league page's address, never a draft room's", () => {
    const dec = new Date("2026-12-15T00:00:00Z");
    expect(
      leaguePageFromUrl("https://fantasy.espn.com/football/team?leagueId=1249989&teamId=3", dec),
    ).toEqual(PAGE);
    expect(
      leaguePageFromUrl(
        "https://fantasy.espn.com/football/players/add?leagueId=7&seasonId=2025",
        dec,
      ),
    ).toEqual({ leagueId: "7", season: 2025 });
    const jan = new Date("2027-01-05T00:00:00Z");
    expect(leaguePageFromUrl("https://fantasy.espn.com/football/league?leagueId=7", jan)).toEqual({
      leagueId: "7",
      season: 2026,
    });
    for (const href of [
      "https://fantasy.espn.com/football/draft?leagueId=7",
      "https://fantasy.espn.com/basketball/team?leagueId=7",
      "https://fantasy.espn.com/football/team?leagueId=7/../x",
      "https://evil.example/football/team?leagueId=7",
      "https://fantasy.espn.com/football/team",
      "not a url",
    ]) {
      expect(leaguePageFromUrl(href, dec)).toBeNull();
    }
  });

  it("asks ESPN for the league and this week's free agents with projections", () => {
    expect(leagueViewsUrl(PAGE)).toBe(
      "https://lm-api-reads.fantasy.espn.com/apis/v3/games/ffl/seasons/2026/segments/0/leagues/1249989?view=mSettings&view=mRoster&view=mTeam&view=mStatus",
    );
    const request = freeAgentsRequest(PAGE, 14);
    expect(request.url).toContain("view=kona_player_info&scoringPeriodId=14");
    const filter = JSON.parse(request.filter) as {
      players: { filterStatus: { value: string[] }; filterStatsForTopScoringPeriodIds: unknown };
    };
    expect(filter.players.filterStatus.value).toEqual(["FREEAGENT", "WAIVERS"]);
    expect(filter.players.filterStatsForTopScoringPeriodIds).toEqual({
      value: 2,
      additionalValue: ["102026", "11202614"],
    });
  });

  it("finds a team the person co-owns", () => {
    const other = "{11111111-2222-3333-4444-555555555555}";
    expect(ownTeam({ teams: [{ id: 7, owners: [other, ME] }] }, ME)).toBe(7);
  });

  it("finds the person's own team by the account id, in the page", () => {
    expect(ownTeam(LEAGUE, ME)).toBe(3);
    expect(ownTeam(LEAGUE, OTHER)).toBe(5);
    expect(ownTeam(LEAGUE, "{nobody}")).toBeNull();
    expect(ownTeam(LEAGUE, null)).toBeNull();
    expect(currentPeriod(LEAGUE)).toBe(14);
    expect(currentPeriod({ scoringPeriodId: 0 })).toBeNull();
    expect(accountId(`foo=1; SWID=${encodeURIComponent(ME)}; bar=2`)).toBe(ME);
    expect(accountId("SWID=junk")).toBeNull();
    expect(accountId("SWID=%E0%A4%A")).toBeNull();
    expect(accountId("")).toBeNull();
  });

  it("sends a guillotine league's format, who is out, money and waiver rank", () => {
    // Twelve made-up teams, eight out, four alive with 180 / 145 / 34 / 0 of 1000 left.
    const alive: [number, number, number][] = [
      [1, 820, 4],
      [2, 855, 1],
      [3, 966, 2],
      [4, 1000, 3],
    ];
    const teams = Array.from({ length: 12 }, (_, i) => {
      const [, spent, rank] = alive[i] ?? [0, 500, i + 1];
      return {
        id: i + 1,
        waiverRank: rank,
        eliminationMatchupPeriod: i < 4 ? 0 : i + 4,
        transactionCounter: { acquisitionBudgetSpent: spent },
        roster: { entries: i < 4 ? [entry(espnPlayer(100 + i, 2, 1, 10))] : [] },
        owners: ["{11111111-0000-4000-8000-ABCDEFABCDEF}"],
        location: "Team",
        nickname: String(i + 1),
      };
    });
    const league = {
      ...LEAGUE,
      scoringPeriodId: 16,
      status: { firstScoringPeriod: 8, finalScoringPeriod: 18, createdAsLeagueType: 6 },
      settings: {
        ...LEAGUE.settings,
        scoringSettings: { scoringType: "WEEKLY_ALL_PLAY_POINTS" },
        scheduleSettings: { matchupPeriods: { "8": [8], "15": [15] } },
      },
      teams,
    };
    const made = waiverSnapshot(league, null, 1, 2026);
    if (!("snapshot" in made)) throw new Error(made.problem);
    const snap = made.snapshot;
    expect(snap).toMatchObject({
      scoringType: "WEEKLY_ALL_PLAY_POINTS",
      leagueType: 6,
      firstScoringPeriod: 8,
      finalScoringPeriod: 18,
      faabSpent: 820,
    });
    expect(snap.teams.slice(0, 4).map((t) => [t.faabSpent, t.waiverRank])).toEqual(
      alive.map(([, spent, rank]) => [spent, rank]),
    );
    expect(snap.teams.map((t) => t.eliminatedInWeek)).toEqual([
      0, 0, 0, 0, 8, 9, 10, 11, 12, 13, 14, 15,
    ]);
    expect(JSON.stringify(snap)).not.toContain("ABCDEF");
  });

  it("dates a knock-out by the last week of a two-week round", () => {
    const league = {
      ...LEAGUE,
      settings: {
        ...LEAGUE.settings,
        scheduleSettings: { matchupPeriods: { "14": [14], "15": [15, 16] } },
      },
      teams: [
        { id: 3, eliminationMatchupPeriod: 15, roster: { entries: [] } },
        { id: 4, eliminationMatchupPeriod: 14, roster: { entries: [] } },
        { id: 5, eliminationMatchupPeriod: 16, roster: { entries: [] } },
      ],
    };
    const made = waiverSnapshot(league, null, 3, 2026);
    if (!("snapshot" in made)) throw new Error(made.problem);
    // A round the league doesn't list stands for itself (16 has no entry).
    expect(made.snapshot.teams.map((t) => t.eliminatedInWeek)).toEqual([16, 14, 16]);
  });

  it("copes with odd or missing guillotine fields", () => {
    const team = (extra: object) => ({ id: 3, roster: { entries: [] }, ...extra });
    const of = (extra: object) => {
      const made = waiverSnapshot({ ...LEAGUE, teams: [team(extra)] }, null, 3, 2026);
      if (!("snapshot" in made)) throw new Error(made.problem);
      return made.snapshot;
    };
    expect(of({}).teams[0]).toEqual({ id: 3, players: [], reserve: [], starters: [] });
    expect(of({}).scoringType).toBeNull();
    expect(of({}).scoringItems).toEqual([]);
    expect(of({}).leagueType).toBeNull();
    // Budget received in a trade can take the counter below zero.
    expect(of({ transactionCounter: { acquisitionBudgetSpent: -50 } }).faabSpent).toBe(-50);
    expect(of({ transactionCounter: { acquisitionBudgetSpent: 1e12 } }).faabSpent).toBe(100_000);
    expect(of({ eliminated: true }).teams[0]?.eliminatedInWeek).toBe(13);
    expect(of({ eliminated: false }).teams[0]?.eliminatedInWeek).toBe(0);
    expect(of({ eliminationMatchupPeriod: 99, waiverRank: 0 }).teams[0]).toEqual({
      id: 3,
      players: [],
      reserve: [],
      starters: [],
    });
  });

  it("trims the league to the snapshot: player and team names, never a manager's", () => {
    const made = waiverSnapshot(LEAGUE, FREE_AGENTS, 3, 2026);
    if (!("snapshot" in made)) throw new Error(made.problem);
    const snap = made.snapshot;
    expect(snap).toMatchObject({
      season: 2026,
      period: 14,
      teamId: 3,
      lineupSlotCounts: { "0": 1, "2": 2, "20": 6, "21": 1 },
      faabBudget: 1000,
      faabSpent: 120,
      teams: [
        {
          id: 3,
          players: [1, 2, 6],
          reserve: [6],
          name: "My team name",
          wins: 9,
          losses: 3,
          ties: 1,
          pointsFor: 1500.46,
        },
        { id: 5, players: [11], reserve: [], starters: [] },
      ],
      regularWeeks: 14,
      playoffTeams: 6,
    });
    expect(snap.teams[1]).toEqual({ id: 5, players: [11], reserve: [], starters: [] });
    expect(snap.players.map((p) => p.id)).toEqual([1, 2, 6, 11, 10, 12]);
    // The score so far is ESPN's actual stat for this period, never a projection.
    expect(snap.actuals).toBe(true);
    expect(snap.players[0]).toEqual({
      actual: 9,
      id: 1,
      fullName: "Player 1",
      defaultPositionId: 1,
      proTeamId: 12,
      injuryStatus: "ACTIVE",
      projected: 20.12,
      seasonProjected: 340,
      seasonPerGame: 85,
    });
    expect(snap.players.find((p) => p.id === 12)).toMatchObject({
      projected: null,
      seasonProjected: null,
      seasonPerGame: null,
    });
    expect(snap.name).toBe("Sunday League");
    const text = JSON.stringify(snap);
    for (const secret of ["secret", "Secret", "streak", ME, OTHER, "percentOwned", "1797"]) {
      expect(text).not.toContain(secret);
    }
    const noFaab = waiverSnapshot(
      { ...LEAGUE, settings: { ...LEAGUE.settings, acquisitionSettings: {} } },
      FREE_AGENTS,
      3,
      2026,
    );
    expect("snapshot" in noFaab && noFaab.snapshot.faabBudget).toBeNull();
    expect(waiverSnapshot(LEAGUE, null, 4, 2026)).toEqual({
      problem: "your team isn't in the league",
    });
    expect(waiverSnapshot({}, null, 3, 2026)).toEqual({
      problem: "no current week in the league",
    });
  });
});

function answer(body: unknown, ok = true) {
  return Promise.resolve({ ok, status: ok ? 200 : 500, json: () => Promise.resolve(body) });
}

function reader(href: string, cookies = `SWID=${ME}`, result = () => "sent") {
  const calls: { url: string; headers: Record<string, string> }[] = [];
  const sent: SnapshotMessage[] = [];
  let now = 0;
  const fetch: ReaderFetch = (url, init) => {
    calls.push({ url, headers: init.headers });
    expect(init.credentials).toBe("include");
    return url.includes("kona_player_info") ? answer(FREE_AGENTS) : answer(LEAGUE);
  };
  const r = new LeagueReader({
    href: () => href,
    cookies: () => cookies,
    fetch,
    send: (message) => {
      sent.push(message);
      return Promise.resolve(result());
    },
    setTimeout: () => 0,
    clearTimeout: () => undefined,
    setInterval: () => 0,
    now: () => now,
    today: () => new Date("2026-12-15T00:00:00Z"),
  });
  return { r, calls, sent, tick: (ms: number) => (now += ms) };
}

describe("LeagueReader", () => {
  const TEAM_PAGE = "https://fantasy.espn.com/football/team?leagueId=1249989";

  it("reads the league and its free agents and sends the snapshot", async () => {
    const { r, calls, sent } = reader(TEAM_PAGE);
    await r.check();
    expect(calls.map((c) => c.url.split("?")[1])).toEqual([
      "view=mSettings&view=mRoster&view=mTeam&view=mStatus",
      "view=kona_player_info&scoringPeriodId=14",
      "view=mStandings",
    ]);
    expect(calls[1]?.headers["X-Fantasy-Filter"]).toContain("FREEAGENT");
    expect(sent.map((m) => m.route)).toEqual(["practice", undefined]);
    const waivers = sent[1];
    expect(waivers?.kind).toBe(LEAGUE_MESSAGE);
    expect(waivers?.leagueId).toBe("1249989");
    expect((waivers?.snapshot as { teamId: number }).teamId).toBe(3);
    expect(r.outcome).toBe("sent");
  });

  /** A reader whose free agents answers come from `reply`, by how many were asked. */
  function freeAgentReader(reply: (limit: number) => ReturnType<typeof answer>) {
    const limits: number[] = [];
    const sent: SnapshotMessage[] = [];
    const r = new LeagueReader({
      href: () => TEAM_PAGE,
      cookies: () => `SWID=${ME}`,
      fetch: (url, init) => {
        if (!url.includes("kona_player_info")) return answer(LEAGUE);
        const filter = JSON.parse(init.headers["X-Fantasy-Filter"] ?? "{}") as {
          players: { limit: number };
        };
        limits.push(filter.players.limit);
        return reply(filter.players.limit);
      },
      send: (message) => {
        sent.push(message);
        return Promise.resolve("sent");
      },
      setTimeout: () => 0,
      clearTimeout: () => undefined,
      setInterval: () => 0,
      now: () => 0,
    });
    const playerIds = () =>
      (sent.at(-1)?.snapshot as { players: { id: number }[] }).players.map((p) => p.id);
    return { r, limits, playerIds };
  }

  function freeList(count: number) {
    return {
      players: Array.from({ length: count }, (_, i) => ({
        player: espnPlayer(100_000 + i, 3, 5, 80),
      })),
    };
  }

  it("asks for the long free agent list and sends every one once", async () => {
    const { r, limits, playerIds } = freeAgentReader((n) => answer(freeList(n)));
    await r.check();
    expect(limits).toEqual([ASKED]);
    expect(playerIds()).toHaveLength(4 + ASKED);
    expect(new Set(playerIds()).size).toBe(4 + ASKED);
  });

  it.each([
    ["an error", () => answer(null, false)],
    ["no player list", () => answer({ messages: ["limit too high"] })],
    ["a network failure", () => Promise.reject(new Error("aborted"))],
  ])("falls back to the short list on %s", async (_, failed) => {
    const { r, limits, playerIds } = freeAgentReader((n) =>
      n === FREE_AGENTS_FALLBACK ? answer(freeList(n)) : failed(),
    );
    await r.check();
    expect(limits).toEqual([ASKED, FREE_AGENTS_FALLBACK]);
    expect(playerIds()).toHaveLength(4 + FREE_AGENTS_FALLBACK);
  });

  it("asks only twice and still sends the rosters when both lists fail", async () => {
    const { r, limits, playerIds } = freeAgentReader(() => answer(null, false));
    await r.check();
    expect(limits).toEqual([ASKED, FREE_AGENTS_FALLBACK]);
    expect(playerIds()).toEqual([1, 2, 6, 11]);
  });

  it("keeps the snapshot within the server's player limit, rostered players first", () => {
    const teams = Array.from({ length: 32 }, (_, t) => ({
      id: t + 1,
      roster: {
        entries: Array.from({ length: 60 }, (_e, i) => entry(espnPlayer(t * 60 + i + 1, 2, 1, 10))),
      },
    }));
    const made = waiverSnapshot({ ...LEAGUE, teams }, freeList(ASKED), 3, 2026);
    if (!("snapshot" in made)) throw new Error(made.problem);
    expect(made.snapshot.players).toHaveLength(MAX_SNAPSHOT_PLAYERS);
    expect(made.snapshot.players.slice(0, 1920).every((p) => p.id <= 1920)).toBe(true);
  });

  it("sends the league's settings and teams for practice drafts, without account ids", async () => {
    const { r, sent } = reader(TEAM_PAGE);
    await r.check();
    const practice = sent[0];
    expect(practice?.route).toBe("practice");
    expect(practice?.leagueId).toBe("1249989");
    const snapshot = practice?.snapshot as PracticeSnapshot;
    expect(snapshot.teamId).toBe(3);
    expect(snapshot.season).toBeGreaterThan(2000);
    const league = snapshot.league as { settings: object; teams: unknown[] };
    expect(league.settings).toBeTruthy();
    expect(league.teams.length).toBeGreaterThan(1);
    expect(JSON.stringify(snapshot)).not.toMatch(/\{[0-9A-F]{8}-/i);
    expect(r.practiceOutcome).toBe("sent");
  });

  it("posts a practice snapshot to the practice route", async () => {
    const posted: string[] = [];
    const answer = await sendSnapshot(
      { ok: true, url: "https://otc.example", token: "k" },
      {
        kind: LEAGUE_MESSAGE,
        leagueId: "42",
        route: "practice",
        snapshot: { season: 2026, teamId: 1, league: {} },
      },
      (url) => {
        posted.push(url);
        return Promise.resolve({ status: 200 });
      },
    );
    expect(posted).toEqual(["https://otc.example/api/v1/espn/leagues/42/practice"]);
    expect(answer).toBe(PRACTICE_SENT);
    expect(
      snapshotMessage({ kind: LEAGUE_MESSAGE, leagueId: "42", route: "practice", snapshot: {} }),
    ).not.toBeNull();
    expect(
      snapshotMessage({ kind: LEAGUE_MESSAGE, leagueId: "42", route: "other", snapshot: {} }),
    ).toBeNull();
  });

  it("reads again only after half an hour, or for another league", async () => {
    const { r, calls, tick } = reader(TEAM_PAGE);
    await r.check();
    tick(REFRESH_MS - 1);
    await r.check();
    expect(calls).toHaveLength(3);
    tick(1);
    await r.check();
    expect(calls).toHaveLength(6);
  });

  it("sends nothing without the person's team, or off a league page", async () => {
    const stranger = reader(TEAM_PAGE, `SWID={11111111-0000-4000-8000-ABCDEFABCDEF}`);
    await stranger.r.check();
    expect(stranger.sent).toEqual([]);
    expect(stranger.r.outcome).toContain("none of this league's teams is yours");
    const draft = reader("https://fantasy.espn.com/football/draft?leagueId=1249989");
    await draft.r.check();
    expect(draft.calls).toEqual([]);
  });

  it("says so when ESPN can't be read", async () => {
    const r = new LeagueReader({
      href: () => TEAM_PAGE,
      cookies: () => `SWID=${ME}`,
      fetch: () => answer(null, false),
      send: () => Promise.reject(new Error("never")),
      setTimeout: () => 0,
      clearTimeout: () => undefined,
      setInterval: () => 0,
      now: () => 0,
    });
    await r.check();
    expect(r.outcome).toContain("couldn't read the league");
  });
});

describe("the worker's side", () => {
  const message: SnapshotMessage = {
    kind: LEAGUE_MESSAGE,
    leagueId: "1249989",
    snapshot: (
      waiverSnapshot(LEAGUE, FREE_AGENTS, 3, 2026) as { snapshot: SnapshotMessage["snapshot"] }
    ).snapshot,
  };

  it("accepts only our own snapshot messages", () => {
    expect(snapshotMessage(message)).toBe(message);
    expect(snapshotMessage({ ...message, leagueId: "1/../2" })).toBeNull();
    expect(snapshotMessage({ ...message, kind: "other" })).toBeNull();
    expect(snapshotMessage({ ...message, snapshot: null })).toBeNull();
    expect(snapshotMessage("x")).toBeNull();
  });

  it("posts the snapshot with the token", async () => {
    const post = vi.fn(() => Promise.resolve({ status: 200 }));
    const text = await sendSnapshot({ ok: true, url: "https://s.test", token: "t" }, message, post);
    expect(text).toContain("sent");
    const [url, init] = post.mock.calls[0] as unknown as [
      string,
      { headers: Record<string, string>; body: string },
    ];
    expect(url).toBe("https://s.test/api/v1/espn/leagues/1249989/waivers");
    expect(init.headers.Authorization).toBe("Bearer t");
    expect(JSON.parse(init.body)).toEqual(message.snapshot);
    expect(await sendSnapshot({ ok: false, problem: "Sign in first." }, message, post)).toContain(
      "Sign in first.",
    );
    const down = () => Promise.reject(new Error("offline"));
    expect(
      await sendSnapshot({ ok: true, url: "https://s.test", token: "" }, message, down),
    ).toContain("couldn't reach");
    const refused = () => Promise.resolve({ status: 422 });
    expect(
      await sendSnapshot({ ok: true, url: "https://s.test", token: "" }, message, refused),
    ).toContain("422");
  });

  it("says it was last season's page when the server answers about a newer one", async () => {
    const server = { ok: true, url: "https://s.test", token: "t" } as const;
    const answering = (season: number | null) => () =>
      Promise.resolve({ status: 200, json: () => Promise.resolve({ season }) });
    expect(await sendSnapshot(server, message, answering(2027))).toBe(WAIVERS_LAST_SEASON);
    expect(await sendSnapshot(server, message, answering(2026))).toBe(WAIVERS_SENT);
    expect(await sendSnapshot(server, message, answering(null))).toBe(WAIVERS_SENT);
  });

  it("reads the trade deadline, and none from a missing or odd value", () => {
    const at = 1_796_230_800_000;
    expect(tradeDeadline({ tradeSettings: { deadlineDate: at } })).toBe(at);
    for (const tradeSettings of [
      undefined,
      {},
      { deadlineDate: 0 },
      { deadlineDate: "x" },
      { deadlineDate: 1e18 },
    ]) {
      expect(tradeDeadline({ tradeSettings })).toBeNull();
    }
  });

  it("ends a season of two-week matchups with the last matchup's last week", () => {
    const shape = (regular: number, periods: Record<string, number[]>) =>
      seasonShape({
        scheduleSettings: { matchupPeriodCount: regular, matchupPeriods: periods },
      }).regularWeeks;
    const two = Object.fromEntries(
      Array.from({ length: 9 }, (_, m) => [String(m + 1), [2 * m + 1, 2 * m + 2]]),
    );
    expect(shape(7, two)).toBe(14);
    // One-week matchups with two-week playoff rounds stay as they were.
    expect(shape(2, { "1": [1], "2": [2], "3": [3, 4] })).toBe(2);
  });

  it("reads records and the season's shape, and skips odd values", () => {
    expect(recordOf({})).toEqual({});
    expect(
      recordOf({ record: { overall: { wins: 3, losses: -1, ties: 1.5, pointsFor: "9" } } }),
    ).toEqual({
      wins: 3,
    });
    expect(recordOf({ record: { overall: { pointsFor: 1e9 } } })).toEqual({});
    for (const period of [1, 17, 25]) {
      expect(finalPeriod({ status: { finalScoringPeriod: period } })).toBe(period);
    }
    for (const status of [undefined, {}, { finalScoringPeriod: 0 }, { finalScoringPeriod: 26 }]) {
      expect(finalPeriod({ status })).toBeNull();
    }
    expect(seasonShape({})).toEqual({ regularWeeks: null, playoffTeams: null });
    expect(
      seasonShape({ scheduleSettings: { matchupPeriodCount: 40, playoffTeamCount: 4 } }),
    ).toEqual({
      regularWeeks: null,
      playoffTeams: 4,
    });
    expect(
      teamNames({
        teams: [{ id: 1, location: "Big", nickname: "Dogs" }, { id: 2 }, { name: "x" }],
      }),
    ).toEqual([{ id: 1, name: "Big Dogs" }]);
    expect(teamNames(null)).toEqual([]);
  });
});

describe("this matchup, for the Lineup tab", () => {
  const league = {
    status: { currentMatchupPeriod: 15 },
    settings: { scheduleSettings: { matchupPeriods: { "14": [14], "15": [15, 16] } } },
  };
  const schedule = {
    schedule: [
      { matchupPeriodId: 14, home: { teamId: 3 }, away: { teamId: 9 } },
      { matchupPeriodId: 15, home: { teamId: 5 }, away: { teamId: 3 } },
    ],
  };

  it("names the other team and the matchup's length", () => {
    expect(matchupOf(league, schedule, 3)).toEqual({
      opponentTeamId: 5,
      matchupWeeks: 2,
      games: [[5, 3]],
    });
    expect(matchupOf(league, schedule, 5)).toEqual({
      opponentTeamId: 3,
      matchupWeeks: 2,
      games: [[5, 3]],
    });
  });

  it("says nothing it cannot read", () => {
    expect(matchupOf(league, null, 3)).toEqual({ matchupWeeks: 2 });
    expect(matchupOf(league, { schedule: [null, { matchupPeriodId: 15 }] }, 3)).toEqual({
      matchupWeeks: 2,
    });
    const bye = { schedule: [{ matchupPeriodId: 15, home: { teamId: 3 } }] };
    expect(matchupOf(league, bye, 3)).toEqual({ matchupWeeks: 2 });
    expect(matchupOf({}, schedule, 3)).toEqual({});
  });
});

describe("LeagueReader for the background (known team, no page)", () => {
  const PAGE = { leagueId: "1249989", season: 2026 };

  function background(
    over: {
      league?: unknown;
      status?: number;
      team?: number;
      sendResult?: string;
    } = {},
  ) {
    const sent: SnapshotMessage[] = [];
    const urls: string[] = [];
    const r = new LeagueReader({
      href: () => "",
      cookies: () => "",
      fetch: (url) => {
        urls.push(url);
        if (over.status !== undefined) {
          return Promise.resolve({
            ok: false,
            status: over.status,
            json: () => Promise.resolve({}),
          });
        }
        return url.includes("kona_player_info")
          ? answer(FREE_AGENTS)
          : answer(over.league ?? LEAGUE);
      },
      send: (message) => {
        sent.push(message);
        return Promise.resolve(over.sendResult ?? WAIVERS_SENT);
      },
      setTimeout: () => 0,
      clearTimeout: () => undefined,
      setInterval: () => 0,
      now: () => 0,
      knownTeam: over.team ?? 3,
    });
    return { r, sent, urls };
  }

  it("reads with the remembered team: no cookie needed, snapshot sent", async () => {
    const { r, sent } = background();
    const report = await r.readNow(PAGE);
    expect(report.kind).toBe("sent");
    expect(sent.map((m) => m.route)).toEqual(["practice", undefined]);
    expect((sent[1]?.snapshot as { teamId: number }).teamId).toBe(3);
    expect(JSON.stringify(sent)).not.toContain(ME);
  });

  it("reads the league even when it was read a moment ago (no freshness rule)", async () => {
    const { r, sent } = background();
    await r.readNow(PAGE);
    await r.readNow(PAGE);
    expect(sent.filter((m) => m.route === undefined)).toHaveLength(2);
  });

  it.each([
    [401, "auth"],
    [403, "auth"],
    [404, "gone"],
    [410, "gone"],
    [500, "failed"],
    [0, "failed"],
  ] as const)("ESPN answering %i is %s", async (status, kind) => {
    const { r, sent } = background({ status });
    expect((await r.readNow(PAGE)).kind).toBe(kind);
    expect(sent).toEqual([]);
  });

  it("a network failure is a plain failure", async () => {
    const r = new LeagueReader({
      href: () => "",
      cookies: () => "",
      fetch: () => Promise.reject(new Error("offline")),
      send: () => Promise.resolve(WAIVERS_SENT),
      setTimeout: () => 0,
      clearTimeout: () => undefined,
      setInterval: () => 0,
      now: () => 0,
      knownTeam: 3,
    });
    expect((await r.readNow(PAGE)).kind).toBe("failed");
  });

  it("stops when the remembered team is no longer in the league", async () => {
    const { r, sent } = background({ team: 99 });
    expect((await r.readNow(PAGE)).kind).toBe("team-gone");
    expect(sent).toEqual([]);
  });

  it("stops once the season's last scoring period is over", async () => {
    const league = { ...LEAGUE, scoringPeriodId: 19, status: { finalScoringPeriod: 18 } };
    const { r, sent } = background({ league });
    expect((await r.readNow(PAGE)).kind).toBe("season-over");
    // no waiver snapshot; only the final's history is tried (and fails on this fake)
    expect(sent.filter((m) => m.route !== "transactions")).toEqual([]);
  });

  it("still reads in the last scoring period (only a later one is over)", async () => {
    const league = { ...LEAGUE, scoringPeriodId: 18, status: { finalScoringPeriod: 18 } };
    const { r, sent } = background({ league });
    expect((await r.readNow(PAGE)).kind).toBe("sent");
    expect(sent.length).toBeGreaterThan(0);
  });

  it("marks only a page's first read of a league as a visit", async () => {
    const { r, sent, tick } = reader(
      "https://fantasy.espn.com/football/team?leagueId=1249989",
      undefined,
      () => WAIVERS_SENT,
    );
    await r.check();
    tick(REFRESH_MS + 1);
    await r.check();
    const waivers = sent.filter((m) => m.route === undefined);
    expect(waivers.map((m) => m.visit)).toEqual([true, undefined]);
    // and the background reader never marks one
    const bg = background();
    await bg.r.readNow(PAGE);
    expect(bg.sent.every((m) => m.visit === undefined)).toBe(true);
  });

  it("is still a visit when the page's first read didn't get through", async () => {
    let answer = "waivers: couldn't reach the server";
    const { r, sent, tick } = reader(
      "https://fantasy.espn.com/football/team?leagueId=1249989",
      undefined,
      () => answer,
    );
    await r.check();
    answer = WAIVERS_SENT;
    for (let i = 0; i < 2; i += 1) {
      tick(REFRESH_MS + 1);
      await r.check();
    }
    const waivers = sent.filter((m) => m.route === undefined);
    expect(waivers.map((m) => m.visit)).toEqual([true, true, undefined]);
  });

  it("is a failure when the server does not take the snapshot", async () => {
    const { r } = background({ sendResult: "waivers: the server answered 500" });
    expect((await r.readNow(PAGE)).kind).toBe("failed");
  });

  it("never throws: a sender that throws is a failure", async () => {
    const r = new LeagueReader({
      href: () => "",
      cookies: () => "",
      fetch: () => answer(LEAGUE),
      send: () => Promise.reject(new Error("worker gone")),
      setTimeout: () => 0,
      clearTimeout: () => undefined,
      setInterval: () => 0,
      now: () => 0,
      knownTeam: 3,
    });
    expect((await r.readNow(PAGE)).kind).toBe("failed");
  });
});
