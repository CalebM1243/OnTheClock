/** A player's name typed into site search (site/Jump.tsx), handed to "Look up a player" on
 * Waivers, which takes it once. Kept in memory only, and only for a minute: a league whose
 * Waivers tab has no such card must not look him up much later. */
const KEPT_MS = 60_000;

let wish: { readonly name: string; readonly at: number } | null = null;
const waiting = new Set<() => void>();

export function wishFind(name: string, now: number = Date.now()): void {
  wish = { name, at: now };
  waiting.forEach((tell) => tell());
}

/** Whether a name is waiting to be taken: the card that holds the field opens it. */
export const findWished = (): boolean => wish !== null;

export function takeFindWish(now: number = Date.now()): string | null {
  const taken = wish;
  wish = null;
  return taken !== null && now - taken.at <= KEPT_MS ? taken.name : null;
}

/** Tells an open card that a name has come; returns the way to stop. */
export function onFindWish(tell: () => void): () => void {
  waiting.add(tell);
  return () => waiting.delete(tell);
}
