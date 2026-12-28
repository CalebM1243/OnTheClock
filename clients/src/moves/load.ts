/** Who went where (issue #2209): the one request for the list. No browser globals here. */
import type { ClubChangeOut, ClubChangesOut } from "../core/api.gen";
import { ask, noAnswerProblem, unanswered } from "../core/ask";
import { BAD_ANSWER, NEEDS_HTTPS, errorText } from "../core/words";
import { LOAD_TIMEOUT_MS, type Failure, type KeepersFetch, type Loaded } from "../keepers/load";
import { readableDetail } from "../site/problem-words";

export type { ClubChangeOut, ClubChangesOut };

function failure(status: number, sent: string): Failure {
  if (status === 401 || status === 403) return { kind: "needs-key", wrongKey: sent !== "" };
  return { kind: "problem", message: readableDetail(status, null) ?? errorText(status) };
}

export async function askMoves(
  fetch: KeepersFetch,
  baseUrl: string,
  token: string,
): Promise<Loaded<ClubChangesOut>> {
  const result = await ask(
    fetch,
    baseUrl,
    token,
    "/api/v1/club-changes",
    {},
    LOAD_TIMEOUT_MS,
    async (answer, { secure, sent }): Promise<Loaded<ClubChangesOut>> => {
      const body = (await answer.json().catch(() => null)) as ClubChangesOut | null;
      if (answer.status !== 200) {
        const failed = failure(answer.status, sent);
        return failed.kind === "needs-key" && !secure
          ? { kind: "problem", message: NEEDS_HTTPS }
          : failed;
      }
      return body !== null && Array.isArray(body.changes)
        ? { kind: "ok", value: body }
        : { kind: "problem", message: BAD_ANSWER };
    },
  );
  return unanswered(result) ? noAnswerProblem(result) : result;
}
