/** `GET /api/v1/rewind/sleeper/{draft}/hindsight?user=` and what its answers mean. */
import type { HindsightOut } from "../core/api.gen";
import { BAD_ANSWER } from "../core/words";
import {
  draftPath,
  problem,
  request,
  REWIND_TIMEOUT_MS,
  type DraftRef,
  type Failure,
  type RewindFetch,
} from "../rewind/load";

export type LoadedHindsight =
  | {
      readonly kind: "ok";
      readonly best: HindsightOut & { readonly notes?: readonly string[] };
    }
  | Failure;

export function looksLikeHindsight(value: unknown): value is HindsightOut {
  if (typeof value !== "object" || value === null) return false;
  const best = value as Record<string, unknown>;
  return (
    Array.isArray(best.picks) && typeof best.points === "number" && typeof best.place === "number"
  );
}

/** Never throws. */
export function loadHindsight(
  fetchFn: RewindFetch,
  baseUrl: string,
  token: string,
  draft: DraftRef,
  username: string,
  timeoutMs = REWIND_TIMEOUT_MS,
): Promise<LoadedHindsight> {
  const path = draftPath(draft, username, "/hindsight");
  if (path === null) {
    return Promise.resolve({ kind: "problem", message: "That isn't a draft id." });
  }
  return request<LoadedHindsight>(
    fetchFn,
    baseUrl,
    token,
    path,
    async (answer) => {
      if (answer.status !== 200) return problem(answer);
      const body = await answer.json();
      return looksLikeHindsight(body)
        ? { kind: "ok", best: body }
        : { kind: "problem", message: BAD_ANSWER };
    },
    timeoutMs,
  );
}
