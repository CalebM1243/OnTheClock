/** What a page adds to the player view so they can be put in the person's plan (#2712):
 * the Board gives it, other pages leave it out. */
import { createContext, type ComponentChildren } from "preact";
import { useContext } from "preact/hooks";

import type { TapPlayer } from "./Tap";

export const PlanAdd = createContext<((player: TapPlayer) => ComponentChildren) | null>(null);

export function PlanAddRow({ player }: { readonly player: TapPlayer }): ComponentChildren {
  return useContext(PlanAdd)?.(player) ?? null;
}
