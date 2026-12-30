/** What the Board adds to the player view so the person can make a call of their own on him
 * (#3111): the part itself, and the list as it is now, since a call changes it under the
 * open view. Other pages leave it out. */
import { createContext, type ComponentChildren } from "preact";
import { useContext } from "preact/hooks";

import type { BoardOut } from "../core/api.gen";
import type { Facts, TapPlayer } from "./Tap";

export interface Calling {
  /** `null` while the list is on its way. */
  readonly board: BoardOut | null;
  readonly part: (player: TapPlayer) => ComponentChildren;
}

export const YourCalls = createContext<Calling | null>(null);

export function YourCallRow({ player }: { readonly player: TapPlayer }): ComponentChildren {
  return useContext(YourCalls)?.part(player) ?? null;
}

/** His facts by the list as it is now, not as it was when he was opened. */
export function useFresh(facts: Facts): Facts {
  const board = useContext(YourCalls)?.board ?? null;
  return board === null ? facts : (facts.by?.(board) ?? facts);
}
