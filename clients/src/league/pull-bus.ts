/** What a pull down on the League page reads again: each answer on screen that keeps itself
 * current (keep-current.tsx) lists its own read here while it is shown. */
type Ask = () => Promise<unknown>;

const asks = new Set<Ask>();

/** Lists a read; the returned function takes it off again. */
export function onPull(ask: Ask): () => void {
  asks.add(ask);
  return () => {
    asks.delete(ask);
  };
}

/** Reads everything listed again and settles when the last answer is in. False: nothing on
 * screen reads itself again, so the caller starts the page afresh instead. */
export async function pullAll(): Promise<boolean> {
  if (asks.size === 0) return false;
  await Promise.all([...asks].map((ask) => ask().catch(() => undefined)));
  return true;
}
