/**
 * Asks the server what one free player is worth with each player of the roster dropped
 * (`/drops`). Works nothing out.
 */
import type { DropChoicesAnswer } from "../core/api.gen";
import type { Asking } from "./find-player";
import { LOAD_TIMEOUT_MS, request, UNEXPECTED } from "./load";

export type DropsRead =
  | { readonly kind: "ok"; readonly answer: DropChoicesAnswer }
  | { readonly kind: "failed"; readonly message?: string | undefined };

export function dropsPath(asking: Asking, add: string): string {
  const { platform, leagueId, username } = asking;
  const user =
    platform === "sleeper" && username !== null
      ? `user=${encodeURIComponent(username.trim())}&`
      : "";
  const league = `/api/v1/${platform}/leagues/${encodeURIComponent(leagueId)}/drops`;
  return `${league}?${user}add=${encodeURIComponent(add)}`;
}

function isAnswer(body: unknown): body is DropChoicesAnswer {
  const answer = body as Partial<DropChoicesAnswer> | null;
  return Array.isArray(answer?.choices) && Array.isArray(answer.reasons);
}

/** `add`: the player's id. */
export async function loadDrops(asking: Asking, add: string): Promise<DropsRead> {
  const { fetch, serverUrl, token } = asking;
  const got = await request<DropsRead>(
    fetch,
    serverUrl,
    token,
    dropsPath(asking, add),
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
