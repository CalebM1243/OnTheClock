/**
 * Fetching the best seasons since 1999 (`GET /api/v1/season-leaders`, or the same under a
 * Sleeper or ESPN league for its scoring) and what each answer means for the page. No
 * browser globals here: the page passes its own `fetch`.
 */
import { ask, noAnswerProblem, unanswered } from "../core/ask";
import type { SeasonLeaders } from "../core/api.gen";
import { ESPN_CHOICE_KEY, loadChoice, loadPlatform } from "../league/choice";
import type { LeagueFetch } from "../league/load";
import { BAD_ANSWER, errorText, NEEDS_HTTPS, TOO_MANY } from "../core/words";

export type Position = "QB" | "RB" | "WR" | "TE" | "K";
export type Scoring = "league" | "ppr" | "half" | "std";
export type View = "season" | "best" | "player";

export interface Choices {
  readonly view: View;
  /** `null`: the newest season there is. */
  readonly season: number | null;
  readonly position: Position;
  readonly per: "total" | "game";
  readonly scoring: Scoring;
  /** Whose seasons, in the player view. */
  readonly player: string | null;
}

export interface League {
  readonly platform: "sleeper" | "espn";
  readonly leagueId: string;
}

/** The league chosen on the League page, whose scoring the list can use. */
export function chosenLeague(store: { getItem(key: string): string | null }): League | null {
  const platform = loadPlatform(store);
  if (platform === "yahoo") return null;
  const leagueId =
    platform === "espn" ? store.getItem(ESPN_CHOICE_KEY) : (loadChoice(store)?.leagueId ?? null);
  return leagueId !== null && /^\d{1,25}$/.test(leagueId) ? { platform, leagueId } : null;
}

export function seasonsPath(choices: Choices, league: League | null): string {
  const own = choices.scoring === "league" && league !== null;
  const root = own
    ? `/api/v1/${league.platform}/leagues/${league.leagueId}/season-leaders`
    : "/api/v1/season-leaders";
  const query = new URLSearchParams({
    view: choices.view,
    position: choices.position,
    per: choices.per,
  });
  if (!own) query.set("scoring", choices.scoring === "league" ? "half" : choices.scoring);
  if (choices.view === "season" && choices.season !== null) {
    query.set("season", String(choices.season));
  }
  if (choices.view === "player" && choices.player !== null) query.set("player", choices.player);
  return `${root}?${query.toString()}`;
}

export type Read =
  | { readonly kind: "ok"; readonly answer: SeasonLeaders }
  | { readonly kind: "needs-key"; readonly wrongKey: boolean }
  | { readonly kind: "problem"; readonly message: string };

export const TIMEOUT_MS = 30_000;

const isAnswer = (body: unknown): body is SeasonLeaders =>
  Array.isArray((body as Partial<SeasonLeaders> | null)?.rows);

/** Never throws; gives up after `timeoutMs`. */
export async function loadSeasons(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  path: string,
  timeoutMs = TIMEOUT_MS,
): Promise<Read> {
  const got = await ask(
    fetchFn,
    baseUrl,
    token,
    path,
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
