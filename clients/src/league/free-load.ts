/**
 * Asks the server for a league's free players to browse (`/free`): the best at one
 * position, or a few of each, with what each adds to the person's team. Works nothing out.
 */
import type { FreePlayersAnswer } from "../core/api.gen";
import type { Asking } from "./find-player";
import { LOAD_TIMEOUT_MS, request, UNEXPECTED } from "./load";

export type FreePosition = NonNullable<FreePlayersAnswer["position"]>;

export type FreeRead =
  | { readonly kind: "ok"; readonly answer: FreePlayersAnswer }
  | { readonly kind: "failed"; readonly message?: string | undefined };

export function freePath(asking: Asking, position: FreePosition | null): string {
  const { platform, leagueId, username } = asking;
  const query = [
    platform === "sleeper" && username !== null
      ? `user=${encodeURIComponent(username.trim())}`
      : "",
    position === null ? "" : `position=${position}`,
  ].filter((part) => part !== "");
  const league = `/api/v1/${platform}/leagues/${encodeURIComponent(leagueId)}/free`;
  return query.length === 0 ? league : `${league}?${query.join("&")}`;
}

function isAnswer(body: unknown): body is FreePlayersAnswer {
  const answer = body as Partial<FreePlayersAnswer> | null;
  return Array.isArray(answer?.players) && Array.isArray(answer.positions);
}

export async function loadFree(asking: Asking, position: FreePosition | null): Promise<FreeRead> {
  const { fetch, serverUrl, token } = asking;
  const got = await request<FreeRead>(
    fetch,
    serverUrl,
    token,
    freePath(asking, position),
    async (answer) => {
      const body: unknown = await answer.json().catch(() => null);
      if (answer.status === 200 && isAnswer(body)) return { kind: "ok", answer: body };
      return { kind: "failed", message: answer.status === 200 ? UNEXPECTED : undefined };
    },
    LOAD_TIMEOUT_MS,
  );
  if (got.kind === "ok" || got.kind === "failed") return got;
  return { kind: "failed", message: got.kind === "needs-key" ? undefined : got.message };
}
