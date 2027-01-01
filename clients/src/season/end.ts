/** Whether a league's season is over and how yours ended. A league with a bracket says so
 * in its playoff odds, once there is a champion. A guillotine league and a league without
 * playoffs have no bracket: the newest week recap says when their last week is done. */
import { useEffect, useState } from "preact/hooks";

import type { TransactionCard, WeekStory } from "../core/api.gen";
import { ordinal } from "../core/ordinal";
import { finishOf, type Finish } from "../league/finish";
import type { Failure, LeagueFetch, Platform } from "../league/load";
import { chopEnd } from "../league/off-season-facts";
import { loadPlayoffOdds } from "../league/oddsLoad";
import type { SeasonEnd } from "../league/recap-text";
import { noMatchupsSentence, noPlayoffsSentence } from "../league/season-over";
import { loadStory } from "../league/story-load";

export interface EndRead {
  readonly serverUrl: string;
  readonly fetch: LeagueFetch;
  readonly token: string;
  readonly platform: Platform;
  readonly leagueId: string;
  readonly username: string;
  readonly card: TransactionCard;
}

export type Ended =
  | ({ readonly kind: "over"; readonly finish: Finish | null } & SeasonEnd)
  | { readonly kind: "not-over" }
  | Failure;

/** Your place in a league without playoffs: by wins (a tie counts half), then points. */
export function placeIn(card: TransactionCard, team: number): string | null {
  const rows = card.luck?.teams ?? [];
  const mine = rows.find((t) => t.team === team);
  if (mine === undefined || rows.length < 2) return null;
  const wins = (t: typeof mine): number => t.wins + t.ties / 2;
  const ahead = rows.filter(
    (t) => wins(t) > wins(mine) || (wins(t) === wins(mine) && t.pointsFor > mine.pointsFor),
  );
  return `Finished ${ordinal(ahead.length + 1)} of ${rows.length}`;
}

/** How a league without a bracket ended, from its newest recap. */
export function endedByStory(story: WeekStory, card: TransactionCard): Ended {
  if (story.guillotine) {
    const end = chopEnd(story);
    if (end === null || end.champion === null) return { kind: "not-over" };
    return { kind: "over", finish: null, words: end.mine?.finish ?? null };
  }
  if (Math.max(0, ...story.finishedWeeks) < story.regularWeeks) return { kind: "not-over" };
  const team = card.mine ?? story.mine;
  return { kind: "over", finish: null, words: team === null ? null : placeIn(card, team) };
}

export async function loadEnded(read: EndRead): Promise<Ended> {
  const { serverUrl, fetch, token, platform, leagueId, username, card } = read;
  const league = { platform, leagueId, username };
  const odds = await loadPlayoffOdds(fetch, serverUrl, token, league);
  if (odds.kind === "ok") {
    const finish = finishOf(odds.odds);
    return finish === null ? { kind: "not-over" } : { kind: "over", finish, words: null };
  }
  const bracketless =
    odds.kind === "stale" &&
    (noPlayoffsSentence({ detail: odds.message }) !== null ||
      noMatchupsSentence({ detail: odds.message }) !== null);
  if (!bracketless) return odds.kind === "stale" ? { kind: "not-over" } : odds;
  const story = await loadStory(fetch, serverUrl, token, platform, leagueId, null, username);
  if (story.kind === "ok") return endedByStory(story.story, card);
  return story.kind === "none" ? { kind: "not-over" } : story;
}

/** `null` while it is read. */
export function useSeasonEnd(read: EndRead): Ended | null {
  const { serverUrl, fetch, token, platform, leagueId, username, card } = read;
  const [ended, setEnded] = useState<Ended | null>(null);
  useEffect(() => {
    let live = true;
    setEnded(null);
    void loadEnded(read).then((result) => {
      if (live) setEnded(result);
    });
    return () => {
      live = false;
    };
  }, [serverUrl, fetch, token, platform, leagueId, username, card]);
  return ended;
}
