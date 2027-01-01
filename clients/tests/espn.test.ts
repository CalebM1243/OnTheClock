import { describe, expect, it } from "vitest";

import {
  draftedIds,
  MAX_PAST_PLAYERS,
  ownerKey,
  ownerKeys,
  pastSeasonForServer,
  pastSeasons,
  webDigest,
  draftRoomFromUrl,
  forwardable,
  isDraftSocket,
  leagueForServer,
  leagueUrl,
  playersForServer,
  playersUrl,
  rankingsFilter,
  RANKINGS_LIMIT,
  rankingsFrom,
  rankingsUrl,
} from "../src/core/espn";
import {
  MAX_BUFFERED,
  TAP_BACKLOG,
  TAP_LINES,
  TAP_SOCKET,
  installTap,
} from "../src/extension/espn-tap";

const PAGE = "https://fantasy.espn.com/football/draft?leagueId=123456&seasonId=2027&teamId=4";

describe("isDraftSocket", () => {
  it.each([
    ["wss://fantasydraft.espn.com/game-1/league-123/JOIN?1=1", true],
    ["wss://FANTASYDRAFT.espn.com/x", true],
    ["wss://a.fantasydraft.espn.com/x", true],
    ["wss://fantasydraft.espn.com.evil.test/x", false],
    ["wss://evilfantasydraft.espn.com/x", false],
    ["wss://chat.espn.com/x", false],
    ["::not a url::", false],
  ])("%s is the draft socket: %s", (url, expected) => {
    expect(isDraftSocket(url, PAGE)).toBe(expected);
  });
});

describe("forwardable", () => {
  it("keeps the draft lines and drops the secret ones", () => {
    const data = [
      "TOKEN {ABCD-SWID} 99887766",
      "JOINED 4 {ABCD-SWID}",
      "LEFT 4 {ABCD-SWID}",
      "SELECTED 4 3918298 2 {ABCD-SWID}",
      "selecting 5 60000",
      "CLOCK 5 59000 5",
      "AUTOSUGGEST 4 3918298",
      "",
      "  STATE 1  ",
    ].join("\n");
    expect(forwardable(data)).toEqual([
      "SELECTED 4 3918298 2",
      "selecting 5 60000",
      "CLOCK 5 59000 5",
      "STATE 1",
    ]);
  });

  it("keeps an auction room's lines, cut to what the server reads", () => {
    // As a real ESPN salary cap mock sent them (December 2026), plus a member id
    // appended the way ESPN does on the user's own SELECTED lines.
    const data = [
      "NOMINATION 4 25000",
      "BID 4 4429795 1 25000 25000",
      "CLOCK 2 24250 4 4429795 1",
      "CLOCK 2 23250 3 4429795 7 {ABCD-SWID}",
      "BID 3 4429795 7 25000 18998 {ABCD-SWID}",
      "SOLD 1 4429795 2 46 0",
      "SOLD 3 4242335 3 45 0 {ABCD-SWID}",
      "NOMINATION 2 25000 {ABCD-SWID}",
    ].join("\n");
    const lines = forwardable(data);
    expect(lines).toEqual([
      "NOMINATION 4 25000",
      "BID 4 4429795 1 25000 25000",
      "CLOCK 2 24250 4 4429795 1",
      "CLOCK 2 23250 3 4429795 7",
      "BID 3 4429795 7 25000 18998",
      "SOLD 1 4429795 2 46",
      "SOLD 3 4242335 3 45",
      "NOMINATION 2 25000",
    ]);
    expect(lines.join("\n")).not.toContain("SWID");
  });

  it("ignores what is not text and lines past the limit", () => {
    expect(forwardable(new ArrayBuffer(4))).toEqual([]);
    expect(forwardable(null)).toEqual([]);
    expect(forwardable(`INIT ${"A".repeat(300_000)}`)).toEqual([]);
  });
});

describe("draftRoomFromUrl", () => {
  it("reads the league, season and team", () => {
    expect(draftRoomFromUrl(PAGE)).toEqual({ leagueId: "123456", season: "2027", teamId: 4 });
  });

  it.each([1, 12])("reads team %i", (teamId) => {
    const url = `https://fantasy.espn.com/football/draft?leagueId=9&teamId=${teamId}`;
    expect(draftRoomFromUrl(url)?.teamId).toBe(teamId);
  });

  it("guesses the season and leaves the team out when the address doesn't say", () => {
    const today = new Date("2027-08-20T12:00:00Z");
    expect(
      draftRoomFromUrl("https://fantasy.espn.com/football/draft/?leagueid=9&teamId=0", today),
    ).toEqual({ leagueId: "9", season: "2027", teamId: null });
    expect(
      draftRoomFromUrl("https://fantasy.espn.com/football/draft?leagueId=9&seasonId=27x", today),
    ).toEqual({ leagueId: "9", season: "2027", teamId: null });
  });

  it.each([
    "https://fantasy.espn.com/football/team?leagueId=1",
    "https://fantasy.espn.com/basketball/draft?leagueId=1",
    "https://fantasy.espn.com/football/draft",
    "https://fantasy.espn.com/football/draft?leagueId=abc",
    `https://fantasy.espn.com/football/draft?leagueId=${"1".repeat(13)}`,
    "https://fantasy.espn.com.evil.test/football/draft?leagueId=1",
    "not a url",
  ])("finds no room at %s", (href) => {
    expect(draftRoomFromUrl(href)).toBeNull();
  });
});

describe("ESPN read addresses", () => {
  it("point at the league's season", () => {
    const room = { leagueId: "77", season: "2027", teamId: null };
    expect(leagueUrl(room)).toBe(
      "https://lm-api-reads.fantasy.espn.com/apis/v3/games/ffl/seasons/2027/segments/0/leagues/77" +
        "?view=mSettings&view=mTeam&view=mDraftDetail",
    );
    expect(playersUrl(room)).toBe(
      "https://lm-api-reads.fantasy.espn.com/apis/v3/games/ffl/seasons/2027/players?view=players_wl",
    );
  });
});

describe("leagueForServer", () => {
  const league = {
    id: 77,
    seasonId: 2027,
    gameId: 1,
    members: [{ id: "{SWID}", displayName: "Someone", firstName: "A", lastName: "B" }],
    settings: {
      name: "A league",
      size: 10,
      draftSettings: {
        type: "SNAKE",
        pickOrder: [1, 2],
        timePerSelection: 90,
        leagueSubType: "MOCKDRAFT_LOBBY",
        secret: 1,
      },
      rosterSettings: { lineupSlotCounts: { "0": 1 }, positionLimits: {}, extra: true },
      scheduleSettings: {
        matchupPeriodCount: 14,
        playoffTeamCount: 6,
        playoffMatchupPeriodLength: 1,
        playoffReseed: false,
        divisions: [{ id: 0, name: "East", size: 5 }],
      },
      scoringSettings: {
        scoringItems: [{ statId: 53, points: 1, pointsOverrides: { "6": 1.5 }, extra: 2 }],
        scoringEnhancementType: "WIN_BONUS_TOP_HALF",
        homeTeamBonus: 0,
      },
      financeSettings: { entryFee: 100 },
    },
    teams: [
      {
        id: 1,
        abbrev: "AB",
        name: "Team",
        divisionId: 1,
        owners: ["{SWID}"],
        primaryOwner: "{SWID}",
      },
      { id: 2, abbrev: "TM2", name: "Team 2" },
      { id: 3, name: "Team 3", owners: [] },
      { id: 4, name: "Team 4", primaryOwner: "{SWID}" },
      { id: 5, name: "Team 5", owners: "{SWID}", primaryOwner: 7 },
    ],
    draftDetail: {
      drafted: false,
      inProgress: true,
      picks: [{ overallPickNumber: 1, teamId: 1, playerId: 5, memberId: "{SWID}" }],
    },
  };

  it("keeps what the server reads and drops every account id", () => {
    const out = leagueForServer(league);
    expect(out).toEqual({
      id: 77,
      seasonId: 2027,
      settings: {
        name: "A league",
        size: 10,
        draftSettings: {
          type: "SNAKE",
          pickOrder: [1, 2],
          timePerSelection: 90,
          leagueSubType: "MOCKDRAFT_LOBBY",
        },
        rosterSettings: { lineupSlotCounts: { "0": 1 }, positionLimits: {} },
        scheduleSettings: {
          matchupPeriodCount: 14,
          playoffTeamCount: 6,
          playoffMatchupPeriodLength: 1,
          playoffReseed: false,
        },
        scoringSettings: {
          scoringEnhancementType: "WIN_BONUS_TOP_HALF",
          scoringItems: [{ statId: 53, points: 1, pointsOverrides: { "6": 1.5 } }],
        },
      },
      // Whether a team has an owner is sent; who it is never.
      teams: [
        { id: 1, abbrev: "AB", name: "Team", divisionId: 1, hasOwner: true },
        { id: 2, abbrev: "TM2", name: "Team 2", hasOwner: false },
        { id: 3, name: "Team 3", hasOwner: false },
        { id: 4, name: "Team 4", hasOwner: true },
        { id: 5, name: "Team 5", hasOwner: false },
      ],
      draftDetail: {
        drafted: false,
        inProgress: true,
        picks: [{ overallPickNumber: 1, teamId: 1, playerId: 5 }],
      },
    });
    expect(JSON.stringify(out)).not.toContain("SWID");
  });

  it("copes with a league of the wrong shape", () => {
    expect(leagueForServer(null)).toEqual({});
    expect(leagueForServer([1])).toEqual({});
    expect(leagueForServer({ id: 1, settings: 3, teams: "x", draftDetail: [] })).toEqual({
      id: 1,
      seasonId: undefined,
      settings: {
        draftSettings: {},
        rosterSettings: {},
        scheduleSettings: {},
        scoringSettings: { scoringItems: [] },
      },
      teams: [],
      draftDetail: { picks: [] },
    });
  });
});

describe("playersForServer", () => {
  it("keeps id, name, position and team, plain or wrapped", () => {
    expect(
      playersForServer([
        { id: 1, fullName: "A B", defaultPositionId: 2, proTeamId: 3, ownership: {} },
        { player: { id: 2, fullName: "C D", defaultPositionId: 4, proTeamId: 5 } },
        { id: "3" },
        null,
      ]),
    ).toEqual([
      { id: 1, fullName: "A B", defaultPositionId: 2, proTeamId: 3 },
      { id: 2, fullName: "C D", defaultPositionId: 4, proTeamId: 5 },
    ]);
    expect(playersForServer({ id: 1 })).toEqual([]);
  });

  it("stops at 6,000", () => {
    const many = Array.from({ length: 7000 }, (_, id) => ({ id }));
    expect(playersForServer(many)).toHaveLength(6000);
    const ranked = rankingsFrom({
      players: [{ player: { id: 9999, draftRanksByRankType: { PPR: { rank: 1 } } } }],
    });
    expect(playersForServer(many, ranked)).toHaveLength(6000);
  });

  it("adds each player's ESPN draft ranks, and ranked players the list lacks", () => {
    const ranked = rankingsFrom({
      players: [
        { player: { id: 1, fullName: "A B", draftRanksByRankType: { PPR: { rank: 2 } } } },
        { player: { id: 7, fullName: "E F", draftRanksByRankType: { STANDARD: { rank: 9 } } } },
      ],
    });
    expect(playersForServer([{ id: 1, fullName: "A B" }, { id: 1 }], ranked)).toEqual([
      { id: 1, fullName: "A B", draftRanks: { PPR: 2 } },
      { id: 7, fullName: "E F", draftRanks: { STANDARD: 9 } },
    ]);
  });
});

describe("rankingsFrom", () => {
  it("keeps whole ranks of known-looking kinds, and nothing else of the player", () => {
    const ranked = rankingsFrom({
      players: [
        {
          player: {
            id: 1,
            fullName: "A B",
            seasonOutlook: "long text",
            stats: [{}],
            draftRanksByRankType: {
              PPR: { rank: 3, auctionValue: 40 },
              STANDARD: { rank: 2.5 },
              SUPERFLEX: { rank: 0 },
              "bad kind": { rank: 1 },
              ELIMINATION: "x",
            },
          },
        },
        { player: { id: 2, draftRanksByRankType: {} } },
        { player: { id: "3", draftRanksByRankType: { PPR: { rank: 1 } } } },
        null,
      ],
    });
    expect([...ranked.entries()]).toEqual([
      [1, { id: 1, fullName: "A B", draftRanks: { PPR: 3 }, auctionValues: { PPR: 40 } }],
    ]);
    expect(rankingsFrom(null).size).toBe(0);
    expect(rankingsFrom({ players: "x" }).size).toBe(0);
  });

  it("reads at most twice the asked-for number", () => {
    const players = Array.from({ length: 3 * RANKINGS_LIMIT }, (_, id) => ({
      player: { id, draftRanksByRankType: { PPR: { rank: id + 1 } } },
    }));
    expect(rankingsFrom({ players }).size).toBe(2 * RANKINGS_LIMIT);
  });

  it("is asked of ESPN's public league defaults, with the season projection only", () => {
    const room = { leagueId: "1", season: "2027", teamId: null };
    expect(rankingsUrl(room)).toBe(
      "https://lm-api-reads.fantasy.espn.com/apis/v3/games/ffl/seasons/2027/segments/0/leaguedefaults/3?view=kona_player_info",
    );
    const filter = JSON.parse(rankingsFilter("2027")) as {
      players: {
        limit: number;
        filterStatsForSourceIds?: unknown;
        filterStatsForTopScoringPeriodIds: { value: number; additionalValue: string[] };
      };
    };
    expect(filter.players.limit).toBe(RANKINGS_LIMIT);
    expect(filter.players.filterStatsForSourceIds).toBeUndefined();
    expect(filter.players.filterStatsForTopScoringPeriodIds).toEqual({
      value: 1,
      additionalValue: ["102027"],
    });
  });

  const full = {
    id: 1,
    fullName: "A B",
    ownership: { averageDraftPosition: 12.3456, auctionValueAverage: 41.5, percentOwned: 99 },
    draftRanksByRankType: { PPR: { rank: 3, auctionValue: 40 }, STANDARD: { rank: 4 } },
    stats: [
      { id: "002026", appliedTotal: 5 },
      {
        id: "102027",
        appliedTotal: 301.2,
        stats: { "53": 90.5, "42": 1200, bad: 3, "24": "x", "25": null },
      },
    ],
  };

  it("keeps ESPN's average picks, auction numbers and season projection of each player", () => {
    const ranked = rankingsFrom({ players: [{ player: full }] }, "2027");
    expect(ranked.get(1)).toEqual({
      id: 1,
      fullName: "A B",
      draftRanks: { PPR: 3, STANDARD: 4 },
      adp: 12.346,
      auctionAverage: 41.5,
      auctionValues: { PPR: 40 },
      seasonProjection: { total: 301.2, stats: { "53": 90.5, "42": 1200 } },
    });
  });

  it("forwards the numbers with the player list, and nothing about ownership", () => {
    const ranked = rankingsFrom({ players: [{ player: full }] }, "2027");
    const [sent] = playersForServer([{ id: 1, fullName: "A B" }], ranked);
    expect(sent).toMatchObject({ adp: 12.346, auctionAverage: 41.5 });
    expect(JSON.stringify(sent)).not.toContain("percentOwned");
  });

  it("leaves out missing or odd numbers, and ESPN's 170.0 for no data", () => {
    const odd = {
      id: 2,
      ownership: { averageDraftPosition: 170, auctionValueAverage: 0 },
      draftRanksByRankType: { PPR: { rank: 5, auctionValue: -4 } },
      stats: [{ id: "102027", appliedTotal: "x", stats: {} }],
    };
    expect(rankingsFrom({ players: [{ player: odd }] }, "2027").get(2)).toEqual({
      id: 2,
      draftRanks: { PPR: 5 },
    });
    const bare = { id: 3, draftRanksByRankType: { PPR: { rank: 6 } } };
    expect(rankingsFrom({ players: [{ player: bare }] }, "2027").get(3)).toEqual({
      id: 3,
      draftRanks: { PPR: 6 },
    });
  });

  it("gives the ranks alone for an answer without stats, or without a season", () => {
    const noStats = { ...full, stats: undefined };
    expect(rankingsFrom({ players: [{ player: noStats }] }, "2027").get(1)).not.toHaveProperty(
      "seasonProjection",
    );
    expect(rankingsFrom({ players: [{ player: full }] }).get(1)).not.toHaveProperty(
      "seasonProjection",
    );
    expect(rankingsFrom({ players: [{ player: full }] }).get(1)).toHaveProperty("draftRanks", {
      PPR: 3,
      STANDARD: 4,
    });
  });
});

// ---------------------------------------------------------------- the page tap

class FakePageSocket {
  readonly listeners: [string, (event: { data: unknown }) => void][] = [];
  constructor(readonly url: string) {}
  addEventListener(type: string, listener: (event: { data: unknown }) => void): void {
    this.listeners.push([type, listener]);
  }
  hear(data: unknown): void {
    this.fire("message", data);
  }
  fire(type: "open" | "close" | "message", data?: unknown): void {
    for (const [on, listener] of this.listeners) if (on === type) listener({ data });
  }
}

class Page {
  readonly location = { href: PAGE, origin: "https://fantasy.espn.com" };
  readonly posted: { message: unknown; origin: string }[] = [];
  readonly listeners: ((event: MessageEvent) => void)[] = [];
  WebSocket = FakePageSocket as unknown as typeof WebSocket;
  __ontheclockTap?: boolean;

  postMessage(message: unknown, origin: string): void {
    this.posted.push({ message, origin });
  }
  addEventListener(_type: "message", listener: (event: MessageEvent) => void): void {
    this.listeners.push(listener);
  }
  ask(data: unknown, source: unknown = this): void {
    for (const listener of this.listeners) listener({ data, source } as unknown as MessageEvent);
  }
  open(url: string): FakePageSocket {
    return new this.WebSocket(url) as unknown as FakePageSocket;
  }
}

describe("installTap", () => {
  it("passes on the draft socket's lines and nothing from other sockets", () => {
    const page = new Page();
    expect(installTap(page)).toBe(true);
    const draft = page.open("wss://fantasydraft.espn.com/game-1/league-9/JOIN");
    const other = page.open("wss://chat.espn.com/x");
    expect(draft).toBeInstanceOf(FakePageSocket);
    draft.hear("TOKEN {SWID}\nSELECTED 1 2 3 {SWID}");
    draft.hear("JOINED 1 {SWID}");
    other.hear("SELECTED 9 9 9");
    expect(page.posted).toEqual([
      { message: { kind: TAP_LINES, lines: ["SELECTED 1 2 3"] }, origin: page.location.origin },
    ]);
  });

  it("installs once", () => {
    const page = new Page();
    installTap(page);
    const wrapped = page.WebSocket;
    expect(installTap(page)).toBe(false);
    expect(page.WebSocket).toBe(wrapped);
  });

  it("hands over what it heard when the content script asks, and only to its own page", () => {
    const page = new Page();
    installTap(page);
    const draft = page.open("wss://fantasydraft.espn.com/x");
    for (let i = 0; i < MAX_BUFFERED + 5; i += 1) draft.hear(`SELECTING ${i} 1000`);
    page.posted.length = 0;
    page.ask({ kind: TAP_BACKLOG }, {});
    page.ask("nonsense");
    page.ask({ kind: "other" });
    expect(page.posted).toEqual([]);
    page.ask({ kind: TAP_BACKLOG });
    const reply = page.posted[0]?.message as { lines: string[]; backlog: boolean };
    expect(reply.backlog).toBe(true);
    expect(reply.lines).toHaveLength(MAX_BUFFERED);
    expect(reply.lines[0]).toBe("SELECTING 5 1000");
  });

  it("says when the last open draft socket closes, also to a script that comes later", () => {
    const page = new Page();
    installTap(page);
    const said = () => page.posted.splice(0).map((p) => p.message);
    const up = (open: boolean) => ({ kind: TAP_SOCKET, open });
    const first = page.open("wss://fantasydraft.espn.com/x");
    first.fire("open");
    const second = page.open("wss://fantasydraft.espn.com/x");
    second.fire("open");
    said();
    first.fire("close"); // the old one, after the new one opened
    expect(said()).toEqual([]);
    second.fire("close");
    expect(said()).toEqual([up(false)]);
    page.ask({ kind: TAP_BACKLOG });
    expect(said().at(-1)).toEqual(up(false));
    const third = page.open("wss://fantasydraft.espn.com/x");
    third.fire("open");
    expect(said()).toEqual([up(true)]);
    page.open("wss://chat.espn.com/x").fire("close");
    expect(said()).toEqual([]);
  });

  it("never breaks the page's socket", () => {
    const page = new Page();
    page.location.href = "::bad::";
    installTap(page);
    expect(() => page.open("wss://fantasydraft.espn.com/x")).not.toThrow();
  });
});

describe("past seasons", () => {
  const GUID = "{0d5f0a11-1111-2222-3333-444455556666}";

  it("makes an owner key from the league and the owner, case aside", async () => {
    // SHA-256 of "ontheclock-espn-owner\n77\n{0D5F0A11-...}", first 32 hex digits.
    expect(await ownerKey("77", GUID, webDigest)).toBe("6770a52afa49441d99154f66c20898c8");
    expect(await ownerKey("77", GUID.toUpperCase(), webDigest)).toBe(
      await ownerKey("77", GUID, webDigest),
    );
    expect(await ownerKey("78", GUID, webDigest)).not.toBe(await ownerKey("77", GUID, webDigest));
  });

  it("keys teams by their primary owner, else their first, and skips the rest", async () => {
    const league = {
      teams: [
        { id: 1, primaryOwner: GUID, owners: ["{AAAAAAAA-1111-2222-3333-444455556666}", GUID] },
        { id: 2, owners: [GUID] },
        { id: 3, owners: [] },
        { id: 4, primaryOwner: "not an id" },
        { id: "5", primaryOwner: GUID },
      ],
    };
    const keys = await ownerKeys(league, "77", webDigest);
    expect([...keys.keys()]).toEqual([1, 2]);
    expect(keys.get(1)).toBe(keys.get(2));
    expect(await ownerKeys(null, "77", webDigest)).toEqual(new Map());
  });

  it("lists up to three earlier seasons, newest first", () => {
    const league = { status: { previousSeasons: [2019, 2025, 2026, 2026, 2027, "2024", 2023] } };
    expect(pastSeasons(league, "2027")).toEqual(["2026", "2025", "2023"]);
    expect(pastSeasons({}, "2027")).toEqual([]);
    expect(pastSeasons({ status: { previousSeasons: "2026" } }, "2027")).toEqual([]);
  });

  it("sends only the drafted players and no account ids", () => {
    const league = {
      teams: [{ id: 1, owners: [GUID] }],
      members: [{ id: GUID }],
      draftDetail: {
        drafted: true,
        picks: [
          { overallPickNumber: 1, teamId: 1, playerId: 9, memberId: GUID },
          { overallPickNumber: 2, teamId: 1, playerId: -1 },
        ],
      },
    };
    const players = [{ id: 9, fullName: "Nine" }, { player: { id: 10 } }, "junk"];
    const out = pastSeasonForServer("2026", league, players, new Map([[1, "ab".repeat(16)]]));
    expect(out.players).toEqual([{ id: 9, fullName: "Nine" }]);
    expect(JSON.stringify(out)).not.toContain("0d5f0a11");
    expect(out).toMatchObject({
      season: "2026",
      league: { teams: [{ id: 1, ownerKey: "ab".repeat(16) }] },
    });
  });

  it("caps the drafted ids", () => {
    const picks = Array.from({ length: MAX_PAST_PLAYERS + 5 }, (_, i) => ({ playerId: i + 1 }));
    expect(draftedIds({ draftDetail: { picks } })).toHaveLength(MAX_PAST_PLAYERS);
    expect(draftedIds(null)).toEqual([]);
  });
});
