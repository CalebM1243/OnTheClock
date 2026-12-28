/** Fetching the chances (`GET /api/v1/win-chances`). No browser globals here. */
import type { WinChancesOut } from "../core/api.gen";
import { BAD_ANSWER } from "../core/words";
import { failure, LOAD_TIMEOUT_MS, request, type LeagueFetch } from "../league/load";
import type { Chances } from "./plan";

export type Loaded =
  | { readonly kind: "ok"; readonly data: WinChancesOut }
  | { readonly kind: "needs-key"; readonly wrongKey: boolean }
  | { readonly kind: "problem"; readonly message: string };

function looksLikeChances(body: unknown): body is WinChancesOut {
  if (typeof body !== "object" || body === null) return false;
  const value = body as Record<string, unknown>;
  return typeof value.season === "number" && Array.isArray(value.clubs);
}

/** Never throws; gives up after `timeoutMs`. */
export async function loadChances(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  timeoutMs = LOAD_TIMEOUT_MS,
): Promise<Loaded> {
  const got = await request<Loaded>(
    fetchFn,
    baseUrl,
    token,
    "/api/v1/win-chances",
    async (answer, sent) => {
      if (answer.status !== 200) return failure(answer.status, sent, "There are no chances.");
      const body = await answer.json();
      return looksLikeChances(body)
        ? { kind: "ok", data: body }
        : { kind: "problem", message: BAD_ANSWER };
    },
    timeoutMs,
  );
  return got.kind === "stale" ? { kind: "problem", message: got.message } : got;
}

export function chancesOf(data: WinChancesOut): Chances {
  return new Map(
    data.clubs.map(({ team, weeks }) => [team, new Map(weeks.map((c) => [c.week, c.chance]))]),
  );
}
