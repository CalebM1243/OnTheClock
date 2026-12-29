/** `GET` and `PUT /api/v1/plans/{league}`, bounded and never throwing as the board's are. */
import type { PlanOut, PlanRound } from "../../core/api.gen";
import { call, LOAD_TIMEOUT_MS, type BoardFetch, type Result } from "../load";

export interface PlanServer {
  readonly fetch: BoardFetch;
  readonly serverUrl: string;
  readonly token: string;
}

const looksLikePlan = (body: unknown): PlanOut | undefined =>
  Array.isArray((body as PlanOut | null)?.rounds) ? (body as PlanOut) : undefined;

const path = (league: string): string => `/api/v1/plans/${encodeURIComponent(league)}`;

export function loadPlan(server: PlanServer, league: string): Promise<Result<PlanOut>> {
  const { fetch, serverUrl, token } = server;
  return call(fetch, serverUrl, token, path(league), {}, looksLikePlan, LOAD_TIMEOUT_MS);
}

export function savePlan(
  server: PlanServer,
  league: string,
  body: { spot: number | null; rounds: readonly PlanRound[]; base: string | null },
): Promise<Result<PlanOut>> {
  const { fetch, serverUrl, token } = server;
  const init = { method: "PUT" as const, body };
  return call(fetch, serverUrl, token, path(league), init, looksLikePlan, LOAD_TIMEOUT_MS);
}
