/** The grid's one read: the chosen league's, or every club in standard scoring. */
import type { StreamersAnswer } from "../core/api.gen";
import { chosenLeague } from "../league/choice";
import { chosenEspnLeague } from "../league/espn-choice";
import {
  type Failure,
  type LeagueFetch,
  loadPlatform,
  notReady,
  type Platform,
  request,
} from "../league/load";
import type { TextStore } from "../dashboard/remembered";
import type { Spot } from "./grid";

const LOAD_MS = 30_000;

export type Loaded =
  | { readonly kind: "ok"; readonly answer: StreamersAnswer }
  /** Not a failure: the season is over or not begun (the server's own sentence). */
  | { readonly kind: "closed"; readonly message: string }
  | Failure;

/** The path for the league this browser last looked at; without one (or with a Yahoo
 * league, which has no rosters here) the clubs on their own. */
export function streamersPath(storage: TextStore, spot: Spot): string {
  const platform: Platform = loadPlatform(storage);
  const all = `/api/v1/streamers?position=${spot}`;
  if (platform === "yahoo") return all;
  if (platform === "espn") {
    const id = chosenEspnLeague(storage);
    return id === null ? all : `/api/v1/espn/leagues/${id}/streamers?position=${spot}`;
  }
  const chosen = chosenLeague(storage, platform);
  if (chosen === null) return all;
  const user = encodeURIComponent(chosen.username);
  return `/api/v1/sleeper/leagues/${encodeURIComponent(chosen.leagueId)}/streamers?user=${user}&position=${spot}`;
}

const looksRight = (body: unknown): body is StreamersAnswer => {
  const value = body as { rows?: unknown; weeks?: unknown } | null;
  return Array.isArray(value?.rows) && Array.isArray(value?.weeks);
};

export function loadStreamers(
  fetch: LeagueFetch,
  serverUrl: string,
  token: string,
  path: string,
): Promise<Loaded> {
  return request<Loaded>(
    fetch,
    serverUrl,
    token,
    path,
    async (answer) => {
      if (answer.status === 401) return { kind: "needs-key", wrongKey: token !== "" };
      const body: unknown = await answer.json().catch(() => null);
      if (answer.status === 200 && looksRight(body)) return { kind: "ok", answer: body };
      const detail = (body as { detail?: unknown } | null)?.detail;
      const said = typeof detail === "string" ? detail : "Couldn't read the grid. Try again.";
      if (answer.status === 409) return { kind: "closed", message: notReady(body).message };
      return { kind: "problem", message: said };
    },
    LOAD_MS,
  );
}
