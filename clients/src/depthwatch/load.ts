/** Depth chart watch (issue #2707): the two reads. No browser globals here. */
import type { DepthChangeOut, DepthChangesOut } from "../core/api.gen";
import { ask, noAnswerProblem, unanswered } from "../core/ask";
import { fetchPlacedTags } from "../core/list-order";
import { bareId } from "../core/player-id";
import type { TagsFetch } from "../core/tags";
import { BAD_ANSWER, NEEDS_HTTPS, errorText } from "../core/words";
import { LOAD_TIMEOUT_MS, type Failure, type KeepersFetch, type Loaded } from "../keepers/ask";
import { readableDetail } from "../site/problem-words";

export type { DepthChangeOut, DepthChangesOut };

/** As far back as the server goes. */
export const DAYS = 60;
/** What a team page's "Moved this month" asks for. */
export const MONTH = 30;

function failure(status: number, sent: string): Failure {
  if (status === 401 || status === 403) return { kind: "needs-key", wrongKey: sent !== "" };
  return { kind: "problem", message: readableDetail(status, null) ?? errorText(status) };
}

export async function askDepth(
  fetch: KeepersFetch,
  baseUrl: string,
  token: string,
  days = DAYS,
): Promise<Loaded<DepthChangesOut>> {
  const result = await ask(
    fetch,
    baseUrl,
    token,
    `/api/v1/depth-changes?days=${days}`,
    {},
    LOAD_TIMEOUT_MS,
    async (answer, { secure, sent }): Promise<Loaded<DepthChangesOut>> => {
      const body = (await answer.json().catch(() => null)) as DepthChangesOut | null;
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

/** The players of the person's own list: every one tagged (but not "Avoid") or placed in
 * its order. `null` when the list can't be read. */
export async function askList(
  fetch: TagsFetch,
  baseUrl: string,
  token: string,
): Promise<ReadonlySet<string> | null> {
  const tags = await fetchPlacedTags(fetch, baseUrl, token);
  if (tags === null) return null;
  const mine = tags.filter((t) => t.tag !== "avoid" && (t.tag !== null || t.place !== undefined));
  return new Set(mine.map((t) => bareId(t.playerId)));
}
