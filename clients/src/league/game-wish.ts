/** A game an address asked for (`#nfl-games/{week}/{home}`, deep-link.ts), handed to "NFL
 * games", which takes it once. Kept in memory only, and only for a minute. */
export interface GameAsked {
  readonly week: number;
  readonly home: string;
}

const KEPT_MS = 60_000;

let wish: { readonly game: GameAsked; readonly at: number } | null = null;
const waiting = new Set<() => void>();

export function wishGame(game: GameAsked, now: number = Date.now()): void {
  wish = { game, at: now };
  waiting.forEach((tell) => tell());
}

export function takeGameWish(now: number = Date.now()): GameAsked | null {
  const taken = wish;
  wish = null;
  return taken !== null && now - taken.at <= KEPT_MS ? taken.game : null;
}

/** Tells an open page that a game has been asked for; returns the way to stop. */
export function onGameWish(tell: () => void): () => void {
  waiting.add(tell);
  return () => waiting.delete(tell);
}
