/** Touchdown luck (issue #2208): the one request for the table
 * (`GET /api/v1/touchdown-luck`). No browser globals here. */
import type { TouchdownLineOut, TouchdownLuckOut } from "../core/api.gen";
import { ask, noAnswerProblem, unanswered } from "../core/ask";
import { BAD_ANSWER, NEEDS_HTTPS, errorText } from "../core/words";
import { LOAD_TIMEOUT_MS, type Failure, type KeepersFetch, type Loaded } from "../keepers/load";
import { readableDetail } from "../site/problem-words";

export type { TouchdownLineOut, TouchdownLuckOut };

export const GROUPS = [
  ["all", "Everyone who runs or catches"],
  ["rb", "Running backs"],
  ["wr", "Wide receivers"],
  ["te", "Tight ends"],
  ["qb", "Quarterbacks, throwing"],
  ["qbrun", "Quarterbacks, running"],
] as const;
export type Group = (typeof GROUPS)[number][0];
export type Weeks = "season" | "4";

function failure(status: number, sent: string, detail: string | null): Failure {
  if (status === 401 || status === 403) return { kind: "needs-key", wrongKey: sent !== "" };
  return { kind: "problem", message: readableDetail(status, detail) ?? errorText(status) };
}

export async function askLuck(
  fetch: KeepersFetch,
  baseUrl: string,
  token: string,
  group: Group,
  weeks: Weeks,
): Promise<Loaded<TouchdownLuckOut>> {
  const result = await ask(
    fetch,
    baseUrl,
    token,
    `/api/v1/touchdown-luck?position=${group}&weeks=${weeks}`,
    {},
    LOAD_TIMEOUT_MS,
    async (answer, { secure, sent }): Promise<Loaded<TouchdownLuckOut>> => {
      const body = (await answer.json().catch(() => null)) as
        (TouchdownLuckOut & { readonly detail?: unknown }) | null;
      if (answer.status !== 200) {
        const detail = typeof body?.detail === "string" ? body.detail.slice(0, 300) : null;
        const failed = failure(answer.status, sent, detail);
        return failed.kind === "needs-key" && !secure
          ? { kind: "problem", message: NEEDS_HTTPS }
          : failed;
      }
      return body !== null && Array.isArray(body.more) && Array.isArray(body.fewer)
        ? { kind: "ok", value: body }
        : { kind: "problem", message: BAD_ANSWER };
    },
  );
  return unanswered(result) ? noAnswerProblem(result) : result;
}
