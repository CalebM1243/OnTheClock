/** Whether the page of both lineups (Versus.tsx) is open over the tab, and how to open and
 * leave it. It has its own place in the browser's history, so Back closes it. */
import { createContext } from "preact";

import type { LineupOut } from "../core/api.gen";

export interface Both {
  readonly shown: boolean;
  /** The team whose game was asked for; `null`: my own. */
  readonly team: string | null;
  /** Opens my game, or `team`'s. */
  readonly open: (team?: string) => void;
  /** Steps to another game on the open page: Back still leaves the page. */
  readonly pick: (team: string | null) => void;
  readonly close: () => void;
  /** Nothing to show any more: this entry becomes the tab, so Back does not return here. */
  readonly gone: () => void;
}

/** `null` where there is no such page (a lone view in a test). */
export const BothContext = createContext<Both | null>(null);

export const BOTH_LABEL = "Both lineups";

const MARK = "/both";

/** The tabs whose matchup card opens it. */
const FROM = ["week", "lineup"];

export const bothOver = (tab: string): string => `${tab}${MARK}`;

/** A page as kept in history: the tab, and whether both lineups are open over it. */
export function splitBoth(id: string): { readonly tab: string; readonly both: boolean } {
  const tab = id.endsWith(MARK) ? id.slice(0, -MARK.length) : id;
  return tab !== id && FROM.includes(tab) ? { tab, both: true } : { tab: id, both: false };
}

/** There are two lineups to see: an opponent, and a team that is still playing. */
export const hasBoth = (lineup: LineupOut): boolean =>
  lineup.opponent !== null && !lineup.survive && lineup.best.length > 0;
