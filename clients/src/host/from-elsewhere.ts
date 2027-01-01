/** What Host a draft can start from: the order just drawn on Draft order, and the league
 * the person has chosen. Names stay in this browser: never in an address or on the server. */
import type { TextStore } from "../dashboard/remembered";
import { loadKept } from "../order/keep";
import { SHEET_SLOTS } from "../cheatsheet/settings";
import { loadSetupWithLeague } from "../site/league-link";
import { MAX_ROUNDS, type Setup, type Spot, SPOTS } from "./model";

/** A draw older than this is not offered: it was for another evening. */
export const DRAW_KEPT_MS = 24 * 60 * 60 * 1000;

export interface Drawn {
  /** First pick first. */
  readonly names: readonly string[];
  readonly at: number;
}

/** The order last drawn on Draft order, once all of it has been shown and for a day. */
export function drawnOrder(store: TextStore, now: number): Drawn | null {
  const { drawn } = loadKept(store);
  if (drawn === null || drawn.shown < drawn.names.length) return null;
  return now - drawn.at < DRAW_KEPT_MS ? { names: drawn.names, at: drawn.at } : null;
}

export interface LeagueRules {
  readonly lineup: Setup["lineup"];
  readonly rounds: number;
  readonly snake: boolean;
  readonly auction: boolean;
  /** Each team's money, in an auction league. */
  readonly budget: number;
  /** Spots of the league that this page has no column for, by name. */
  readonly leftOut: readonly string[];
}

/** The chosen league's lineup and rounds, or null when its settings were never read. */
export function leagueRules(store: TextStore): LeagueRules | null {
  const setup = loadSetupWithLeague(store);
  if (setup.source.kind === "typed" || !setup.settingsRead) return null;
  const known = new Set<string>(SPOTS);
  const lineup = Object.fromEntries(
    SPOTS.map((spot: Spot) => [spot, setup.slots[spot] ?? 0]),
  ) as Setup["lineup"];
  const others = SHEET_SLOTS.filter(([slot]) => !known.has(slot) && (setup.slots[slot] ?? 0) > 0);
  const all = SHEET_SLOTS.reduce((sum, [slot]) => sum + (setup.slots[slot] ?? 0), 0);
  return {
    lineup,
    // Every spot is drafted for, those with no column here too.
    rounds: Math.min(MAX_ROUNDS, Math.max(1, all + setup.defenders)),
    snake: setup.linear !== true,
    auction: setup.auction,
    budget: setup.budget,
    leftOut: [
      ...others.map(([, label]) => label),
      ...(setup.defenders > 0 ? ["individual defenders"] : []),
    ],
  };
}
