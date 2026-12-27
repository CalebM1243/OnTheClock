/** A made-up Sleeper for the "See your league" tests: answers by address, as Sleeper gives them. */
import type { Fetch } from "../src/dashboard/front/peek-read";

export const ME = "111111111111111111";
export const LEAGUE = "222222222222222222";

export interface World {
  readonly routes: Record<string, unknown>;
  readonly asked: string[];
  readonly fetch: Fetch;
}

/** Scores by week for four teams; team 1 is the visitor's. Pairs: 1 v 2 and 3 v 4. */
export const SCORES: readonly (readonly number[])[] = [
  [120, 100, 90, 80],
  [70, 100, 60, 50],
  [130, 131, 60, 50],
  [110, 90, 150, 50],
  [95, 95, 60, 50],
];

export function league(over: Record<string, unknown> = {}): Record<string, unknown> {
  return {
    league_id: LEAGUE,
    name: "Test League",
    season: "2026",
    status: "in_season",
    total_rosters: 4,
    draft_id: "333333333333333333",
    settings: { playoff_week_start: 15, last_scored_leg: 5, best_ball: 0 },
    roster_positions: ["QB", "RB", "SUPER_FLEX", "DEF", "BN", "BN"],
    ...over,
  };
}

export function rosters(): Record<string, unknown>[] {
  const made = [
    { wins: 2, losses: 2, ties: 1, fpts: 525, fpts_decimal: 0, ppts: 600, ppts_decimal: 50 },
    { wins: 2, losses: 2, ties: 1, fpts: 516, fpts_decimal: 0, ppts: 560, ppts_decimal: 0 },
    { wins: 4, losses: 1, ties: 0, fpts: 420, fpts_decimal: 0, ppts: 440, ppts_decimal: 0 },
    { wins: 1, losses: 4, ties: 0, fpts: 280, fpts_decimal: 0, ppts: 300, ppts_decimal: 0 },
  ];
  return made.map((settings, at) => ({
    roster_id: at + 1,
    owner_id: at === 0 ? ME : `99999999999999999${at}`,
    co_owners: null,
    settings,
  }));
}

export function users(): Record<string, unknown>[] {
  return [
    {
      user_id: ME,
      display_name: "me_myself",
      avatar: "abc123",
      metadata: { team_name: "My Team" },
    },
    { user_id: "999999999999999991", display_name: "second", avatar: null, metadata: null },
    { user_id: "999999999999999992", display_name: "third", avatar: null, metadata: {} },
    { user_id: "999999999999999993", display_name: "fourth", avatar: null },
  ];
}

export function matchups(week: number, scores = SCORES[week - 1]): Record<string, unknown>[] {
  return (scores ?? [0, 0, 0, 0]).map((points, at) => ({
    roster_id: at + 1,
    matchup_id: at < 2 ? 1 : 2,
    points,
    starters: ["4046", "0", "6794", "BUF"],
    starters_points: [points / 2, 0, points / 4, points / 4],
  }));
}

/** A Sleeper in week 6 of 2026 with one league of five finished weeks. */
export function world(over: Record<string, unknown> = {}): World {
  const routes: Record<string, unknown> = {
    "/user/me_myself": { user_id: ME, display_name: "me_myself" },
    "/state/nfl": { season: "2026", league_season: "2026", previous_season: "2025", week: 6 },
    [`/user/${ME}/leagues/nfl/2026`]: [league()],
    [`/user/${ME}/leagues/nfl/2025`]: [],
    [`/league/${LEAGUE}/rosters`]: rosters(),
    [`/league/${LEAGUE}/users`]: users(),
    ...Object.fromEntries(
      [1, 2, 3, 4, 5].map((w) => [`/league/${LEAGUE}/matchups/${w}`, matchups(w)]),
    ),
    [`/league/${LEAGUE}/matchups/6`]: matchups(6, [40, 30, 0, 0]),
    ...over,
  };
  const asked: string[] = [];
  const fetch: Fetch = (url) => {
    const path = url.replace("https://api.sleeper.app/v1", "");
    asked.push(path);
    const answer = routes[path];
    if (answer instanceof Error) return Promise.reject(answer);
    if (typeof answer === "number")
      return Promise.resolve({ ok: false, status: answer, json: () => Promise.resolve(null) });
    return Promise.resolve({
      ok: true,
      status: 200,
      json: () => Promise.resolve(answer === undefined ? null : answer),
    });
  };
  return { routes, asked, fetch };
}
