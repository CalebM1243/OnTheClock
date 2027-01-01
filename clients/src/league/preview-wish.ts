/** The preview an address asked for (`#preview`, deep-link.ts), handed to This week, which
 * takes it once. Kept in memory only, and only for a minute. */
const KEPT_MS = 60_000;

let wished: number | null = null;
const waiting = new Set<() => void>();

export function wishPreview(now: number = Date.now()): void {
  wished = now;
  waiting.forEach((tell) => tell());
}

export function takePreviewWish(now: number = Date.now()): boolean {
  const at = wished;
  wished = null;
  return at !== null && now - at <= KEPT_MS;
}

/** Tells an open page that the preview has been asked for; returns the way to stop. */
export function onPreviewWish(tell: () => void): () => void {
  waiting.add(tell);
  return () => waiting.delete(tell);
}
