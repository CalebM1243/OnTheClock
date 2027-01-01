/**
 * A player's own address on League: the tab's, then `/p/{id}` (`#waivers/p/4866`), so that
 * a reload or a sent link opens him again (issue #2002). It is after the `#`, so no id
 * reaches a server's request log. A link that was followed is held here until the page that
 * can show him is drawn.
 */

/** A Sleeper number, a defense's team, or an ESPN number (its defenses are negative). */
const PLAYER_ID = /^-?[A-Za-z0-9]{1,20}$/;

export const isPlayerId = (id: string | undefined): id is string => PLAYER_ID.test(id ?? "");

export const playerHash = (tab: string, id: string): string => `#${tab}/p/${id}`;

const KEPT_MS = 60_000;
let wish: { readonly id: string; readonly at: number } | null = null;
const waiting = new Set<() => void>();

export function wishPlayer(id: string, now: number = Date.now()): void {
  wish = { id, at: now };
  waiting.forEach((tell) => tell());
}

export function takePlayerWish(now: number = Date.now()): string | null {
  const taken = wish;
  wish = null;
  return taken !== null && now - taken.at <= KEPT_MS ? taken.id : null;
}

/** Tells an open page that a player has been asked for; returns the way to stop. */
export function onPlayerWish(tell: () => void): () => void {
  waiting.add(tell);
  return () => waiting.delete(tell);
}
