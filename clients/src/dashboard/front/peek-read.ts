/**
 * "See your league" on the front page (docs/CLAIMS.md, the promises table): what the visitor's own browser
 * asks Sleeper's public API, and nothing else. No account, and nothing goes to our server:
 * the front page is the one address allowed to reach Sleeper (`api/web.py`, the draft page's
 * policy). Everything that comes back was typed by strangers or by Sleeper, so each field is
 * checked for its kind here and only ever drawn as text.
 */

export const SLEEPER = "https://api.sleeper.app/v1";
/** One answer may take this long; a phone on a weak signal gets a sentence, not a spinner. */
export const READ_TIMEOUT_MS = 12_000;
/** A league has at most 18 weeks; nobody is asked for more. */
export const MAX_WEEKS = 18;
/** Leagues offered to choose between. */
export const MAX_LEAGUES = 12;

export type Fetch = (
  url: string,
  init: { readonly signal: AbortSignal },
) => Promise<{
  readonly ok: boolean;
  readonly status: number;
  json(): Promise<unknown>;
}>;

export interface PeekUser {
  readonly userId: string;
  readonly name: string;
}

export interface PeekState {
  /** The season leagues are being played in. */
  readonly season: string;
  readonly previousSeason: string;
  /** The NFL week now (0 before the season). */
  readonly week: number;
}

export type LeagueStatus = "pre_draft" | "drafting" | "in_season" | "post_season" | "complete";

export interface PeekLeague {
  readonly leagueId: string;
  readonly name: string;
  readonly season: string;
  readonly status: LeagueStatus;
  readonly teams: number;
  readonly draftId: string | null;
  /** First playoff week (0: none known). */
  readonly playoffStart: number;
  /** The last week whose scores are final (0: none known). */
  readonly lastScored: number;
  readonly bestBall: boolean;
  /** A guillotine league (Sleeper's "Chopped"): the lowest score goes out each week. */
  readonly chopped: boolean;
  /** The champion's roster, once the league is complete. */
  readonly winnerRoster: number | null;
  /** The lineup's spots without the bench: "QB", "RB", "FLEX"... */
  readonly spots: readonly string[];
}

export interface PeekRoster {
  readonly rosterId: number;
  readonly ownerId: string | null;
  readonly coOwners: readonly string[];
  readonly wins: number;
  readonly losses: number;
  readonly ties: number;
  readonly points: number;
  /** What the best lineup each week would have scored, by Sleeper's own count; null if absent. */
  readonly possible: number | null;
  /** Guillotine: the week this team was chopped; null while it is in. */
  readonly out: number | null;
}

export interface PeekManager {
  readonly userId: string;
  readonly name: string;
  readonly teamName: string | null;
  readonly avatar: string | null;
}

export interface PeekEntry {
  readonly rosterId: number;
  readonly matchupId: number | null;
  readonly points: number;
  readonly starters: readonly string[];
  readonly starterPoints: readonly number[];
}

export interface PeekDraft {
  readonly status: string;
  /** "snake", "auction" or "linear". */
  readonly type: string;
  readonly startTime: number | null;
  readonly teams: number | null;
  readonly rounds: number | null;
  /** The visitor's spot, once the order is set. */
  readonly slot: number | null;
}

export interface PeekLeagueData {
  readonly league: PeekLeague;
  readonly rosters: readonly PeekRoster[];
  readonly managers: readonly PeekManager[];
  /** Week number to that week's entries; a week Sleeper has nothing for is missing. */
  readonly weeks: ReadonlyMap<number, readonly PeekEntry[]>;
  readonly draft: PeekDraft | null;
}

export type ReadProblem = "unknown-user" | "offline" | "busy";

export class PeekError extends Error {
  // Written out: the daily check (tests/live/front-peek.ts) runs this file with node, which
  // only removes types and can't turn a constructor's `readonly` into a field.
  readonly problem: ReadProblem;
  constructor(problem: ReadProblem) {
    super(problem);
    this.problem = problem;
  }
}

type Json = Record<string, unknown>;
const obj = (value: unknown): Json | null =>
  typeof value === "object" && value !== null && !Array.isArray(value) ? (value as Json) : null;
const list = (value: unknown): readonly unknown[] => (Array.isArray(value) ? value : []);
const text = (value: unknown, most = 80): string | null =>
  typeof value === "string" && value.trim() !== "" ? value.trim().slice(0, most) : null;
const num = (value: unknown): number | null =>
  typeof value === "number" && Number.isFinite(value) ? value : null;
const whole = (value: unknown): number => Math.max(0, Math.trunc(num(value) ?? 0));
const id = (value: unknown): string | null => {
  const found = typeof value === "number" ? String(value) : text(value, 25);
  return found !== null && /^\d{1,25}$/.test(found) ? found : null;
};

/** One answer from Sleeper as JSON; `null` is Sleeper's way of saying "no such thing". */
async function ask(fetcher: Fetch, path: string): Promise<unknown> {
  const stop = new AbortController();
  const timer = setTimeout(() => stop.abort(), READ_TIMEOUT_MS);
  try {
    const answer = await fetcher(`${SLEEPER}${path}`, { signal: stop.signal });
    if (answer.status === 404) return null;
    if (answer.status === 429 || answer.status >= 500) throw new PeekError("busy");
    if (!answer.ok) throw new PeekError("offline");
    return await answer.json();
  } catch (error) {
    if (error instanceof PeekError) throw error;
    throw new PeekError("offline");
  } finally {
    clearTimeout(timer);
  }
}

export async function readUser(fetcher: Fetch, username: string): Promise<PeekUser> {
  const found = obj(await ask(fetcher, `/user/${encodeURIComponent(username.trim())}`));
  const userId = id(found?.user_id);
  if (found === null || userId === null) throw new PeekError("unknown-user");
  return { userId, name: text(found.display_name, 40) ?? username.trim() };
}

export async function readState(fetcher: Fetch): Promise<PeekState> {
  const found = obj(await ask(fetcher, "/state/nfl"));
  const season = text(found?.league_season, 4) ?? text(found?.season, 4);
  if (found === null || season === null || !/^\d{4}$/.test(season)) throw new PeekError("busy");
  const previous = text(found.previous_season, 4);
  return {
    season,
    previousSeason:
      previous !== null && /^\d{4}$/.test(previous) ? previous : String(Number(season) - 1),
    week: Math.min(MAX_WEEKS, whole(found.week)),
  };
}

const STATUSES: readonly string[] = [
  "pre_draft",
  "drafting",
  "in_season",
  "post_season",
  "complete",
];

export function leagueOf(value: unknown): PeekLeague | null {
  const found = obj(value);
  const leagueId = id(found?.league_id);
  const status = text(found?.status, 20);
  if (found === null || leagueId === null || status === null || !STATUSES.includes(status))
    return null;
  const settings = obj(found.settings) ?? {};
  const winner = num(Number(obj(found.metadata)?.latest_league_winner_roster_id));
  return {
    leagueId,
    name: text(found.name, 60) ?? "Your league",
    season: text(found.season, 4) ?? "",
    status: status as LeagueStatus,
    teams: Math.min(64, whole(found.total_rosters)),
    draftId: id(found.draft_id),
    playoffStart: Math.min(MAX_WEEKS + 1, whole(settings.playoff_week_start)),
    lastScored: Math.min(MAX_WEEKS, whole(settings.last_scored_leg)),
    bestBall: settings.best_ball === 1,
    chopped: settings.type === 3,
    winnerRoster: winner !== null && winner > 0 ? winner : null,
    spots: list(found.roster_positions)
      .map((spot) => text(spot, 12))
      .filter((spot): spot is string => spot !== null && spot !== "BN")
      .slice(0, 30),
  };
}

/** Which league a visitor most likely means: one being played, before one that is over, and
 * last one never drafted (often a test, or a league that fell through). */
const LIVELIEST: readonly LeagueStatus[] = [
  "in_season",
  "post_season",
  "drafting",
  "complete",
  "pre_draft",
];
const place = (league: PeekLeague): number => Math.max(1, LIVELIEST.indexOf(league.status)); // the playoffs count as being played

/** The visitor's leagues of one season, the liveliest first, else in Sleeper's own order. */
export async function readLeagues(
  fetcher: Fetch,
  userId: string,
  season: string,
): Promise<readonly PeekLeague[]> {
  const found = list(await ask(fetcher, `/user/${userId}/leagues/nfl/${season}`));
  return found
    .map(leagueOf)
    .filter((league): league is PeekLeague => league !== null)
    .sort((a, b) => place(a) - place(b))
    .slice(0, MAX_LEAGUES);
}

const hundredths = (wholePart: unknown, decimal: unknown): number =>
  whole(wholePart) + Math.min(99, whole(decimal)) / 100;

export function rosterOf(value: unknown): PeekRoster | null {
  const found = obj(value);
  const rosterId = num(found?.roster_id);
  if (found === null || rosterId === null) return null;
  const settings = obj(found.settings) ?? {};
  return {
    rosterId,
    ownerId: id(found.owner_id),
    coOwners: list(found.co_owners)
      .map(id)
      .filter((owner): owner is string => owner !== null),
    wins: whole(settings.wins),
    losses: whole(settings.losses),
    ties: whole(settings.ties),
    points: hundredths(settings.fpts, settings.fpts_decimal),
    possible: num(settings.ppts) === null ? null : hundredths(settings.ppts, settings.ppts_decimal),
    out: whole(settings.eliminated) || null,
  };
}

export function managerOf(value: unknown): PeekManager | null {
  const found = obj(value);
  const userId = id(found?.user_id);
  if (found === null || userId === null) return null;
  return {
    userId,
    name: text(found.display_name, 40) ?? "A manager",
    teamName: text(obj(found.metadata)?.team_name, 40),
    avatar: text(found.avatar, 64),
  };
}

export function entryOf(value: unknown): PeekEntry | null {
  const found = obj(value);
  const rosterId = num(found?.roster_id);
  if (found === null || rosterId === null) return null;
  const starters = list(found.starters).slice(0, 30);
  const points = list(found.starters_points);
  return {
    rosterId,
    matchupId: num(found.matchup_id),
    points: Math.max(0, num(found.points) ?? 0),
    starters: starters.map((starter) => text(starter, 12) ?? "0"),
    starterPoints: starters.map((_, at) => num(points[at]) ?? 0),
  };
}

export function draftOf(value: unknown, userId: string): PeekDraft | null {
  const found = obj(value);
  if (found === null) return null;
  const settings = obj(found.settings) ?? {};
  const start = num(found.start_time);
  const slot = num(obj(found.draft_order)?.[userId]);
  return {
    status: text(found.status, 20) ?? "",
    type: text(found.type, 20) ?? "snake",
    startTime: start !== null && start > 0 ? start : null,
    teams: num(settings.teams),
    rounds: num(settings.rounds),
    slot: slot !== null && slot >= 1 ? Math.trunc(slot) : null,
  };
}

/** Which weeks to ask for: every week that can hold a score, up to the one being played. */
export function weeksToRead(league: PeekLeague, state: PeekState): readonly number[] {
  if (league.status === "pre_draft" || league.status === "drafting") return [];
  const through =
    league.status === "complete" || league.season !== state.season
      ? Math.max(league.lastScored, league.playoffStart > 0 ? league.playoffStart - 1 : 14)
      : Math.max(state.week, league.lastScored);
  const last = Math.min(MAX_WEEKS, Math.max(1, through));
  return Array.from({ length: last }, (_, at) => at + 1);
}

/** Everything the card needs of one league, asked for at once. A week that fails is left
 * out; the standings and the people must arrive. */
export async function readLeague(
  fetcher: Fetch,
  league: PeekLeague,
  state: PeekState,
  userId: string,
): Promise<PeekLeagueData> {
  const base = `/league/${league.leagueId}`;
  const weekNumbers = weeksToRead(league, state);
  const wantsDraft =
    league.draftId !== null && (league.status === "pre_draft" || league.status === "drafting");
  const [rosters, managers, draft, ...weeks] = await Promise.all([
    ask(fetcher, `${base}/rosters`),
    ask(fetcher, `${base}/users`),
    wantsDraft ? ask(fetcher, `/draft/${league.draftId}`).catch(() => null) : null,
    ...weekNumbers.map((week) => ask(fetcher, `${base}/matchups/${week}`).catch(() => null)),
  ]);
  const byWeek = new Map<number, readonly PeekEntry[]>();
  weekNumbers.forEach((week, at) => {
    const entries = list(weeks[at])
      .map(entryOf)
      .filter((entry): entry is PeekEntry => entry !== null);
    if (entries.length > 0) byWeek.set(week, entries);
  });
  return {
    league,
    rosters: list(rosters)
      .map(rosterOf)
      .filter((roster): roster is PeekRoster => roster !== null),
    managers: list(managers)
      .map(managerOf)
      .filter((manager): manager is PeekManager => manager !== null),
    weeks: byWeek,
    draft: draftOf(draft, userId),
  };
}

export interface PeekFound {
  readonly user: PeekUser;
  readonly state: PeekState;
  /** This season's leagues, or last season's when this one has none yet. */
  readonly leagues: readonly PeekLeague[];
}

/** The visitor and their leagues. From January until a league is renewed, this season has
 * none, and last season's are what there is to see. */
export async function findLeagues(fetcher: Fetch, username: string): Promise<PeekFound> {
  const [user, state] = await Promise.all([readUser(fetcher, username), readState(fetcher)]);
  let leagues = await readLeagues(fetcher, user.userId, state.season);
  if (leagues.length === 0) leagues = await readLeagues(fetcher, user.userId, state.previousSeason);
  return { user, state, leagues };
}
