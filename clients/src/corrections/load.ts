/** Asking for the week's score corrections (`/api/v1/corrections`, #2220). Never throws. */
import type { CorrectionsOut, EspnLeagueChanges, MatchupChange } from "../core/api.gen";
import { failure, LOAD_TIMEOUT_MS, request, type Failure, type LeagueFetch } from "../league/load";

export type Scoring = "std" | "half" | "ppr";

export interface Asking {
  readonly serverUrl: string;
  readonly token: string;
  readonly fetch: LeagueFetch;
}

export type Answered<T> = { readonly kind: "ok"; readonly value: T } | Failure;

const NOT_FOUND = "We couldn't find that.";

function ask<T>(
  from: Asking,
  path: string,
  looks: (body: Record<string, unknown>) => boolean,
): Promise<Answered<T>> {
  return request<Answered<T>>(
    from.fetch,
    from.serverUrl,
    from.token,
    path,
    async (answer, sent) => {
      if (answer.status !== 200) return failure(answer.status, sent, NOT_FOUND);
      const body: unknown = await answer.json();
      return typeof body === "object" && body !== null && looks(body as Record<string, unknown>)
        ? { kind: "ok", value: body as T }
        : { kind: "problem", message: "The answer didn't make sense. Try again." };
    },
    LOAD_TIMEOUT_MS,
  );
}

export function loadCorrections(
  from: Asking,
  week: number | null,
  scoring: Scoring,
): Promise<Answered<CorrectionsOut>> {
  const asked = week === null ? "" : `&week=${week}`;
  return ask(from, `/api/v1/corrections?scoring=${scoring}${asked}`, (body) =>
    Array.isArray(body.players),
  );
}

export function loadMatchupChange(
  from: Asking,
  leagueId: string,
  username: string,
  week: number,
): Promise<Answered<MatchupChange>> {
  const query = new URLSearchParams({ league_id: leagueId, user: username, week: String(week) });
  return ask(
    from,
    `/api/v1/corrections/league?${query.toString()}`,
    (body) => typeof body.changed === "boolean",
  );
}

/** What ESPN changed in finished weeks of your ESPN leagues (#2270). */
export function loadEspnChanges(from: Asking): Promise<Answered<readonly EspnLeagueChanges[]>> {
  return request<Answered<readonly EspnLeagueChanges[]>>(
    from.fetch,
    from.serverUrl,
    from.token,
    "/api/v1/corrections/espn",
    async (answer, sent) => {
      if (answer.status !== 200) return failure(answer.status, sent, NOT_FOUND);
      const body: unknown = await answer.json();
      return Array.isArray(body)
        ? { kind: "ok", value: body as EspnLeagueChanges[] }
        : { kind: "problem", message: "The answer didn't make sense. Try again." };
    },
    LOAD_TIMEOUT_MS,
  );
}
