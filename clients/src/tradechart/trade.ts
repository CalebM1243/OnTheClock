/** The players in the trade: the two sides and the rest of your team. Nobody is in two. */
import { useEffect, useState } from "preact/hooks";

import type { ChartPlayer, FoundPlayer } from "../core/api.gen";
import type { TextStore } from "../dashboard/remembered";
import { inAddress } from "../site/keep-choice";
import { takeTrade } from "../tradecheck/carry";
import { MAX_SIDE } from "../tradecheck/load";
import type { Side } from "./Rows";

export type List = Side | "team";
export type Lists = Readonly<Record<List, readonly FoundPlayer[]>>;
type Named = Readonly<Record<Side, readonly string[]>>;

/** The players an address names for the two sides; what makes no sense is left out. */
export function sidesIn(search: string): Named {
  const query = new URLSearchParams(search);
  const ids = (side: Side): string[] =>
    (query.get(side) ?? "").split(",").filter((id) => /^[\w-]{1,12}$/.test(id));
  const give = [...new Set(ids("give"))].slice(0, MAX_SIDE);
  const get = [...new Set(ids("get"))].filter((id) => !give.includes(id)).slice(0, MAX_SIDE);
  return { give, get };
}

const bare = ({ playerId, name, position, team }: FoundPlayer): FoundPlayer => ({
  playerId,
  name,
  position,
  team,
});

/** One list set anew; its players leave the other two. */
export function withList(lists: Lists, which: List, players: readonly FoundPlayer[]): Lists {
  const moved = new Set(players.map((p) => p.playerId));
  const rest = (list: List): readonly FoundPlayer[] =>
    list === which ? players.map(bare) : lists[list].filter((p) => !moved.has(p.playerId));
  return { give: rest("give"), get: rest("get"), team: rest("team") };
}

/** The address's players, found in the chart, beside whoever was added meanwhile. */
function named(lists: Lists, ids: Named, players: readonly ChartPlayer[]): Lists {
  const there = new Set([...lists.give, ...lists.get, ...lists.team].map((p) => p.playerId));
  const add = (side: Side): Lists => {
    const found = ids[side].flatMap((id) => players.find((p) => p.playerId === id) ?? []);
    const more = found.filter((p) => !there.has(p.playerId));
    return withList(lists, side, [...lists[side], ...more].slice(0, MAX_SIDE));
  };
  lists = add("give");
  return add("get");
}

export interface Trade extends Lists {
  readonly set: (which: List, players: readonly FoundPlayer[]) => void;
  readonly sideOf: (id: string) => Side | null;
  readonly full: Readonly<Record<Side, boolean>>;
  /** A tap on Give or Get: puts him there, takes him off, or moves him across. */
  readonly onPut: (player: FoundPlayer, side: Side) => void;
  readonly clear: () => void;
}

/** `players` is the chart's, `null` while there is none: an address's players wait for it. */
export function useTrade(players: readonly ChartPlayer[] | null, storage: TextStore): Trade {
  const [lists, setLists] = useState<Lists>(() => ({ ...takeTrade(storage), team: [] }));
  const [waiting, setWaiting] = useState<Named | null>(() => {
    const ids = sidesIn(location.search);
    return ids.give.length + ids.get.length > 0 ? ids : null;
  });
  const here = players !== null;
  useEffect(() => {
    if (waiting === null || players === null) return;
    setLists((was) => named(was, waiting, players));
    setWaiting(null);
  }, [waiting, here]);
  useEffect(() => {
    if (waiting !== null) return;
    const ids = (side: Side): string | null => lists[side].map((p) => p.playerId).join(",") || null;
    inAddress({ give: ids("give"), get: ids("get") });
  }, [lists, waiting]);
  const sideOf = (id: string): Side | null => {
    const on = (side: Side): boolean => lists[side].some((p) => p.playerId === id);
    return on("give") ? "give" : on("get") ? "get" : null;
  };
  const set = (which: List, next: readonly FoundPlayer[]): void =>
    setLists((was) => withList(was, which, next));
  const onPut = (player: FoundPlayer, side: Side): void => {
    const id = player.playerId;
    setLists((was) => {
      const others = was[side].filter((p) => p.playerId !== id);
      return withList(was, side, others.length < was[side].length ? others : [...others, player]);
    });
  };
  const full = { give: lists.give.length >= MAX_SIDE, get: lists.get.length >= MAX_SIDE };
  const clear = (): void => {
    setWaiting(null);
    setLists((was) => ({ ...was, give: [], get: [] }));
  };
  return { ...lists, set, sideOf, full, onPut, clear };
}
