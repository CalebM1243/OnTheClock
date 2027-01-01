import { describe, expect, it } from "vitest";

import {
  allPlayRecords,
  finishedWeeks,
  MIN_WEEKS_FOR_LUCK,
  rosterOfUser,
  seasonFacts,
} from "../src/dashboard/front/peek-facts";
import {
  findLeagues,
  readLeague,
  type PeekLeague,
  type PeekLeagueData,
  type PeekState,
} from "../src/dashboard/front/peek-read";
import { sampleLeague, SAMPLE_STATE, SAMPLE_USER } from "../src/dashboard/front/peek-sample";
import { LEAGUE, league, matchups, ME, rosters, world } from "./peek-kit";

async function read(
  over: Record<string, unknown> = {},
): Promise<{ data: PeekLeagueData; state: PeekState }> {
  const made = world(over);
  const found = await findLeagues(made.fetch, "me_myself");
  const data = await readLeague(made.fetch, found.leagues[0] as PeekLeague, found.state, ME);
  return { data, state: found.state };
}

const leaguesAt = `/user/${ME}/leagues/nfl/2026`;

describe("a season's facts", () => {
  it("places the team by wins, then points, and ranks its points", async () => {
    const { data, state } = await read();
    const facts = seasonFacts(data, state, ME);
    // 2-2-1 like team 2, but with more points; team 3 is 4-1.
    expect(facts).toMatchObject({
      place: 2,
      teams: 4,
      wins: 2,
      losses: 2,
      ties: 1,
      pointsRank: 1,
      points: 525,
    });
    expect(facts?.me).toEqual({ name: "My Team", avatar: "abc123" });
  });

  it("counts the record against every team each finished week, and what the schedule did", async () => {
    const { data, state } = await read();
    const facts = seasonFacts(data, state, ME);
    expect(facts?.allPlay).toMatchObject({ wins: 11, losses: 3, ties: 1, rank: 1 });
    // Won 2.5 of 5; scoring alone expects 11.5/15 of 5 = 3.83.
    expect(facts?.allPlay?.luck).toBeCloseTo(2.5 - (11.5 / 15) * 5, 6);
  });

  it("lists every team's schedule luck, the luckiest first, and it adds up to nothing", async () => {
    const { data, state } = await read();
    const table = seasonFacts(data, state, ME)?.table ?? [];
    expect(table).toHaveLength(4);
    const lucks = table.map((row) => row.luck);
    expect([...lucks].sort((a, b) => b - a)).toEqual(lucks);
    // What the schedule gave one team it took from another.
    expect(lucks.reduce((sum, luck) => sum + luck, 0)).toBeCloseTo(0, 6);
    const mine = table.filter((row) => row.mine);
    expect(mine).toHaveLength(1);
    expect(mine[0]).toMatchObject({ userId: ME, wins: 2, losses: 2, ties: 1 });
    expect(mine[0]?.luck).toBeCloseTo(2.5 - (11.5 / 15) * 5, 6);
    expect(mine[0]?.team).toEqual({ name: "My Team", avatar: "abc123" });
    // Shown for another team, the same table marks that team instead.
    const theirs = seasonFacts(data, state, "999999999999999992")?.table ?? [];
    expect(theirs.map((row) => row.luck)).toEqual(lucks);
    expect(theirs.find((row) => row.mine)?.userId).toBe("999999999999999992");
  });

  it("has no luck table before there are enough weeks, or in a league of two", async () => {
    const early = await read({
      [`/league/${LEAGUE}/matchups/4`]: [],
      [`/league/${LEAGUE}/matchups/5`]: [],
    });
    expect(seasonFacts(early.data, early.state, ME)?.table).toEqual([]);
    const two = await read({ [`/league/${LEAGUE}/rosters`]: rosters().slice(0, 2) });
    expect(seasonFacts(two.data, two.state, ME)?.table).toEqual([]);
  });

  it("keeps a team without a manager in the table, untappable", async () => {
    const orphan = rosters().map((roster, at) =>
      at === 3 ? { ...roster, owner_id: null } : roster,
    );
    const { data, state } = await read({ [`/league/${LEAGUE}/rosters`]: orphan });
    const row = seasonFacts(data, state, ME)?.table.find((one) => one.rosterId === 4);
    expect(row).toMatchObject({ userId: null, team: { name: "A team", avatar: null } });
  });

  it("leaves the week being played out of the finished weeks", async () => {
    const { data, state } = await read();
    expect(finishedWeeks(data, state)).toEqual([1, 2, 3, 4, 5]);
    expect(seasonFacts(data, state, ME)?.weeks.map((week) => week.result)).toEqual([
      "won",
      "lost",
      "lost",
      "won",
      "tied",
    ]);
  });

  it("counts a week as finished once the calendar is past it, even if Sleeper has not said so", async () => {
    const { data, state } = await read({
      [leaguesAt]: [league({ settings: { playoff_week_start: 15, last_scored_leg: 0 } })],
    });
    expect(finishedWeeks(data, state)).toEqual([1, 2, 3, 4, 5]);
  });

  it("leaves playoff weeks and weeks without a score out", async () => {
    const { data, state } = await read({
      [leaguesAt]: [
        league({ status: "complete", settings: { playoff_week_start: 4, last_scored_leg: 5 } }),
      ],
      [`/league/${LEAGUE}/matchups/2`]: matchups(2, [0, 0, 0, 0]),
    });
    expect(finishedWeeks(data, state)).toEqual([1, 3]);
    // Two weeks say nothing about a schedule.
    expect(2).toBeLessThan(MIN_WEEKS_FOR_LUCK);
    expect(seasonFacts(data, state, ME)?.allPlay).toBeNull();
  });

  it("names the best week and how often the team had the league's top score", async () => {
    const { data, state } = await read();
    const facts = seasonFacts(data, state, ME);
    expect(facts?.best).toMatchObject({ week: 3, points: 130, against: 131 });
    // Week 1 outright, week 5 shared.
    expect(facts?.topScores).toBe(2);
  });

  it("says what was left on the bench beside the league's average", async () => {
    const { data, state } = await read();
    const bench = seasonFacts(data, state, ME)?.bench;
    expect(bench?.left).toBeCloseTo(75.5, 6);
    expect(bench?.leagueAverage).toBeCloseTo((75.5 + 44 + 20 + 20) / 4, 6);
  });

  it("says who is still in a guillotine league, which has no record", async () => {
    const cut = rosters().map((roster, at) => {
      const settings = roster.settings as Record<string, number>;
      return at < 2 ? roster : { ...roster, settings: { ...settings, eliminated: at + 1 } };
    });
    const made = {
      [leaguesAt]: [league({ settings: { type: 3, last_scored_leg: 5 } })],
      [`/league/${LEAGUE}/rosters`]: cut,
    };
    const { data, state } = await read(made);
    expect(seasonFacts(data, state, ME)?.chopped).toEqual({ outWeek: null, left: 2 });
    const third = "999999999999999992";
    expect(seasonFacts(data, state, third)?.chopped).toEqual({ outWeek: 3, left: 2 });
    const plain = await read();
    expect(seasonFacts(plain.data, plain.state, ME)?.chopped).toBeNull();
  });

  it("says nothing of the bench in best ball, or where Sleeper does not count it", async () => {
    const bestBall = await read({
      [leaguesAt]: [
        league({ settings: { playoff_week_start: 15, last_scored_leg: 5, best_ball: 1 } }),
      ],
    });
    expect(seasonFacts(bestBall.data, bestBall.state, ME)?.bench).toBeNull();
    const flat = rosters().map((roster) => {
      const settings = roster.settings as Record<string, number>;
      return { ...roster, settings: { ...settings, ppts: settings.fpts, ppts_decimal: 0 } };
    });
    const uncounted = await read({ [`/league/${LEAGUE}/rosters`]: flat });
    expect(seasonFacts(uncounted.data, uncounted.state, ME)?.bench).toBeNull();
    const missing = rosters().map((roster) => {
      const { ppts: _ppts, ...settings } = roster.settings as Record<string, number>;
      return { ...roster, settings };
    });
    const none = await read({ [`/league/${LEAGUE}/rosters`]: missing });
    expect(seasonFacts(none.data, none.state, ME)?.bench).toBeNull();
  });

  it("shows this week's game with the starters in their spots", async () => {
    const { data, state } = await read();
    const now = seasonFacts(data, state, ME)?.now;
    expect(now).toMatchObject({ week: 6, playoffs: false, mine: 40, theirs: 30, waiting: false });
    expect(now?.opponent.name).toBe("second");
    // The empty spot ("0") is left out; the others keep their own spot's name.
    expect(now?.starters).toEqual([
      { id: "4046", spot: "QB", points: 20 },
      { id: "6794", spot: "SUPER_FLEX", points: 10 },
      { id: "BUF", spot: "DEF", points: 10 },
    ]);
  });

  it("calls the game a playoff game from the first playoff week", async () => {
    const { data, state } = await read({
      [leaguesAt]: [
        league({ status: "post_season", settings: { playoff_week_start: 6, last_scored_leg: 5 } }),
      ],
    });
    expect(seasonFacts(data, state, ME)?.now?.playoffs).toBe(true);
  });

  it("shows no game for a finished league, a past season, or a week off", async () => {
    const done = await read({ [leaguesAt]: [league({ status: "complete" })] });
    expect(seasonFacts(done.data, done.state, ME)?.now).toBeNull();
    const off = await read({
      [`/league/${LEAGUE}/matchups/6`]: matchups(6).map((entry) => ({
        ...entry,
        matchup_id: null,
      })),
    });
    expect(seasonFacts(off.data, off.state, ME)?.now).toBeNull();
    const past = await read({
      [leaguesAt]: [],
      [`/user/${ME}/leagues/nfl/2025`]: [league({ season: "2025", status: "complete" })],
    });
    expect(seasonFacts(past.data, past.state, ME)?.now).toBeNull();
  });

  it("knows the champion", async () => {
    const { data, state } = await read({
      [leaguesAt]: [
        league({ status: "complete", metadata: { latest_league_winner_roster_id: "1" } }),
      ],
    });
    expect(seasonFacts(data, state, ME)?.champion).toBe(true);
    const other = await read({
      [leaguesAt]: [
        league({ status: "complete", metadata: { latest_league_winner_roster_id: "3" } }),
      ],
    });
    expect(seasonFacts(other.data, other.state, ME)?.champion).toBe(false);
  });

  it("finds a shared team, and says so when the visitor has none", async () => {
    const shared = rosters().map((roster, at) =>
      at === 2
        ? { ...roster, co_owners: [ME] }
        : at === 0
          ? { ...roster, owner_id: "999999999999999990" }
          : roster,
    );
    const { data, state } = await read({ [`/league/${LEAGUE}/rosters`]: shared });
    expect(rosterOfUser(data.rosters, ME)?.rosterId).toBe(3);
    expect(seasonFacts(data, state, ME)?.wins).toBe(4);
    expect(seasonFacts(data, state, "123456789012345678")).toBeNull();
  });

  it("survives a league with no weeks at all", async () => {
    const empty = Object.fromEntries(
      [1, 2, 3, 4, 5, 6].map((w) => [`/league/${LEAGUE}/matchups/${w}`, []]),
    );
    const { data, state } = await read(empty);
    expect(seasonFacts(data, state, ME)).toMatchObject({
      weeks: [],
      best: null,
      allPlay: null,
      now: null,
      topScores: 0,
    });
  });

  it("counts all-play only among teams that played that week", async () => {
    const { data } = await read({
      [`/league/${LEAGUE}/matchups/1`]: matchups(1).map((entry, at) =>
        at === 3 ? { ...entry, matchup_id: null } : entry,
      ),
    });
    expect(allPlayRecords(data, [1]).get(1)).toEqual({ wins: 2, losses: 0, ties: 0 });
    expect(allPlayRecords(data, [1]).has(4)).toBe(false);
  });
});

describe("the sample league", () => {
  it("is the same every time and has a story to tell", () => {
    expect(sampleLeague()).toEqual(sampleLeague());
    const facts = seasonFacts(sampleLeague(), SAMPLE_STATE, SAMPLE_USER.userId);
    expect(facts).toMatchObject({ teams: 12, place: 6, wins: 4, losses: 5, pointsRank: 1 });
    expect(facts?.allPlay?.luck).toBeLessThan(-2);
    expect(facts?.weeks).toHaveLength(9);
    expect(facts?.now?.week).toBe(10);
  });

  it("pairs every team with one other each week, and its standings add up", () => {
    const data = sampleLeague();
    for (const entries of data.weeks.values()) {
      const pairs = new Map<number, number>();
      for (const entry of entries)
        pairs.set(entry.matchupId ?? -1, (pairs.get(entry.matchupId ?? -1) ?? 0) + 1);
      expect([...pairs.values()]).toEqual([2, 2, 2, 2, 2, 2]);
    }
    expect(data.rosters.reduce((sum, roster) => sum + roster.wins, 0)).toBe(
      data.rosters.reduce((sum, roster) => sum + roster.losses, 0),
    );
    for (const roster of data.rosters) expect(roster.wins + roster.losses).toBe(9);
  });
});
