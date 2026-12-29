/** The short season's made-up football, league and checks (tests/season). The run itself
 * (a real browser and server) is `npm run test:season`. */
import { describe, expect, it } from "vitest";

import { checkFixed, checkKnown, faultsOnPage, FIXED, isFaultStatus, KNOWN } from "./season/checks";
import { DRAFT_AT, TEAMS, weekAt } from "./season/league";
import { makeNfl, TEAMS as NFL_TEAMS, WEEKS } from "./season/nfl";
import { LEAGUE_ID, Sleeper, USERNAME } from "./season/sleeper";

const nfl = makeNfl();
const at = (iso: string) => Date.parse(iso);

describe("the made-up football", () => {
  it("is the same every time", () => {
    expect([...makeNfl().players.values()]).toEqual([...nfl.players.values()]);
    expect(makeNfl().games).toEqual(nfl.games);
  });

  it("has 32 teams with one bye each and about 350 players", () => {
    expect(NFL_TEAMS).toHaveLength(32);
    for (const team of NFL_TEAMS) {
      const played = nfl.games.filter((game) => game.home === team || game.away === team);
      expect(new Set(played.map((game) => game.week)).size, team).toBe(WEEKS - 1);
      expect(played, team).toHaveLength(WEEKS - 1);
    }
    expect(nfl.players.size).toBeGreaterThan(300);
    expect(nfl.players.size).toBeLessThan(400);
  });
});

describe("the made-up league", () => {
  const sleeper = new Sleeper(nfl);
  const get = (path: string, when: number) => sleeper.answer(path, when) as Record<string, unknown>;

  it("drafts after draft night and then plays to a champion", () => {
    expect(get(`/v1/league/${LEAGUE_ID}`, DRAFT_AT - 1000).status).toBe("pre_draft");
    expect(get(`/v1/league/${LEAGUE_ID}`, at("2027-10-10T16:00:00Z")).status).toBe("in_season");
    expect(sleeper.league.picks).toHaveLength(TEAMS * 15);
    expect(new Set(sleeper.league.picks).size).toBe(TEAMS * 15);
    const done = get(`/v1/league/${LEAGUE_ID}`, at("2028-01-05T16:00:00Z"));
    expect(done.status).toBe("complete");
    expect(done.metadata).toHaveProperty("latest_league_winner_roster_id");
  });

  it("moves with the clock: the week turns on Tuesday", () => {
    expect(weekAt(nfl, at("2027-09-13T12:00:00Z"))).toBe(1);
    expect(weekAt(nfl, at("2027-09-14T12:00:00Z"))).toBe(2);
  });

  it("answers each page's requests, and says when it has none", () => {
    const when = at("2027-11-14T17:00:00Z");
    const paths = [
      "/v1/state/nfl",
      "/v1/players/nfl",
      `/v1/user/${USERNAME}`,
      `/v1/league/${LEAGUE_ID}/rosters`,
      `/v1/league/${LEAGUE_ID}/matchups/10`,
      `/v1/league/${LEAGUE_ID}/transactions/9`,
      "/projections/nfl/2027/10",
      "/stats/nfl/2027/9",
    ];
    for (const path of paths) expect(sleeper.answer(path, when), path).toBeTruthy();
    expect(sleeper.answer("/v1/nope", when)).toBeUndefined();
    expect(sleeper.gamesCsv(when).split("\n").length).toBeGreaterThan(250);
  });
});

describe("the short season's checks", () => {
  const page = { moment: "week 1", tab: "This week", sidewaysPixels: 0 };

  it("pass a good page and fail a broken value, sideways scroll or the wrong time of year", () => {
    expect(faultsOnPage({ ...page, text: "Do now, week 1", expect: /week 1\b/i })).toEqual([]);
    expect(faultsOnPage({ ...page, text: "undefined points" })).toHaveLength(1);
    expect(faultsOnPage({ ...page, text: "ok", sidewaysPixels: 4 })).toHaveLength(1);
    expect(faultsOnPage({ ...page, text: "Do now, week 2", expect: /week 1\b/i })).toHaveLength(1);
  });

  it("count 4xx and 5xx answers, but not a planned 409", () => {
    expect([200, 303, 409].filter(isFaultStatus)).toEqual([]);
    expect([401, 404, 500].filter(isFaultStatus)).toHaveLength(3);
  });

  it("report a known fault while it is there, and fail once it is gone", () => {
    for (const known of [...KNOWN, ...FIXED]) expect(known.issue).toBeGreaterThan(0);
    const known = { issue: 7, moment: "m", path: "/", pattern: /stale/, says: "it is stale" };
    expect(checkKnown(known, "a stale page").still).toContain("#7");
    expect(checkKnown(known, "Week 18").fault).toContain("remove its line");
  });

  it("fail when a fixed fault comes back", () => {
    const [countdown] = FIXED;
    if (countdown === undefined) throw new Error("no fixed fault listed");
    expect(checkFixed(countdown, "Get ready: 4 things left")).toContain("#1315 is back");
    expect(checkFixed(countdown, "Week 18")).toBeUndefined();
  });

  it("fail when a finished league stops offering this year's one (#1313)", () => {
    const renewed = FIXED.find((entry) => entry.issue === 1313);
    if (renewed === undefined) throw new Error("#1313 is not listed as fixed");
    expect(checkFixed(renewed, "This season is over\nSee the season recap")).toContain("#1313");
    const offered = "This season is over\nSunday Crew has a new season\nGo to this year's league";
    expect(checkFixed(renewed, offered)).toBeUndefined();
  });
});
