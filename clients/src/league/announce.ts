/** What the League frame's status line is told (see ready-line.tsx). Kept apart so a read
 * hook can say "Up to date" without importing the tabs. */
export type Say = (text: string) => void;

const listeners = new Set<Say>();
let last = { text: "", at: Number.NEGATIVE_INFINITY };

/** Says `text` in the League frame's status line, if the League page is open. With
 * `once`, the same words twice within a second are one (This week asks for two reads at
 * once when Refresh is tapped). */
export function announceReady(text: string, once = false): void {
  const at = Date.now();
  if (once && text === last.text && at - last.at < 1000) return;
  last = { text, at };
  for (const listener of listeners) listener(text);
}

/** Hears what is announced; returns the way to stop. */
export function listen(say: Say): () => void {
  listeners.add(say);
  return () => void listeners.delete(say);
}
