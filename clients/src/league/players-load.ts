/**
 * Asks the server for every player of a league (`/players`, issue #2008), fifty at a time,
 * filtered and sorted there. Works nothing out.
 */
import type { PlayerListOut } from "../core/api.gen";
import type { Asking } from "./find-player";
import { LOAD_TIMEOUT_MS, request, UNEXPECTED, notReady } from "./load";

export type ListPosition = "QB" | "RB" | "WR" | "TE" | "K" | "DEF";
export type Over = "season" | "4" | "1";
export type UseSort =
  | "snaps"
  | "touches"
  | "targets"
  | "carries"
  | "near_goal"
  | "catches"
  | "yards"
  | "touchdowns"
  | "passes"
  | "pass_yards"
  | "pass_touchdowns"
  | "interceptions";
export type ListSort =
  | "points"
  | "per_game"
  | "ahead"
  | "name"
  | "games"
  | "last"
  | "owned"
  | "started"
  | "change"
  | "bye"
  | "opponent"
  | UseSort;

/** The columns that start from the smallest; every other starts from the most. */
export const LEAST_FIRST: ReadonlySet<ListSort> = new Set<ListSort>(["name", "bye", "opponent"]);

/** What is asked for: the choices on the page. */
export interface Choices {
  readonly position: ListPosition | null;
  readonly freeOnly: boolean;
  readonly over: Over;
  readonly sort: ListSort;
  /** Fantasy points, or what each player was given to do. */
  readonly show: "points" | "use";
  /** The person chose the sort by a column's heading: it is kept as it is. */
  readonly picked?: boolean;
  /** The sorted column's usual direction turned round. */
  readonly flipped?: boolean;
  /** A table wide enough for points and use side by side: both are asked for. */
  readonly all?: boolean;
}

export type ListRead =
  | { readonly kind: "ok"; readonly answer: PlayerListOut }
  /** The league can't be read right now; the server's words say why. */
  | { readonly kind: "closed"; readonly message: string }
  | { readonly kind: "failed"; readonly message?: string | undefined };

export function listPath(asking: Asking, choices: Choices, page: number): string {
  const { platform, leagueId, username } = asking;
  const query = [
    platform === "sleeper" && username !== null
      ? `user=${encodeURIComponent(username.trim())}`
      : "",
    choices.position === null ? "" : `position=${choices.position}`,
    choices.freeOnly ? "who=free" : "",
    `over=${choices.over}`,
    `sort=${choices.sort}`,
    choices.all === true ? "show=all" : choices.show === "use" ? "show=use" : "",
    choices.flipped === true ? "reverse=true" : "",
    `page=${page}`,
  ].filter((part) => part !== "");
  return `/api/v1/${platform}/leagues/${encodeURIComponent(leagueId)}/players?${query.join("&")}`;
}

const isAnswer = (body: unknown): body is PlayerListOut =>
  Array.isArray((body as Partial<PlayerListOut> | null)?.players);

export async function loadList(asking: Asking, choices: Choices, page: number): Promise<ListRead> {
  const { fetch, serverUrl, token } = asking;
  const got = await request<ListRead>(
    fetch,
    serverUrl,
    token,
    listPath(asking, choices, page),
    async (answer) => {
      const body: unknown = await answer.json().catch(() => null);
      if (answer.status === 200 && isAnswer(body)) return { kind: "ok", answer: body };
      const detail = (body as { detail?: unknown } | null)?.detail;
      // A 409 is said as every other League page says it.
      if (answer.status === 409) return { kind: "closed", message: notReady(body).message };
      if (answer.status === 404 && typeof detail === "string") {
        return { kind: "closed", message: detail };
      }
      return { kind: "failed", message: answer.status === 200 ? UNEXPECTED : undefined };
    },
    LOAD_TIMEOUT_MS,
  );
  if (got.kind === "ok" || got.kind === "failed" || got.kind === "closed") return got;
  return { kind: "failed", message: got.kind === "needs-key" ? undefined : got.message };
}
