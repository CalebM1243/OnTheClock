/**
 * Asks the server about one player by name: who he is and where he is in this league
 * (`/player`, issue #1604). It suggests nobody and works nothing out.
 */
import type { PlayerAnswer } from "../core/api.gen";
import type { Platform } from "./choice";
import { LOAD_TIMEOUT_MS, request, UNEXPECTED, type LeagueFetch } from "./load";

/** One of several players a name fits. */
export interface Choice {
  readonly playerId: string;
  readonly name: string;
  readonly position: string | null;
  readonly team: string | null;
}

export type Found =
  | { readonly kind: "one"; readonly answer: PlayerAnswer }
  | { readonly kind: "several"; readonly choices: readonly Choice[] }
  | { readonly kind: "nobody" }
  | { readonly kind: "failed"; readonly message?: string | undefined };

export interface Asking {
  readonly fetch: LeagueFetch;
  readonly serverUrl: string;
  readonly token: string;
  readonly platform: Platform;
  readonly leagueId: string;
  /** A Sleeper username; the other sites know who is asking. */
  readonly username: string | null;
}

/** The server's words for a name nobody has; its other 404s are about the league. */
const NOBODY = "No player in ";

function playerPath({ platform, leagueId, username }: Asking, name: string): string {
  const user =
    platform === "sleeper" && username !== null
      ? `user=${encodeURIComponent(username.trim())}&`
      : "";
  const league = `/api/v1/${platform}/leagues/${encodeURIComponent(leagueId)}`;
  return `${league}/player?${user}name=${encodeURIComponent(name)}`;
}

async function readFound(answer: {
  readonly status: number;
  readonly json: () => Promise<unknown>;
}): Promise<Found> {
  const body = (await answer.json().catch(() => null)) as {
    readonly player?: unknown;
    readonly detail?: unknown;
  } | null;
  if (answer.status === 200 && body?.player !== undefined)
    return { kind: "one", answer: body as unknown as PlayerAnswer };
  const detail = body?.detail;
  if (answer.status === 404 && typeof detail === "string" && detail.startsWith(NOBODY))
    return { kind: "nobody" };
  const choices = (detail as { readonly choices?: readonly Choice[] } | null)?.choices;
  if (answer.status === 422 && choices !== undefined) return { kind: "several", choices };
  return { kind: "failed", message: answer.status === 200 ? UNEXPECTED : undefined };
}

export async function findPlayer(asking: Asking, name: string): Promise<Found> {
  const { fetch, serverUrl, token } = asking;
  const got = await request<Found>(
    fetch,
    serverUrl,
    token,
    playerPath(asking, name),
    readFound,
    LOAD_TIMEOUT_MS,
  );
  if (got.kind === "problem" || got.kind === "stale") {
    return { kind: "failed", message: got.message };
  }
  if (got.kind === "needs-key") return { kind: "failed" };
  return got;
}
