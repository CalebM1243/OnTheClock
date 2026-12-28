/** "Who should I start?" (issue #2137): the question as the page's address holds it, and
 * the one request for its answer (`GET /api/v1/start`). No browser globals here. */
import type { StartPlayer, WhoToStartOut as StartOut } from "../core/api.gen";
import { ask, noAnswerProblem, unanswered } from "../core/ask";
import { BAD_ANSWER, NEEDS_HTTPS, errorText } from "../core/words";
import { LOAD_TIMEOUT_MS, type Failure, type KeepersFetch, type Loaded } from "../keepers/load";
import { readableDetail } from "../site/problem-words";

export type { StartOut, StartPlayer };

export const MOST = 4;

export type Scoring = "ppr" | "half" | "std";
export type PassTd = "4" | "6";
export type TeBonus = "0" | "0.5" | "1";

export interface Choice {
  /** Sleeper player ids, up to four, none twice. */
  readonly players: readonly string[];
  readonly scoring: Scoring;
  readonly passTd: PassTd;
  readonly te: TeBonus;
}

export const EMPTY: Choice = { players: [], scoring: "ppr", passTd: "4", te: "0" };

const ID = /^[A-Za-z0-9]{1,8}$/;

const oneOf = <T extends string>(value: string | null, known: readonly T[], or: T): T =>
  known.find((k) => k === value) ?? or;

/** The choice in a link; anything in it that isn't one is left out. */
export function parseAddress(search: string): Choice {
  const query = new URLSearchParams(search);
  const ids = (query.get("players") ?? "").split(".").filter((id) => ID.test(id));
  return {
    players: [...new Set(ids)].slice(0, MOST),
    scoring: oneOf(query.get("scoring"), ["ppr", "half", "std"], "ppr"),
    passTd: oneOf(query.get("passTd"), ["4", "6"], "4"),
    te: oneOf(query.get("te"), ["0", "0.5", "1"], "0"),
  };
}

/** The query that says the choice ("" for nothing chosen). The players are joined with a
 * full stop, which a sign-in's way back keeps as it is. */
export function toAddress(choice: Choice): string {
  const parts = choice.players.length > 0 ? [`players=${choice.players.join(".")}`] : [];
  if (choice.scoring !== EMPTY.scoring) parts.push(`scoring=${choice.scoring}`);
  if (choice.passTd !== EMPTY.passTd) parts.push(`passTd=${choice.passTd}`);
  if (choice.te !== EMPTY.te) parts.push(`te=${choice.te}`);
  return parts.length === 0 ? "" : `?${parts.join("&")}`;
}

function failure(status: number, sent: string, detail: string | null): Failure {
  if (status === 401 || status === 403) return { kind: "needs-key", wrongKey: sent !== "" };
  return { kind: "problem", message: readableDetail(status, detail) ?? errorText(status) };
}

async function detailOf(answer: { json(): Promise<unknown> }): Promise<string | null> {
  try {
    const body = (await answer.json()) as { detail?: unknown };
    return typeof body.detail === "string" ? body.detail.slice(0, 300) : null;
  } catch {
    return null;
  }
}

export async function askStart(
  fetch: KeepersFetch,
  baseUrl: string,
  token: string,
  choice: Choice,
): Promise<Loaded<StartOut>> {
  const query = new URLSearchParams({
    players: choice.players.join(","),
    scoring: choice.scoring,
    passTd: choice.passTd,
    te: choice.te,
  });
  const result = await ask(
    fetch,
    baseUrl,
    token,
    `/api/v1/start?${query}`,
    {},
    LOAD_TIMEOUT_MS,
    async (answer, { secure, sent }): Promise<Loaded<StartOut>> => {
      if (answer.status !== 200) {
        const failed = failure(answer.status, sent, await detailOf(answer));
        return failed.kind === "needs-key" && !secure
          ? { kind: "problem", message: NEEDS_HTTPS }
          : failed;
      }
      const body = (await answer.json().catch(() => null)) as StartOut | null;
      return body !== null && Array.isArray(body.players)
        ? { kind: "ok", value: body }
        : { kind: "problem", message: BAD_ANSWER };
    },
  );
  return unanswered(result) ? noAnswerProblem(result) : result;
}
