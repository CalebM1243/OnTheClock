/** The order the cards of "Your leagues" are in: it settles when every answer is in, and
 * stays while the person is scrolling or has touched the page. */
import { useEffect, useRef, useState } from "preact/hooks";

import { leagueKey, type MyLeague } from "./all-leagues";

/** `leagues` as listed until `settled`, then as in `best`. */
export function useOrder(
  leagues: readonly MyLeague[],
  best: readonly MyLeague[],
  settled: boolean,
): readonly MyLeague[] {
  const [order, setOrder] = useState<readonly string[] | null>(null);
  const touched = useRef(false);
  useEffect(() => {
    const touch = (): void => {
      touched.current = true;
    };
    const events = ["pointerdown", "keydown", "wheel", "touchmove"] as const;
    events.forEach((name) => addEventListener(name, touch, { passive: true }));
    return () => events.forEach((name) => removeEventListener(name, touch));
  }, []);
  const keys = best.map(leagueKey);
  useEffect(() => {
    if (settled && !touched.current) setOrder(keys);
  }, [settled, keys.join()]);
  if (order === null) return leagues;
  const at = new Map(order.map((key, i) => [key, i]));
  const place = (league: MyLeague): number => at.get(leagueKey(league)) ?? order.length;
  return [...leagues].sort((a, b) => place(a) - place(b));
}
