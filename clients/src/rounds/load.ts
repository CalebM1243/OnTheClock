/**
 * Fetching what each draft round has given (`GET /api/v1/draft-rounds`), and the page's own
 * reading of it. No browser globals here: the page passes its own `fetch`.
 */
import { ask, noAnswerProblem, unanswered } from "../core/ask";
import type { DraftRounds, RoundCell } from "../core/api.gen";
import type { LeagueFetch } from "../league/load";
import { BAD_ANSWER, errorText, NEEDS_HTTPS, TOO_MANY } from "../core/words";

export type Scoring = "ppr" | "half" | "std";
/** "Among the best 12" or 24 at the position. */
export type Cut = 12 | 24;
export type Position = "RB" | "WR" | "QB" | "TE";

/** The columns, as they are read across. */
export const POSITIONS: readonly Position[] = ["RB", "WR", "QB", "TE"];
export const MANY: Record<Position, string> = {
  RB: "running backs",
  WR: "wide receivers",
  QB: "quarterbacks",
  TE: "tight ends",
};
/** Fewer drafted than this: the count is shown and no percent. */
export const ENOUGH = 10;

export const hits = (cell: RoundCell, cut: Cut): number => (cut === 12 ? cell.top12 : cell.top24);

/** The share who paid off, or null where too few were drafted to say. */
export function share(cell: RoundCell | undefined, cut: Cut): number | null {
  return cell === undefined || cell.drafted < ENOUGH ? null : hits(cell, cut) / cell.drafted;
}

export const cellOf = (
  answer: DraftRounds,
  round: number,
  position: Position,
): RoundCell | undefined =>
  answer.rounds.find((r) => r.round === round)?.cells.find((c) => c.position === position);

/** The round after which each position's share falls the most; a position whose share never
 * falls between two rounds with enough drafted is left out. */
export function biggestDrops(
  answer: DraftRounds,
  cut: Cut,
): readonly { readonly position: Position; readonly after: number }[] {
  return POSITIONS.flatMap((position) => {
    let worst = 0;
    let after = 0;
    for (const { round } of answer.rounds) {
      const here = share(cellOf(answer, round, position), cut);
      const next = share(cellOf(answer, round + 1, position), cut);
      if (here !== null && next !== null && here - next > worst) {
        worst = here - next;
        after = round;
      }
    }
    return after === 0 ? [] : [{ position, after }];
  });
}

/** The sentence over the table. In a draft of another size the rounds are said by pick. */
export function standsOut(answer: DraftRounds, cut: Cut, teams = answer.teams): string {
  const drops = biggestDrops(answer, cut);
  if (drops.length === 0) return "";
  const after = (round: number): string =>
    teams === answer.teams ? `round ${round}` : `pick ${round * answer.teams}`;
  const said = drops.map((d) => `${MANY[d.position]} after ${after(d.after)}`);
  return `The biggest drops: ${said.join(", ")}.`;
}

export type Read =
  | { readonly kind: "ok"; readonly answer: DraftRounds }
  | { readonly kind: "needs-key"; readonly wrongKey: boolean }
  | { readonly kind: "problem"; readonly message: string };

export const TIMEOUT_MS = 30_000;

const isAnswer = (body: unknown): body is DraftRounds =>
  Array.isArray((body as Partial<DraftRounds> | null)?.rounds);

/** Never throws; gives up after `timeoutMs`. */
export async function loadRounds(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  scoring: Scoring,
  timeoutMs = TIMEOUT_MS,
): Promise<Read> {
  const got = await ask(
    fetchFn,
    baseUrl,
    token,
    `/api/v1/draft-rounds?scoring=${scoring}`,
    {},
    timeoutMs,
    async (answer, { secure, sent }): Promise<Read> => {
      if (answer.status === 401 || answer.status === 403) {
        return secure
          ? { kind: "needs-key", wrongKey: sent !== "" }
          : { kind: "problem", message: NEEDS_HTTPS };
      }
      if (answer.status === 429) return { kind: "problem", message: TOO_MANY };
      if (answer.status !== 200) return { kind: "problem", message: errorText(answer.status) };
      const body: unknown = await answer.json().catch(() => null);
      return isAnswer(body)
        ? { kind: "ok", answer: body }
        : { kind: "problem", message: BAD_ANSWER };
    },
  );
  return unanswered(got) ? { kind: "problem", message: noAnswerProblem(got).message } : got;
}
