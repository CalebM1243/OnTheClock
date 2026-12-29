/**
 * Fetching how old the best players have been (`GET /api/v1/ages`), the seasons behind one
 * bar, and how old the person's own will be. No browser globals here: the page passes its
 * own `fetch`.
 */
import { ask, noAnswerProblem, unanswered } from "../core/ask";
import type { Ages, AgeSeasons, YourAges } from "../core/api.gen";
import type { LeagueFetch } from "../league/load";
import { BAD_ANSWER, errorText, NEEDS_HTTPS, TOO_MANY } from "../core/words";

export type Scoring = "ppr" | "half" | "std";

export type Read<T> =
  | { readonly kind: "ok"; readonly answer: T }
  | { readonly kind: "needs-key"; readonly wrongKey: boolean }
  | { readonly kind: "problem"; readonly message: string };

export const TIMEOUT_MS = 30_000;

/** Never throws; gives up after `timeoutMs`. */
async function read<T>(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  path: string,
  looksRight: (body: Partial<T> | null) => boolean,
  timeoutMs: number,
): Promise<Read<T>> {
  const got = await ask(
    fetchFn,
    baseUrl,
    token,
    path,
    {},
    timeoutMs,
    async (answer, { secure, sent }): Promise<Read<T>> => {
      if (answer.status === 401 || answer.status === 403) {
        return secure
          ? { kind: "needs-key", wrongKey: sent !== "" }
          : { kind: "problem", message: NEEDS_HTTPS };
      }
      if (answer.status === 429) return { kind: "problem", message: TOO_MANY };
      if (answer.status !== 200) return { kind: "problem", message: errorText(answer.status) };
      const body = (await answer.json().catch(() => null)) as Partial<T> | null;
      return looksRight(body)
        ? { kind: "ok", answer: body as T }
        : { kind: "problem", message: BAD_ANSWER };
    },
  );
  return unanswered(got) ? { kind: "problem", message: noAnswerProblem(got).message } : got;
}

export const loadAges = (
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  scoring: Scoring,
  timeoutMs = TIMEOUT_MS,
): Promise<Read<Ages>> =>
  read<Ages>(
    fetchFn,
    baseUrl,
    token,
    `/api/v1/ages?scoring=${scoring}`,
    (body) => Array.isArray(body?.positions),
    timeoutMs,
  );

export const loadAgeSeasons = (
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  position: string,
  age: number,
  scoring: Scoring,
  timeoutMs = TIMEOUT_MS,
): Promise<Read<AgeSeasons>> =>
  read<AgeSeasons>(
    fetchFn,
    baseUrl,
    token,
    `/api/v1/ages/seasons?position=${position}&age=${age}&scoring=${scoring}`,
    (body) => Array.isArray(body?.rows),
    timeoutMs,
  );

export const loadYourAges = (
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  platform: "sleeper" | "espn",
  ids: readonly string[],
  timeoutMs = TIMEOUT_MS,
): Promise<Read<YourAges>> =>
  read<YourAges>(
    fetchFn,
    baseUrl,
    token,
    `/api/v1/ages/yours?platform=${platform}&players=${encodeURIComponent(ids.join(","))}`,
    (body) => Array.isArray(body?.players),
    timeoutMs,
  );
