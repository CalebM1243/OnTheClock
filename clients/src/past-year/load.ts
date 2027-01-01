/** The three reads of Draft a past year. No browser globals here: the page passes its own
 * `fetch`. */
import { ask, noAnswerProblem, unanswered, type Asked } from "../core/ask";
import type { PastYearBoard, PastYearResult, PastYearSeason } from "../core/api.gen";
import { BAD_ANSWER, errorText, NEEDS_HTTPS, TOO_MANY } from "../core/words";
import type { LeagueFetch } from "../league/load";
import type { Choices } from "./choices";

export type Read<T> =
  | { readonly kind: "ok"; readonly found: T }
  | { readonly kind: "needs-key"; readonly wrongKey: boolean }
  /** This year can't be opened just now; the others may. */
  | { readonly kind: "closed" }
  | { readonly kind: "problem"; readonly message: string };

export interface Door {
  readonly fetch: LeagueFetch;
  readonly serverUrl: string;
  readonly token: string;
}

/** The first person to ask for a year waits while the server reads all its games. */
export const TIMEOUT_MS = 60_000;
const PATH = "/api/v1/past-year";

const has = (key: string) => (body: unknown) =>
  Array.isArray((body as Record<string, unknown> | null)?.[key]);

async function read<T>(
  door: Door,
  path: string,
  key: keyof T & string,
  asked: Asked<"POST"> = {},
): Promise<Read<T>> {
  const { fetch, serverUrl, token } = door;
  const got = await ask(
    fetch,
    serverUrl,
    token,
    path,
    { ...asked, ownAnswer: (status) => status === 503 },
    TIMEOUT_MS,
    async (answer, { secure, sent }): Promise<Read<T>> => {
      const { status } = answer;
      if (status === 401 || status === 403) {
        return secure
          ? { kind: "needs-key", wrongKey: sent !== "" }
          : { kind: "problem", message: NEEDS_HTTPS };
      }
      if (status === 503) return { kind: "closed" };
      if (status === 429) return { kind: "problem", message: TOO_MANY };
      if (status !== 200) return { kind: "problem", message: errorText(status) };
      const body: unknown = await answer.json().catch(() => null);
      return has(key)(body)
        ? { kind: "ok", found: body as T }
        : { kind: "problem", message: BAD_ANSWER };
    },
  );
  return unanswered(got) ? { kind: "problem", message: noAnswerProblem(got).message } : got;
}

/** The board to draft from. The same `seed` gives the same draft again. */
export function loadBoard(
  door: Door,
  choices: Choices,
  seed: string | null,
  through: number,
): Promise<Read<PastYearBoard>> {
  const asked = new URLSearchParams({
    scoring: choices.scoring,
    teams: String(choices.teams),
    seat: String(choices.seat),
  });
  if (choices.year !== null) asked.set("year", String(choices.year));
  else asked.set("through", String(through));
  if (seed !== null) asked.set("seed", seed);
  return read(door, `${PATH}?${asked.toString()}`, "players");
}

/** How the drafted team did. Asking twice for one draft counts once. */
export function playSeason(
  door: Door,
  board: PastYearBoard,
  picks: readonly number[],
  through: number,
): Promise<Read<PastYearSeason>> {
  const { seed, year, scoring, teams, seat, players } = board;
  const ids = picks.map((at) => players[at]?.id ?? "");
  const drawn = year === null ? { through } : {};
  const body = JSON.stringify({ seed, year, ...drawn, scoring, teams, seat, picks: ids });
  return read(door, `${PATH}/season`, "weeks", { method: "POST", body });
}

/** The past years drafted before; nothing when they can't be read: the page works without. */
export async function loadBefore(door: Door): Promise<readonly PastYearResult[]> {
  const got = await read<{ drafts: readonly PastYearResult[] }>(door, `${PATH}/drafts`, "drafts");
  return got.kind === "ok" ? got.found.drafts : [];
}
