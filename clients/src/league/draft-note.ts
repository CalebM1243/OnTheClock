/**
 * The drafts still to come among the person's leagues, kept when a list of leagues comes
 * back, so another league's page can say one is about to start (OtherDraft.tsx) without
 * asking again. Apart from several.ts, which every page loads early.
 */
import type { TextStore } from "../dashboard/remembered";
import type { MyLeague, MyLeagues } from "./all-leagues";

export const DRAFTS_KEY = "ontheclock.league.drafts.v1";

export interface KeptDraft {
  readonly platform: MyLeague["platform"];
  readonly leagueId: string;
  readonly name: string;
  /** Only Sleeper has a draft page to open before the room is up. */
  readonly draftId: string | null;
  readonly start: number | null;
  readonly onNow: boolean;
}

export interface DraftNote {
  readonly at: number;
  readonly drafts: readonly KeptDraft[];
}

/** Nothing is kept from a list that came back in part (as the count of leagues). */
export function keepDrafts(store: TextStore, mine: MyLeagues, now: number): void {
  if (mine.failed.length > 0 || mine.needsKey !== null) return;
  const drafts: KeptDraft[] = mine.leagues
    .filter((league) => league.undrafted && !league.over)
    .map((league) => ({
      platform: league.platform,
      leagueId: league.leagueId,
      name: league.name,
      draftId: league.draftId ?? null,
      start: league.draftAt,
      onNow: league.onNow === true,
    }));
  try {
    store.setItem(DRAFTS_KEY, JSON.stringify({ at: now, drafts }));
  } catch {
    // Not kept: no notice until the next list.
  }
}
