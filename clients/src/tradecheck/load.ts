/**
 * Asking `POST /api/v1/trade-check`, and the words of its answer. No browser globals here:
 * the page passes its own `fetch`.
 */
import { ask, noAnswerProblem, unanswered } from "../core/ask";
import type { TradeCheckIn, TradeCheckOut } from "../core/api.gen";
import { EVEN_POINTS } from "../core/even";
import { BAD_ANSWER, NEEDS_HTTPS, errorText } from "../core/words";
import { LOAD_TIMEOUT_MS, type Failure, type KeepersFetch, type Loaded } from "../keepers/load";
import { allFlexOf, benchOf, type LeagueSetup } from "../site/league-setup";
import { readableDetail } from "../site/problem-words";

export const MAX_SIDE = 5;

/** The request for a trade in "Your league". */
export function requestBody(
  setup: LeagueSetup,
  give: readonly string[],
  get: readonly string[],
  team: readonly string[],
): TradeCheckIn {
  const slots = setup.slots;
  const superflex = slots.SUPER_FLEX ?? 0;
  return {
    give: [...give],
    get: [...get],
    team: [...team],
    teams: Math.max(4, setup.teams),
    scoring: setup.scoring,
    passTd: setup.passTd,
    tePremium: setup.tePremium,
    spots: {
      qb: Math.min(3, slots.QB ?? 0),
      rb: Math.min(5, slots.RB ?? 0),
      wr: Math.min(5, slots.WR ?? 0),
      te: Math.min(3, slots.TE ?? 0),
      flex: allFlexOf(slots),
      superflex: Math.min(2, superflex),
      k: Math.min(2, slots.K ?? 0),
      dst: Math.min(2, slots.DEF ?? 0),
      bench: Math.min(20, benchOf(slots)),
    },
  };
}

function looksLikeAnswer(body: unknown): body is TradeCheckOut {
  if (typeof body !== "object" || body === null) return false;
  const value = body as Record<string, unknown>;
  return typeof value.change === "number" && Array.isArray(value.give) && Array.isArray(value.get);
}

async function failureOf(
  answer: { status: number; json(): Promise<unknown> },
  sent: string,
): Promise<Failure> {
  if (answer.status === 401) return { kind: "needs-key", wrongKey: sent !== "" };
  if (answer.status === 429) {
    return { kind: "problem", message: "Too many tries from here. Wait a minute." };
  }
  const body = (await answer.json().catch(() => null)) as { detail?: unknown } | null;
  const detail = typeof body?.detail === "string" ? body.detail.slice(0, 300) : null;
  return {
    kind: "problem",
    message: readableDetail(answer.status, detail) ?? errorText(answer.status),
  };
}

export async function checkTrade(
  fetchFn: KeepersFetch,
  baseUrl: string,
  token: string,
  body: TradeCheckIn,
): Promise<Loaded<TradeCheckOut>> {
  const got = await ask(
    fetchFn,
    baseUrl,
    token,
    "/api/v1/trade-check",
    { method: "POST", body: JSON.stringify(body) },
    LOAD_TIMEOUT_MS,
    async (answer, { secure, sent }): Promise<Loaded<TradeCheckOut>> => {
      if (answer.status !== 200) {
        const failed = await failureOf(answer, sent);
        return failed.kind === "needs-key" && !secure
          ? { kind: "problem", message: NEEDS_HTTPS }
          : failed;
      }
      const value = await answer.json();
      return looksLikeAnswer(value)
        ? { kind: "ok", value }
        : { kind: "problem", message: BAD_ANSWER };
    },
  );
  return unanswered(got) ? noAnswerProblem(got) : got;
}

/** "You get more, by 1.1 points a week": the trade in one line. */
export function verdict(change: number, weeks: number): string {
  if (Math.abs(change) < EVEN_POINTS) return "About even for you";
  const each = (Math.abs(change) / Math.max(1, weeks)).toFixed(1);
  return `You ${change > 0 ? "get" : "give"} more, by ${each} points a week`;
}
