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

/** "id~POS~TEAM~name|…": the address names in full whoever the chart can't name again, so
 * that a reload or a sent link never drops him from his side. */
export function whoWords(players: readonly FoundPlayer[]): string | null {
  const one = (p: FoundPlayer): string =>
    [p.playerId, p.position ?? "", p.team ?? "", p.name.replace(/[|~]/g, " ")].join("~");
  return players.map(one).join("|") || null;
}

export function whoIn(search: string): readonly FoundPlayer[] {
  const code = (text: string): string | null => (/^[A-Z]{1,4}$/.test(text) ? text : null);
  const words = new URLSearchParams(search).get("who") ?? "";
  return words.split("|").flatMap((one) => {
    const [playerId = "", position = "", team = "", name = ""] = one.split("~");
    if (!/^[\w-]{1,12}$/.test(playerId) || name.trim() === "") return [];
    return [{ playerId, name: name.slice(0, 60), position: code(position), team: code(team) }];
  });
}

/** The players an address names in full start on their sides; the rest wait for the chart. */
function opened(
  carried: Readonly<Record<Side, readonly FoundPlayer[]>>,
  search: string,
): { readonly lists: Lists; readonly waiting: Named | null } {
  const ids = sidesIn(search);
  const who = whoIn(search);
  const here = named({ ...carried, team: [] }, ids, who);
  const known = new Set(who.map((p) => p.playerId));
  const rest = (side: Side): string[] => ids[side].filter((id) => !known.has(id));
  const waiting = { give: rest("give"), get: rest("get") };
  return { lists: here, waiting: waiting.give.length + waiting.get.length > 0 ? waiting : null };
}

/** One list set anew; its players leave the other two. */
export function withList(lists: Lists, which: List, players: readonly FoundPlayer[]): Lists {
  const moved = new Set(players.map((p) => p.playerId));
  const rest = (list: List): readonly FoundPlayer[] =>
    list === which ? players.map(bare) : lists[list].filter((p) => !moved.has(p.playerId));
  return { give: rest("give"), get: rest("get"), team: rest("team") };
}

/** The address's players, found in the chart, beside whoever was added meanwhile. */
function named(lists: Lists, ids: Named, players: readonly FoundPlayer[]): Lists {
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
  const [start] = useState(() => opened(takeTrade(storage), location.search));
  const [lists, setLists] = useState<Lists>(start.lists);
  const [waiting, setWaiting] = useState<Named | null>(start.waiting);
  const here = players !== null;
  useEffect(() => {
    if (waiting === null || players === null) return;
    setLists((was) => named(was, waiting, players));
    setWaiting(null);
  }, [waiting, here]);
  useEffect(() => {
    if (waiting !== null) return;
    const ids = (side: Side): string | null => lists[side].map((p) => p.playerId).join(",") || null;
    const charted = new Set(players?.map((p) => p.playerId));
    const others = [...lists.give, ...lists.get].filter((p) => !charted.has(p.playerId));
    inAddress({ give: ids("give"), get: ids("get"), who: whoWords(others) });
  }, [lists, waiting, here]);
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
