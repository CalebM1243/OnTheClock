/** The season page's reads: the graded card, the draft report and how the league ended, as
 * the Season recap reads them. */
import { loadDraftReport } from "../league/draft-load";
import { recapDraft } from "../league/DraftVsReality";
import { loadTransactions, type Failure, type LeagueFetch, type Platform } from "../league/load";
import { recapInput } from "../league/recap-input";
import type { RecapInput } from "../league/recap-text";
import { loadEnded } from "./end";

export interface SeasonRead {
  readonly serverUrl: string;
  readonly fetch: LeagueFetch;
  readonly token: string;
  readonly platform: Platform;
  readonly leagueId: string;
  readonly username: string;
}

export type LoadedSeason =
  | { readonly kind: "ok"; readonly input: RecapInput; readonly you: number }
  | { readonly kind: "not-over" }
  | { readonly kind: "no-team" }
  | Failure;

export async function loadSeason(read: SeasonRead): Promise<LoadedSeason> {
  const { serverUrl, fetch, token, platform, leagueId, username } = read;
  const user = username === "" ? undefined : username;
  const draftRead = loadDraftReport(fetch, serverUrl, token, platform, leagueId, undefined, user);
  const card = await loadTransactions(fetch, serverUrl, token, platform, leagueId, user);
  if (card.kind !== "ok") return card;
  const ended = await loadEnded({ ...read, card: card.card });
  if (ended.kind !== "over") return ended;
  // A league with no draft to grade still has its other cards.
  const draft = await draftRead;
  const picks = draft.kind === "ok" ? recapDraft(draft.report) : undefined;
  const you = card.card.mine ?? ended.finish?.mine?.team;
  if (you === undefined) return { kind: "no-team" };
  return { kind: "ok", input: recapInput(card.card, picks, ended.finish, ended), you };
}
