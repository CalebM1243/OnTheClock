/** Goals for next season (issue #3049): offered from what the season showed, each with its
 * number, and kept with the account. A goal is the person's own, never advice about a
 * player, and it changes no number. */
import type { Goal, GoalsBody, TransactionCard } from "../core/api.gen";
import { call, LOAD_TIMEOUT_MS, type BoardFetch, type Result } from "../board/load";

export type GoalId = Goal["id"];
type GapTeam = NonNullable<TransactionCard["gap"]>[number];

export const benchOf = (t: GapTeam): number =>
  Object.values(t.could).reduce<number>((sum, v) => sum + (v ?? 0), 0) - t.started;

interface Offer {
  readonly id: GoalId;
  readonly of: (t: GapTeam) => number;
  /** More is worse (points left on the bench). */
  readonly more?: boolean;
  readonly words: (n: number, mine: number) => string;
}

const OFFERS: readonly Offer[] = [
  {
    id: "drafted",
    of: (t) => t.could.drafted ?? 0,
    words: (n) => `Draft better: your picks gave ${n} points less than the league's average`,
  },
  {
    id: "added",
    of: (t) => t.could.added ?? 0,
    words: (n) => `Find better pickups: yours gave ${n} points less than the league's average`,
  },
  {
    id: "traded",
    of: (t) => t.could.traded ?? 0,
    words: (n) => `Trade better: your trades gave ${n} points less than the league's average`,
  },
  {
    id: "lineups",
    of: benchOf,
    more: true,
    words: (_n, mine) => `Start your best lineup: ${mine} points stayed on your bench`,
  },
];

/** Up to three, from the parts where you stood in the lower half, furthest behind first. */
export function offeredGoals(card: TransactionCard | null, team: number): readonly Goal[] {
  const all = card?.gap ?? [];
  const mine = all.find((t) => t.team === team);
  if (mine === undefined) return [];
  const found = OFFERS.flatMap((offer) => {
    const values = all.map(offer.of);
    const own = offer.of(mine);
    const worse = values.filter((v) => (offer.more === true ? v < own : v > own)).length;
    const average = values.reduce((sum, v) => sum + v, 0) / values.length;
    const behind = Math.round(offer.more === true ? own - average : average - own);
    if (worse < all.length / 2 || behind < 1) return [];
    return [{ behind, goal: { id: offer.id, text: offer.words(behind, Math.round(own)) } }];
  });
  return found
    .sort((a, b) => b.behind - a.behind)
    .slice(0, 3)
    .map((f) => f.goal);
}

export interface GoalServer {
  readonly fetch: BoardFetch;
  readonly serverUrl: string;
  readonly token: string;
}

const looks = (body: unknown): GoalsBody | undefined =>
  Array.isArray((body as GoalsBody | null)?.goals) ? (body as GoalsBody) : undefined;

const path = (league: string): string => `/api/v1/goals/${encodeURIComponent(league)}`;

export function loadGoals(server: GoalServer, league: string): Promise<Result<GoalsBody>> {
  const { fetch, serverUrl, token } = server;
  return call(fetch, serverUrl, token, path(league), {}, looks, LOAD_TIMEOUT_MS);
}

export function saveGoals(
  server: GoalServer,
  league: string,
  body: GoalsBody,
): Promise<Result<GoalsBody>> {
  const { fetch, serverUrl, token } = server;
  const init = { method: "PUT" as const, body };
  return call(fetch, serverUrl, token, path(league), init, looks, LOAD_TIMEOUT_MS);
}

/** A renewed Sleeper league has a new number: its goals move with it. Never throws. */
export async function moveGoals(server: GoalServer, from: string, to: string): Promise<void> {
  const old = await loadGoals(server, from);
  if (old.kind !== "ok" || old.value.goals.length === 0) return;
  const put = await saveGoals(server, to, old.value);
  if (put.kind === "ok") await saveGoals(server, from, { season: null, goals: [] });
}
