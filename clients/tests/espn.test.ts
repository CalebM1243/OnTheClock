import { describe, expect, it } from "vitest";

import {
  draftRoomFromUrl,
  forwardable,
  isDraftSocket,
  leagueForServer,
  leagueUrl,
  playersForServer,
  playersUrl,
} from "../src/core/espn";
import { MAX_BUFFERED, TAP_BACKLOG, TAP_LINES, installTap } from "../src/extension/espn-tap";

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
      draftSettings: { type: "SNAKE", pickOrder: [1, 2], timePerSelection: 90, secret: 1 },
      rosterSettings: { lineupSlotCounts: { "0": 1 }, positionLimits: {}, extra: true },
      scoringSettings: {
        scoringItems: [{ statId: 53, points: 1, pointsOverrides: { "6": 1.5 }, extra: 2 }],
        homeTeamBonus: 0,
      },
      financeSettings: { entryFee: 100 },
    },
    teams: [{ id: 1, abbrev: "AB", name: "Team", owners: ["{SWID}"], primaryOwner: "{SWID}" }],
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
        draftSettings: { type: "SNAKE", pickOrder: [1, 2], timePerSelection: 90 },
        rosterSettings: { lineupSlotCounts: { "0": 1 }, positionLimits: {} },
        scoringSettings: {
          scoringItems: [{ statId: 53, points: 1, pointsOverrides: { "6": 1.5 } }],
        },
      },
      teams: [{ id: 1, abbrev: "AB", name: "Team" }],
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
  });
});

// ---------------------------------------------------------------- the page tap

class FakePageSocket {
  readonly listeners: ((event: { data: unknown }) => void)[] = [];
  constructor(readonly url: string) {}
  addEventListener(_type: "message", listener: (event: { data: unknown }) => void): void {
    this.listeners.push(listener);
  }
  hear(data: unknown): void {
    for (const listener of this.listeners) listener({ data });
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

  it("never breaks the page's socket", () => {
    const page = new Page();
    page.location.href = "::bad::";
    installTap(page);
    expect(() => page.open("wss://fantasydraft.espn.com/x")).not.toThrow();
  });
});
