import { afterEach, describe, expect, it, vi } from "vitest";

import {
  draftOf,
  entryOf,
  findLeagues,
  leagueOf,
  managerOf,
  MAX_LEAGUES,
  PeekError,
  READ_TIMEOUT_MS,
  readLeague,
  readState,
  readUser,
  rosterOf,
  weeksToRead,
  type Fetch,
  type PeekLeague,
} from "../src/dashboard/front/peek-read";
import { LEAGUE, league, ME, world } from "./peek-kit";

afterEach(() => vi.useRealTimers());

const problem = async (work: Promise<unknown>): Promise<string> =>
  work.then(
    () => "none",
    (error: unknown) => (error instanceof PeekError ? error.problem : `other: ${String(error)}`),
  );

describe("which league comes first", () => {
  it("is one being played, then one that is over, and one never drafted last", async () => {
    const statuses = ["pre_draft", "complete", "drafting", "post_season", "in_season"];
    const many = [...Array<string>(MAX_LEAGUES).fill("pre_draft"), ...statuses];
    const { fetch } = world({
      [`/user/${ME}/leagues/nfl/2026`]: many.map((status, at) =>
        league({ league_id: String(at + 1), status }),
      ),
    });
    const { leagues } = await findLeagues(fetch, "me_myself");
    expect(leagues).toHaveLength(MAX_LEAGUES);
    // The playoffs are as alive as the season: those two stay in Sleeper's order.
    expect(leagues.slice(0, 5).map((one) => one.status)).toEqual([
      "post_season",
      "in_season",
      "drafting",
      "complete",
      "pre_draft",
    ]);
    expect(leagues[4]?.leagueId).toBe("1");
  });
});

describe("asking Sleeper", () => {
  it("asks only Sleeper's public API, with the name escaped", async () => {
    const seen: string[] = [];
    const fetch: Fetch = (url) => {
      seen.push(url);
      return Promise.resolve({
        ok: true,
        status: 200,
        json: () => Promise.resolve({ user_id: ME }),
      });
    };
    await readUser(fetch, " a/b?c ");
    expect(seen).toEqual(["https://api.sleeper.app/v1/user/a%2Fb%3Fc"]);
  });

  it("says a name is unknown when Sleeper answers null, 404 or nonsense", async () => {
    expect(await problem(readUser(world({ "/user/x": null }).fetch, "x"))).toBe("unknown-user");
    expect(await problem(readUser(world({ "/user/x": 404 }).fetch, "x"))).toBe("unknown-user");
    expect(await problem(readUser(world({ "/user/x": { user_id: "<b>" } }).fetch, "x"))).toBe(
      "unknown-user",
    );
    expect(await problem(readUser(world({ "/user/x": "hello" }).fetch, "x"))).toBe("unknown-user");
  });

  it("tells a busy Sleeper from a lost connection", async () => {
    expect(await problem(readUser(world({ "/user/x": 429 }).fetch, "x"))).toBe("busy");
    expect(await problem(readUser(world({ "/user/x": 503 }).fetch, "x"))).toBe("busy");
    expect(await problem(readUser(world({ "/user/x": 403 }).fetch, "x"))).toBe("offline");
    expect(await problem(readUser(world({ "/user/x": new Error("down") }).fetch, "x"))).toBe(
      "offline",
    );
  });

  it("gives up on an answer that never comes", async () => {
    vi.useFakeTimers();
    const never: Fetch = (_url, init) =>
      new Promise((_resolve, reject) => {
        init.signal.addEventListener("abort", () => reject(new Error("aborted")));
      });
    const waiting = problem(readUser(never, "x"));
    await vi.advanceTimersByTimeAsync(READ_TIMEOUT_MS + 1);
    expect(await waiting).toBe("offline");
  });

  it("gives up on an answer that is not JSON", async () => {
    const broken: Fetch = () =>
      Promise.resolve({ ok: true, status: 200, json: () => Promise.reject(new Error("<html>")) });
    expect(await problem(readUser(broken, "x"))).toBe("offline");
  });

  it("reads the season, and refuses a state without one", async () => {
    expect(await readState(world().fetch)).toEqual({
      season: "2026",
      previousSeason: "2025",
      week: 6,
    });
    const odd = world({ "/state/nfl": { season: "2027", week: 99 } });
    expect(await readState(odd.fetch)).toEqual({
      season: "2027",
      previousSeason: "2026",
      week: 18,
    });
    expect(await problem(readState(world({ "/state/nfl": { season: "soon" } }).fetch))).toBe(
      "busy",
    );
  });
});

describe("what is kept of each answer", () => {
  it("keeps a league's plain facts and drops what isn't a league", () => {
    expect(leagueOf(league())).toEqual({
      leagueId: LEAGUE,
      name: "Test League",
      season: "2026",
      status: "in_season",
      teams: 4,
      draftId: "333333333333333333",
      playoffStart: 15,
      lastScored: 5,
      bestBall: false,
      chopped: false,
      winnerRoster: null,
      spots: ["QB", "RB", "SUPER_FLEX", "DEF"],
    });
    expect(leagueOf(league({ status: "weird" }))).toBeNull();
    expect(leagueOf(league({ league_id: "abc" }))).toBeNull();
    expect(leagueOf(null)).toBeNull();
    expect(leagueOf([league()])).toBeNull();
  });

  it("survives a league with nothing but an id and a status", () => {
    const bare = leagueOf({ league_id: LEAGUE, status: "complete" });
    expect(bare).toMatchObject({ name: "Your league", teams: 0, playoffStart: 0, spots: [] });
  });

  it("cuts long names and takes the champion from the league's notes", () => {
    const made = leagueOf(
      league({ name: "x".repeat(500), metadata: { latest_league_winner_roster_id: "3" } }),
    );
    expect(made?.name).toHaveLength(60);
    expect(made?.winnerRoster).toBe(3);
  });

  it("reads a roster's record and points to the hundredth", () => {
    const made = rosterOf({
      roster_id: 2,
      owner_id: ME,
      co_owners: ["999999999999999991", 5, null],
      settings: {
        wins: 3,
        losses: 2,
        ties: 1,
        fpts: 700,
        fpts_decimal: 5,
        ppts: 800,
        ppts_decimal: 99,
      },
    });
    expect(made).toEqual({
      rosterId: 2,
      ownerId: ME,
      coOwners: ["999999999999999991", "5"],
      wins: 3,
      losses: 2,
      ties: 1,
      points: 700.05,
      possible: 800.99,
      out: null,
    });
    expect(rosterOf({ roster_id: 1 })).toMatchObject({ ownerId: null, wins: 0, possible: null });
    expect(rosterOf({ owner_id: ME })).toBeNull();
  });

  it("names a manager by team name when there is one", () => {
    expect(
      managerOf({ user_id: ME, display_name: "me", metadata: { team_name: " Mine " } }),
    ).toEqual({
      userId: ME,
      name: "me",
      teamName: "Mine",
      avatar: null,
    });
    expect(managerOf({ display_name: "nobody" })).toBeNull();
  });

  it("lines a week's starters up with their points, whatever is missing", () => {
    expect(
      entryOf({
        roster_id: 1,
        matchup_id: 2,
        points: 10.5,
        starters: ["12", 0, "BUF"],
        starters_points: [4, "x"],
      }),
    ).toEqual({
      rosterId: 1,
      matchupId: 2,
      points: 10.5,
      starters: ["12", "0", "BUF"],
      starterPoints: [4, 0, 0],
    });
    expect(entryOf({ roster_id: 1, points: -3 })).toMatchObject({ matchupId: null, points: 0 });
  });

  it("finds the visitor's draft spot", () => {
    const draft = {
      status: "pre_draft",
      type: "snake",
      start_time: 1787000000000,
      settings: { teams: 12, rounds: 15 },
      draft_order: { [ME]: 7 },
    };
    expect(draftOf(draft, ME)).toEqual({
      status: "pre_draft",
      type: "snake",
      startTime: 1787000000000,
      teams: 12,
      rounds: 15,
      slot: 7,
    });
    expect(draftOf({ ...draft, draft_order: null, start_time: null }, ME)).toMatchObject({
      slot: null,
      startTime: null,
    });
    expect(draftOf(null, ME)).toBeNull();
  });
});

describe("which weeks are asked for", () => {
  const made = (over: Record<string, unknown>): PeekLeague => leagueOf(league(over)) as PeekLeague;
  const state = { season: "2026", previousSeason: "2025", week: 6 };

  it("asks for none before the draft", () => {
    expect(weeksToRead(made({ status: "pre_draft" }), state)).toEqual([]);
    expect(weeksToRead(made({ status: "drafting" }), state)).toEqual([]);
  });

  it("asks up to the week being played", () => {
    expect(weeksToRead(made({}), state)).toEqual([1, 2, 3, 4, 5, 6]);
  });

  it("asks for a finished season's regular weeks, never more than 18", () => {
    expect(
      weeksToRead(
        made({ status: "complete", settings: { playoff_week_start: 15, last_scored_leg: 17 } }),
        state,
      ),
    ).toHaveLength(17);
    expect(
      weeksToRead(made({ status: "complete", season: "2025", settings: {} }), state),
    ).toHaveLength(14);
    expect(
      weeksToRead(made({ settings: { last_scored_leg: 400 } }), { ...state, week: 30 }),
    ).toHaveLength(18);
  });
});

describe("finding leagues and reading one", () => {
  it("falls back to last season when this one has no league yet", async () => {
    const made = world({
      [`/user/${ME}/leagues/nfl/2026`]: [],
      [`/user/${ME}/leagues/nfl/2025`]: [league({ season: "2025", status: "complete" })],
    });
    const found = await findLeagues(made.fetch, "me_myself");
    expect(found.leagues.map((one) => one.season)).toEqual(["2025"]);
  });

  it("does not ask for last season when this one has leagues", async () => {
    const made = world();
    const found = await findLeagues(made.fetch, "me_myself");
    expect(found.leagues).toHaveLength(1);
    expect(made.asked).not.toContain(`/user/${ME}/leagues/nfl/2025`);
  });

  it("offers a limited number of leagues", async () => {
    const many = Array.from({ length: 40 }, (_, at) => league({ league_id: String(5000 + at) }));
    const found = await findLeagues(
      world({ [`/user/${ME}/leagues/nfl/2026`]: many }).fetch,
      "me_myself",
    );
    expect(found.leagues).toHaveLength(MAX_LEAGUES);
  });

  it("reads standings, people and every week at once, and leaves a failed week out", async () => {
    const made = world({ [`/league/${LEAGUE}/matchups/3`]: 500 });
    const found = await findLeagues(made.fetch, "me_myself");
    const data = await readLeague(made.fetch, found.leagues[0] as PeekLeague, found.state, ME);
    expect(data.rosters).toHaveLength(4);
    expect(data.managers).toHaveLength(4);
    expect([...data.weeks.keys()]).toEqual([1, 2, 4, 5, 6]);
    expect(data.draft).toBeNull();
    expect(made.asked.filter((path) => path.includes("/draft/"))).toEqual([]);
  });

  it("fails when the standings cannot be read", async () => {
    const made = world({ [`/league/${LEAGUE}/rosters`]: new Error("down") });
    const found = await findLeagues(made.fetch, "me_myself");
    expect(
      await problem(readLeague(made.fetch, found.leagues[0] as PeekLeague, found.state, ME)),
    ).toBe("offline");
  });

  it("reads the draft of a league not drafted yet, and no weeks", async () => {
    const made = world({
      [`/user/${ME}/leagues/nfl/2026`]: [league({ status: "pre_draft" })],
      "/draft/333333333333333333": {
        status: "pre_draft",
        type: "auction",
        settings: { teams: 10 },
      },
    });
    const found = await findLeagues(made.fetch, "me_myself");
    const data = await readLeague(made.fetch, found.leagues[0] as PeekLeague, found.state, ME);
    expect(data.draft).toMatchObject({ type: "auction", teams: 10 });
    expect(made.asked.filter((path) => path.includes("/matchups/"))).toEqual([]);
  });
});
