import { describe, expect, it } from "vitest";

import {
  MAX_RIVALRY_PAST,
  regularGames,
  renumbering,
  rivalryPastSeasons,
  rivalrySnapshot,
  seasonGamesUrl,
  teamOwners,
} from "../src/core/espn-rivalry";
import {
  LEAGUE_MESSAGE,
  RIVALRIES_SENT,
  sendSnapshot,
  snapshotMessage,
  type SnapshotMessage,
} from "../src/extension/espn-league";

const A = "{AAAAAAAA-1111-4111-8111-111111111111}";
const B = "{BBBBBBBB-2222-4222-8222-222222222222}";
const C = "{CCCCCCCC-3333-4333-8333-333333333333}";
const GONE = "{DDDDDDDD-4444-4444-8444-444444444444}";

function game(week: number, home: number, away: number, hs: number, as: number) {
  return {
    matchupPeriodId: week,
    home: { teamId: home, totalPoints: hs },
    away: { teamId: away, totalPoints: as },
  };
}

function season(
  teams: [number, string][],
  games: ReturnType<typeof game>[],
  regular = 14,
  extra: Record<string, unknown> = {},
) {
  return {
    teams: teams.map(([id, owner]) => ({ id, primaryOwner: owner.toLowerCase() })),
    schedule: games,
    settings: { scheduleSettings: { matchupPeriodCount: regular } },
    ...extra,
  };
}

describe("ESPN rivalry games", () => {
  it("reads owners upper case, from primaryOwner or the first owner, skipping junk", () => {
    const owners = teamOwners({
      teams: [
        { id: 1, primaryOwner: A.toLowerCase() },
        { id: 2, owners: [B] },
        { id: 3, primaryOwner: "not-an-id" },
        { id: "4", primaryOwner: C },
        "junk",
      ],
    });
    expect([...owners]).toEqual([
      [1, A],
      [2, B],
    ]);
    expect(teamOwners(null).size).toBe(0);
  });

  it("lists past seasons newest first, capped, and only earlier ones", () => {
    const league = {
      status: { previousSeasons: [2019, 2025, 2024, 2025, 2026, 2030, "x", 2021, 2022, 2023] },
    };
    const seasons = rivalryPastSeasons(league, 2026);
    expect(seasons).toEqual([2025, 2024, 2023, 2022, 2021]);
    expect(seasons).toHaveLength(MAX_RIVALRY_PAST);
    expect(rivalryPastSeasons({}, 2026)).toEqual([]);
  });

  it("keeps regular-season games, renumbered, and counts games with unknown teams", () => {
    const payload = season(
      [],
      [game(1, 1, 2, 100, 90), game(2, 1, 3, 80, 70), game(15, 1, 2, 120, 60), game(3, 1, 2, 0, 0)],
      14,
    );
    const made = regularGames(
      payload,
      new Map([
        [1, 5],
        [2, 6],
      ]),
    );
    expect(made.games).toEqual([{ week: 1, home: 5, away: 6, homeScore: 100, awayScore: 90 }]);
    expect(made.leftOut).toBe(1);
  });

  it("ties a past season's teams to this season's by owner", () => {
    const current = new Map([
      [1, A],
      [2, B],
    ]);
    const past = season(
      [
        [7, B],
        [8, A],
        [9, GONE],
      ],
      [],
    );
    expect([...renumbering(past, current)].sort()).toEqual([
      [7, 2],
      [8, 1],
    ]);
  });

  it("builds the snapshot from this season and the past ones", () => {
    const current = season(
      [
        [1, A],
        [2, B],
        [3, C],
      ],
      [game(1, 1, 2, 100, 90), game(2, 2, 3, 80, 85)],
    );
    const past = season(
      [
        [7, B],
        [8, A],
        [9, GONE],
      ],
      [game(1, 7, 8, 120, 60), game(2, 8, 9, 99, 98)],
    );
    const snapshot = rivalrySnapshot(
      2026,
      current,
      [
        { season: 2025, payload: past },
        { season: 2024, payload: null },
      ],
      2,
    );
    expect(snapshot).toEqual({
      teams: [1, 2, 3],
      myTeam: 2,
      seasons: [
        {
          season: 2026,
          games: [
            { week: 1, home: 1, away: 2, homeScore: 100, awayScore: 90 },
            { week: 2, home: 2, away: 3, homeScore: 80, awayScore: 85 },
          ],
        },
        { season: 2025, games: [{ week: 1, home: 2, away: 1, homeScore: 120, awayScore: 60 }] },
      ],
      leftOut: 1,
    });
    expect(JSON.stringify(snapshot)).not.toContain("AAAA");
    expect(rivalrySnapshot(2026, current, [], 9)?.myTeam).toBeNull();
    expect(rivalrySnapshot(2026, { teams: [] }, [], 1)).toBeNull();
  });

  it("reads a season with its schedule, teams and settings", () => {
    expect(seasonGamesUrl({ leagueId: "1111", season: 2026 }, 2024)).toBe(
      "https://lm-api-reads.fantasy.espn.com/apis/v3/games/ffl/seasons/2024/segments/0/leagues/1111" +
        "?view=mMatchupScore&view=mTeam&view=mSettings",
    );
  });
});

describe("sending rivalries", () => {
  const message: SnapshotMessage = {
    kind: LEAGUE_MESSAGE,
    leagueId: "1111",
    route: "rivalries",
    snapshot: { teams: [1, 2], myTeam: 1, seasons: [], leftOut: 0 },
  };

  it("accepts the rivalries route and nothing unknown", () => {
    expect(snapshotMessage(message)).not.toBeNull();
    expect(snapshotMessage({ ...message, route: "elsewhere" })).toBeNull();
  });

  it("posts to the rivalries route and says so", async () => {
    const urls: string[] = [];
    const server = { ok: true as const, url: "https://example.test", token: "t" };
    const sent = await sendSnapshot(server, message, (url) => {
      urls.push(url);
      return Promise.resolve({ status: 200 });
    });
    expect(sent).toBe(RIVALRIES_SENT);
    expect(urls).toEqual(["https://example.test/api/v1/espn/leagues/1111/rivalries"]);
    const refused = await sendSnapshot(server, message, () => Promise.resolve({ status: 422 }));
    expect(refused).toBe("rivalries: the server answered 422");
  });
});
