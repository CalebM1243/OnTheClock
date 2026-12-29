/**
 * Watches what the League page reads for a league that isn't there (404): every tab reads
 * through the one `fetch`, so one place can say so for all of them.
 */
import { useRef, useState } from "preact/hooks";

import { hostAnswered } from "../core/host-answer";
import type { LeagueFetch, Platform } from "./load";
import {
  chosenNow,
  forgetLinked,
  linkAnswered,
  undoLink,
  type Chosen,
  type LinkStore,
} from "./linked";

/** The reads whose 404 means "no such league, or no team of yours in it". */
const READS =
  /\/api\/v1\/(sleeper|espn)\/leagues\/(\d+)\/(?:lineup|waivers|playoff-odds|transactions|rivalries|history|records|claims|built|awards|prizes|trade-league)(?=\?|$)/;

export interface Gone {
  readonly platform: Platform;
  readonly leagueId: string;
  /** The league chosen before the link that led here, already put back; null: none. */
  readonly back: Chosen | null;
  /** Opens the linked league again; null: no link led here. */
  readonly redo: (() => void) | null;
}

export interface GoneWatch {
  readonly fetch: LeagueFetch;
  readonly gone: Gone | null;
  /** A league was chosen or a link followed: the block goes. `picked`: by the person here,
   * whose first 404 keeps the page's own words (a mistyped username gives one too). */
  readonly reset: (picked: boolean) => void;
}

/** What to say of a league that isn't there, with the one before it put back; null when the
 * tab's own words stay: an ESPN league we never read, with no other to offer. */
function whereFrom(storage: LinkStore, platform: Platform, leagueId: string): Gone | null {
  const undone = undoLink(storage, platform, leagueId);
  const back = undone?.back ?? null;
  if (platform === "espn" && back === null) {
    undone?.redo();
    return null;
  }
  return { platform, leagueId, back, redo: undone?.redo ?? null };
}

const beneath = new WeakMap<LeagueFetch, LeagueFetch>();

/** The fetch under a watched one, for a read nobody asked to see: its 404 must not put the
 * notice in the open page's place. */
export const unwatched = (fetch: LeagueFetch): LeagueFetch => beneath.get(fetch) ?? fetch;

/** `fetch`, telling of each league it reads: that it answered, or that it isn't there. */
function watching(
  latest: { readonly current: LeagueFetch },
  storage: LinkStore,
  notFound: (platform: Platform, leagueId: string) => void,
): LeagueFetch {
  return async (url, init) => {
    const answer = await latest.current(url, init);
    const read = READS.exec(url);
    if (read === null) return answer;
    const [platform, leagueId] = [read[1] as Platform, read[2] as string];
    if (answer.status === 200) linkAnswered(storage, platform, leagueId);
    // The hosting's own 404 (the server is switched off) says nothing about the league.
    else if (answer.status === 404 && !(await hostAnswered(answer))) notFound(platform, leagueId);
    return answer;
  };
}

export function useGoneWatch(fetch: LeagueFetch, storage: LinkStore): GoneWatch {
  const [gone, setGone] = useState<Gone | null>(null);
  const picked = useRef(false);
  const latest = useRef(fetch);
  latest.current = fetch;
  const [watched] = useState(() => {
    const told = watching(latest, storage, (platform, leagueId) => {
      const now = chosenNow(storage);
      // A late answer for a league no longer chosen says nothing about this page.
      if (picked.current || now?.platform !== platform || now.leagueId !== leagueId) return;
      const found = whereFrom(storage, platform, leagueId);
      if (found !== null) setGone(found);
    });
    beneath.set(told, (url, init) => latest.current(url, init));
    return told;
  });
  const reset = (byPerson: boolean): void => {
    if (byPerson) forgetLinked(storage); // the person's own at once
    picked.current = byPerson;
    setGone(null);
  };
  return { fetch: watched, gone, reset };
}
