/** Asking for your career (`/api/v1/sleeper/career`, #2224). Never throws. */
import type { Career } from "../core/api.gen";
import { failure, LOAD_TIMEOUT_MS, request, type Failure, type LeagueFetch } from "../league/load";

export interface Asking {
  readonly serverUrl: string;
  readonly token: string;
  readonly fetch: LeagueFetch;
}

export type Loaded = { readonly kind: "ok"; readonly career: Career } | Failure;

/** `username` is used only for the operator's key; an account reads its own name. */
export function loadCareer(from: Asking, username: string): Promise<Loaded> {
  const asked = username === "" ? "" : `?username=${encodeURIComponent(username)}`;
  return request<Loaded>(
    from.fetch,
    from.serverUrl,
    from.token,
    `/api/v1/sleeper/career${asked}`,
    async (answer, sent) => {
      if (answer.status !== 200) {
        return failure(answer.status, sent, "No Sleeper user by that name.");
      }
      const body = (await answer.json()) as Partial<Career> | null;
      return body !== null && typeof body === "object" && Array.isArray(body.leagues)
        ? { kind: "ok", career: body as Career }
        : { kind: "problem", message: "The answer didn't make sense. Try again." };
    },
    LOAD_TIMEOUT_MS,
  );
}
