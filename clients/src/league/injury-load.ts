import type { InjuryLuckOut } from "../core/api.gen";
import {
  failure,
  type Answer,
  LOAD_TIMEOUT_MS,
  lookBack409,
  mineQuery,
  request,
  SLEEPER_404,
  UNEXPECTED,
  type Failure,
  type LeagueFetch,
  type Platform,
} from "./load";

export type LoadedInjuries = Failure | { readonly kind: "ok"; readonly luck: InjuryLuckOut };

const ESPN_404 =
  "No read of this ESPN league yet. The extension sends it after it reads your league on " +
  "ESPN: open the league there with it on.";

export function loadInjuries(
  fetchFn: LeagueFetch,
  baseUrl: string,
  token: string,
  platform: Platform,
  leagueId: string,
  username?: string,
): Promise<LoadedInjuries> {
  const path = `/api/v1/${platform}/leagues/${encodeURIComponent(leagueId)}/injury-luck${mineQuery(platform, username)}`;
  const notFound = platform === "sleeper" ? SLEEPER_404 : ESPN_404;
  const read = async (answer: Answer, sent: string): Promise<LoadedInjuries> => {
    if (answer.status === 409)
      return lookBack409(answer, "No week of the regular season has been played yet.");
    if (answer.status === 503)
      return { kind: "problem", message: "The injury files can't be read right now." };
    if (answer.status !== 200) return failure(answer.status, sent, notFound);
    const body = (await answer.json()) as Partial<InjuryLuckOut> | null;
    return Array.isArray(body?.teams) && Array.isArray(body.weeks)
      ? { kind: "ok", luck: body as InjuryLuckOut }
      : { kind: "problem", message: UNEXPECTED };
  };
  return request<LoadedInjuries>(fetchFn, baseUrl, token, path, read, LOAD_TIMEOUT_MS);
}
