/** The order the cards of "Your leagues" are in: it settles when every answer is in, and
 * stays while the person is scrolling or has touched the page. The settled order and each
 * card's height are kept on the device, so the next visit draws the cards where they will
 * end up from its first paint (issue #1644): nothing then moves unless a league's week has
 * changed since. */
import { useEffect, useRef, useState } from "preact/hooks";

import type { TextStore } from "../dashboard/remembered";
import { leagueKey, type MyLeague } from "./all-leagues";

/** Cleared with the saved league (site/saved-league.ts). */
export const ORDER_KEY = "ontheclock.league.order.v1";

/** How a list ended up last time: the cards' order, and how tall each one was in a window
 * `wide` px across (a height is only good for the width it was measured in). */
export interface KeptOrder {
  readonly keys: readonly string[];
  readonly wide: number;
  readonly tall: Readonly<Record<string, number>>;
  /** The leagues with no "Last week" line to show, when one was asked for. */
  readonly bare?: readonly string[];
}

/** The two lists of the page: the leagues being played, and the finished ones under them. */
export type Part = "playing" | "finished";

type Parts = Partial<Record<Part, Partial<KeptOrder> | null>>;

function readParts(storage: TextStore): Parts {
  const kept: unknown = JSON.parse(storage.getItem(ORDER_KEY) ?? "null");
  return typeof kept === "object" && kept !== null ? kept : {};
}

/** Damaged, blocked or missing counts as nothing kept. */
export function readOrder(storage: TextStore, part: Part): KeptOrder | null {
  try {
    const { keys, wide, tall, bare } = readParts(storage)[part] ?? {};
    if (!Array.isArray(keys) || !keys.every((key) => typeof key === "string")) return null;
    if (typeof wide !== "number" || typeof tall !== "object" || tall === null) return null;
    const sizes = Object.entries(tall).filter(([, px]) => typeof px === "number" && px > 0);
    const lines = Array.isArray(bare) ? bare.filter((key) => typeof key === "string") : [];
    return { keys, wide, tall: Object.fromEntries(sizes), bare: lines };
  } catch {
    return null;
  }
}

function keepOrder(storage: TextStore, part: Part, order: KeptOrder): void {
  try {
    storage.setItem(ORDER_KEY, JSON.stringify({ ...readParts(storage), [part]: order }));
  } catch {
    // Full or blocked storage: the next visit orders its cards when the answers are in.
  }
}

/** How tall a card was last time, where the window is as wide as it was then. */
export function keptHeight(kept: KeptOrder | null, key: string, wide: number): number | null {
  return kept !== null && kept.wide === wide ? (kept.tall[key] ?? null) : null;
}

/** The cards on the page by league, as tall as they stand. Cards mark themselves with
 * `data-league`. */
function heights(list: Element | null): Record<string, number> {
  const cards = [...(list?.querySelectorAll<HTMLElement>("[data-league]") ?? [])];
  const sized = cards.map((card) => [card.dataset.league ?? "", card.offsetHeight] as const);
  return Object.fromEntries(sized.filter(([key, px]) => key !== "" && px > 0));
}

/** `leagues` in the order of last time until `settled` (as listed on a first visit), then as
 * in `best`. `list` holds the cards, measured once they are in. */
export function useOrder(
  leagues: readonly MyLeague[],
  best: readonly MyLeague[],
  settled: boolean,
  storage: TextStore,
  part: Part,
  /** Which of them have no "Last week" line; `kept`: what was noted last time. */
  bareNow: (kept: readonly string[]) => readonly string[] = () => [],
): {
  readonly shown: readonly MyLeague[];
  readonly kept: KeptOrder | null;
  readonly list: { current: HTMLUListElement | null };
} {
  const [kept] = useState(() => readOrder(storage, part));
  const [order, setOrder] = useState<readonly string[] | null>(kept?.keys ?? null);
  const touched = useRef(false);
  const list = useRef<HTMLUListElement | null>(null);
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
  // For the next visit, also where this one keeps its cards under the person's finger. After
  // every drawing: a card still changes height when a later line of its week comes in.
  const noted = useRef("");
  useEffect(() => {
    // Not while the cards are off the page ("Your players"): their heights stay as kept.
    if (!settled || (list.current === null && keys.length > 0)) return;
    const bare = bareNow(kept?.bare ?? []);
    const order = { keys, wide: innerWidth, tall: heights(list.current), bare };
    const text = JSON.stringify(order);
    if (text !== noted.current) keepOrder(storage, part, order);
    noted.current = text;
  });
  if (order === null) return { shown: leagues, kept, list };
  const at = new Map(order.map((key, i) => [key, i]));
  const place = (league: MyLeague): number => at.get(leagueKey(league)) ?? order.length;
  return { shown: [...leagues].sort((a, b) => place(a) - place(b)), kept, list };
}
