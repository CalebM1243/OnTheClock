/**
 * Asking `GET /api/v1/trade-chart`, and the chart's own sums. No browser globals here: the
 * page passes its own `fetch`.
 */
import { ask, noAnswerProblem, unanswered } from "../core/ask";
import type { TradeChartOut } from "../core/api.gen";
import { BAD_ANSWER, NEEDS_HTTPS, errorText } from "../core/words";
import { LOAD_TIMEOUT_MS, type KeepersFetch, type Loaded } from "../keepers/ask";
import type { LeagueChoice } from "../league/choice";
import type { LeagueSetup } from "../site/league-setup";
import { readableDetail } from "../site/problem-words";

export const POSITIONS = ["QB", "RB", "WR", "TE"] as const;

export function chartPath(setup: LeagueSetup, choice: LeagueChoice | null): string {
  const query = new URLSearchParams({
    scoring: setup.scoring,
    teams: String(Math.min(20, Math.max(4, setup.teams))),
  });
  // An ESPN league's own players are marked from its owners instead (#2638): a Sleeper
  // league chosen earlier must not put its "Yours" on that chart.
  const sleeper = setup.source.kind !== "espn";
  if (sleeper && choice !== null && choice.leagueId !== "" && choice.username !== "") {
    query.set("leagueId", choice.leagueId);
    query.set("user", choice.username);
  }
  return `/api/v1/trade-chart?${query.toString()}`;
}

function looksLikeChart(body: unknown): body is TradeChartOut {
  if (typeof body !== "object" || body === null) return false;
  const value = body as Record<string, unknown>;
  return typeof value.weeksCounted === "number" && Array.isArray(value.players);
}

/** The chart, or the server saying why it has none (shut outside the season: not a fault). */
export type ChartLoaded = Loaded<TradeChartOut> | { kind: "closed"; message: string };

export async function loadChart(
  fetchFn: KeepersFetch,
  baseUrl: string,
  token: string,
  path: string,
): Promise<ChartLoaded> {
  const got = await ask(
    fetchFn,
    baseUrl,
    token,
    path,
    {},
    LOAD_TIMEOUT_MS,
    async (answer, { secure, sent }): Promise<ChartLoaded> => {
      if (answer.status === 401) {
        return secure
          ? { kind: "needs-key", wrongKey: sent !== "" }
          : { kind: "problem", message: NEEDS_HTTPS };
      }
      if (answer.status !== 200) {
        const body = (await answer.json().catch(() => null)) as { detail?: unknown } | null;
        const detail = typeof body?.detail === "string" ? body.detail.slice(0, 300) : null;
        return {
          kind: answer.status === 409 ? "closed" : "problem",
          message: readableDetail(answer.status, detail) ?? errorText(answer.status),
        };
      }
      const value = await answer.json();
      return looksLikeChart(value)
        ? { kind: "ok", value }
        : { kind: "problem", message: BAD_ANSWER };
    },
  );
  return unanswered(got) ? noAnswerProblem(got) : got;
}

/** A side's sum, and how many of its players have no value to add: never counted as 0
 * without saying so. */
export function total(values: readonly (number | null)[]): { sum: number; missing: number } {
  const known = values.filter((v) => v !== null);
  return { sum: known.reduce((a, b) => a + b, 0), missing: values.length - known.length };
}

/** ", and 1 player not on the chart", or nothing. */
export function missingWords(missing: number): string {
  if (missing === 0) return "";
  return `, and ${missing} ${missing === 1 ? "player" : "players"} not on the chart`;
}

/** Said by the values when the league scores differently from the chart; else `null`. */
export function rulesWords(setup: LeagueSetup): string | null {
  const counts = [
    ...(setup.passTd === 4 ? [] : ["4 points for a passing touchdown"]),
    ...(setup.tePremium > 0 ? ["no tight end bonus"] : []),
  ];
  if (counts.length === 0) return null;
  return `The values count ${counts.join(" and ")}. The check uses your league's rules.`;
}

/** "+3", "−2" or "0" since last week. */
export const signed = (change: number): string =>
  change > 0 ? `+${change}` : change < 0 ? `−${-change}` : "0";

/** "Up 3 since last week", for those who can't see the sign's colour. */
export function changeWords(change: number): string {
  if (change === 0) return "No change since last week";
  return `${change > 0 ? "Up" : "Down"} ${Math.abs(change)} since last week`;
}

export const weeksWords = (weeks: number): string =>
  weeks === 1 ? "the week left" : `the ${weeks} weeks left`;
