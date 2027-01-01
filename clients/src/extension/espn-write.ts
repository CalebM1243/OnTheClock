/**
 * The one place in Handcuff that may change something on ESPN (issue #2010): moves within
 * the person's own football lineup, all in one request, so either all are made or none.
 *
 * It takes only a `LineupChange`, which lineup-write.ts makes after checking a fresh read,
 * and the host, the path and the kind of request are fixed here. It never sends twice: an
 * answer that doesn't come is "no_answer", and the caller reads the team to see.
 */
import { isRecord } from "../core/guards";
import type { OrderReason } from "../core/lineup-order";
import type { LineupChange } from "./lineup-write";

export const WRITE_ORIGIN = "https://lm-api-writes.fantasy.espn.com/*";
const WRITES = "https://lm-api-writes.fantasy.espn.com/apis/v3/games/ffl/seasons";
export const WRITE_TIMEOUT_MS = 20_000;

export type WriteFetch = (
  url: string,
  init: {
    readonly method: "POST";
    readonly credentials: "include";
    readonly redirect: "error";
    readonly cache: "no-store";
    readonly headers: Record<string, string>;
    readonly body: string;
    readonly signal: AbortSignal;
  },
) => Promise<{ status: number; json(): Promise<unknown> }>;

/** ESPN took it, or why not. After "no_answer" the change may still have been made. */
export type Sent =
  "taken" | Extract<OrderReason, "started" | "changed" | "signed_out" | "refused"> | "no_answer";

function requestBody(change: LineupChange): string {
  return JSON.stringify({
    isLeagueManager: false,
    teamId: change.teamId,
    type: "ROSTER",
    ...(change.memberId === null ? {} : { memberId: change.memberId }),
    scoringPeriodId: change.week,
    executionType: "EXECUTE",
    items: change.items.map((item) => ({
      playerId: item.playerId,
      type: "LINEUP",
      fromLineupSlotId: item.from,
      toLineupSlotId: item.to,
    })),
  });
}

/** ESPN's own word for why (`details[].type`), e.g. TRAN_LINEUP_LOCKED. */
async function reasonOf(reply: { json(): Promise<unknown> }): Promise<Sent> {
  const body = await reply.json().catch(() => null);
  const details = isRecord(body) && Array.isArray(body.details) ? body.details : [];
  const types = details.map((d) => (isRecord(d) ? d.type : null));
  if (types.includes("TRAN_LINEUP_LOCKED")) return "started";
  if (types.includes("TRAN_INVALID_SCORINGPERIOD_NOT_CURRENT")) return "changed";
  return "refused";
}

export async function sendLineup(change: LineupChange, fetchFn: WriteFetch): Promise<Sent> {
  const url = `${WRITES}/${change.season}/segments/0/leagues/${change.leagueId}/transactions/`;
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), WRITE_TIMEOUT_MS);
  try {
    const reply = await fetchFn(url, {
      method: "POST",
      credentials: "include",
      redirect: "error",
      cache: "no-store",
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: requestBody(change),
      signal: controller.signal,
    });
    if (reply.status >= 200 && reply.status < 300) return "taken";
    if (reply.status === 401 || reply.status === 403) return "signed_out";
    // 408 and 5xx say nothing about whether it was made.
    if (reply.status === 408 || reply.status < 400 || reply.status >= 500) return "no_answer";
    return await reasonOf(reply);
  } catch {
    return "no_answer";
  } finally {
    clearTimeout(timer);
  }
}
