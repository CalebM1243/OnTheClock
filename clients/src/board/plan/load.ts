/** `GET` and `PUT /api/v1/plans/{league}`, bounded and never throwing as the board's are. */
import type { PlanIn, PlanOut, PlanRound } from "../../core/api.gen";
import { call, LOAD_TIMEOUT_MS, type BoardFetch, type Result } from "../load";
import { planKey } from "./model";

export interface PlanServer {
  readonly fetch: BoardFetch;
  readonly serverUrl: string;
  readonly token: string;
}

/** A plan filled from a practice draft used to hold bare ids (#3216): each player gets his
 * key, and one who is then in a round twice is kept once, with whatever either knew. */
function mended(round: PlanRound): PlanRound {
  if (round.players === undefined) return round;
  type Held = NonNullable<PlanRound["players"]>[number];
  const players = new Map<string, Held>();
  for (const player of round.players) {
    const playerId = planKey(player.playerId);
    const first = players.get(playerId);
    players.set(
      playerId,
      first === undefined
        ? { ...player, playerId }
        : { ...first, team: first.team ?? player.team ?? null },
    );
  }
  return { ...round, players: [...players.values()] };
}

const looksLikePlan = (body: unknown): PlanOut | undefined => {
  const plan = body as PlanOut | null;
  if (!Array.isArray(plan?.rounds)) return undefined;
  return { ...plan, rounds: plan.rounds.map(mended) };
};

const path = (league: string): string => `/api/v1/plans/${encodeURIComponent(league)}`;

export function loadPlan(server: PlanServer, league: string): Promise<Result<PlanOut>> {
  const { fetch, serverUrl, token } = server;
  return call(fetch, serverUrl, token, path(league), {}, looksLikePlan, LOAD_TIMEOUT_MS);
}

export function savePlan(
  server: PlanServer,
  league: string,
  body: PlanIn,
): Promise<Result<PlanOut>> {
  const { fetch, serverUrl, token } = server;
  const init = { method: "PUT" as const, body };
  return call(fetch, serverUrl, token, path(league), init, looksLikePlan, LOAD_TIMEOUT_MS);
}
