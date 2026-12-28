/**
 * The players and pages this browser opened last (#2228), so site search can begin with them.
 * Kept on this device only: never sent, not part of the account, forgotten on sign-out
 * (site/saved-league.ts). A blocked or full store keeps nothing, without a word.
 */

import { browserStore, type BrowserStore as Store } from "./browser-store";

export const LATELY_KEY = "ontheclock.lately.v1";
/** As many of each as are kept. */
export const KEPT_MOST = 12;

export interface OpenedPlayer {
  readonly playerId: string;
  readonly name: string;
  readonly position: string | null;
  readonly team: string | null;
}

export interface Lately {
  /** Newest first. */
  readonly players: readonly OpenedPlayer[];
  /** Addresses as search lists them ("/app/board/", "/app/league/#odds"), newest first. A
   * page of a league is kept without the league, so it opens in the one chosen then. */
  readonly pages: readonly string[];
}

/** The page this window is on: search doesn't offer to go there. */
let here: string | null = null;

const textOrNull = (value: unknown): string | null => (typeof value === "string" ? value : null);

function player(value: unknown): OpenedPlayer | null {
  if (typeof value !== "object" || value === null) return null;
  const { playerId, name, position, team } = value as Record<string, unknown>;
  if (typeof playerId !== "string" || typeof name !== "string" || !playerId || !name) return null;
  return { playerId, name, position: textOrNull(position), team: textOrNull(team) };
}

const list = (value: unknown): readonly unknown[] => (Array.isArray(value) ? value : []);

export function lately(store: Store = browserStore()): Lately {
  let raw: unknown;
  try {
    raw = JSON.parse(store.getItem(LATELY_KEY) ?? "null");
  } catch {
    raw = null;
  }
  const held = (typeof raw === "object" && raw !== null ? raw : {}) as Record<string, unknown>;
  return {
    players: list(held.players)
      .map(player)
      .filter((one) => one !== null)
      .slice(0, KEPT_MOST),
    pages: list(held.pages)
      .filter((href): href is string => typeof href === "string")
      .slice(0, KEPT_MOST),
  };
}

function keep(change: (now: Lately) => Lately, store: Store): void {
  try {
    store.setItem(LATELY_KEY, JSON.stringify(change(lately(store))));
  } catch {
    // Full or blocked: search works without it.
  }
}

export function openedPlayer(one: OpenedPlayer, store: Store = browserStore()): void {
  const { playerId, name } = one;
  if (!playerId || !name) return;
  const row = { playerId, name, position: one.position, team: one.team };
  keep(
    (now) => ({
      ...now,
      players: [row, ...now.players.filter((p) => p.playerId !== playerId)].slice(0, KEPT_MOST),
    }),
    store,
  );
}

export function openedPage(href: string, store: Store = browserStore()): void {
  here = href;
  keep(
    (now) => ({
      ...now,
      pages: [href, ...now.pages.filter((p) => p !== href)].slice(0, KEPT_MOST),
    }),
    store,
  );
}

export const pageHere = (): string | null => here;

export function forgetLately(store: Store = browserStore()): void {
  try {
    store.removeItem(LATELY_KEY);
  } catch {
    // Blocked: nothing was kept.
  }
}
