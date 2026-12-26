/**
 * Another of the person's drafts that is on, or about to be, while they follow one: the
 * line under the clock that says so. It works from the leagues the Draft page already
 * read; nothing new is asked of the server.
 */
import type { SleeperUserLeague } from "../core/api.gen";
import { nextDrafts } from "./next-drafts";

/** How long before its start another draft is mentioned. */
export const SOON_MS = 30 * 60 * 1000;

export interface OtherDraft {
  readonly draftId: string;
  readonly leagueId: string;
  readonly name: string;
  /** "is on now.", "starts in 12 min." */
  readonly when: string;
}

/** The first other draft that is on now or starts within half an hour. A start time just
 * passed is still mentioned for as long: the list is as old as the last visit to the
 * Draft page, so the draft may well be on. */
export function otherDraft(
  leagues: readonly SleeperUserLeague[],
  followed: string,
  now: number,
): OtherDraft | null {
  for (const draft of nextDrafts(leagues, now)) {
    if (draft.draftId === followed) continue;
    const { draftId, leagueId, name, start } = draft;
    const found = (when: string): OtherDraft => ({ draftId, leagueId, name, when });
    if (draft.onNow) return found("is on now.");
    if (start === null || start - now > SOON_MS || now - start > SOON_MS) continue;
    if (start <= now) return found("was due to start.");
    return found(`starts in ${Math.ceil((start - now) / 60_000)} min.`);
  }
  return null;
}
