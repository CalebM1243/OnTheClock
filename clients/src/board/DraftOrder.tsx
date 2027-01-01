/** The choice between our order and the draft's, and what the draft order says above and
 * between its rows. */
import { createContext, type JSX } from "preact";
import { useState } from "preact/hooks";

import type { BoardPlayer } from "../core/api.gen";
import { ordinal } from "../core/ordinal";
import type { Pick } from "../core/pick-order";
import { pickName, usualPick } from "./draft-order";

const ORDER_KEY = "ontheclock.board.order.v1";

export interface DraftSpot {
  /** The person's picks; empty when their spot is not set. */
  readonly picks: readonly Pick[];
  /** Opens "Your league" at the draft spot. */
  readonly setSpot: () => void;
  /** Where the chosen order is remembered. */
  readonly storage: {
    getItem(key: string): string | null;
    setItem(key: string, value: string): void;
  };
}

/** Null where there is no draft order to offer (an auction, a rookie list). */
export const DraftSpotContext = createContext<DraftSpot | null>(null);

/** How many picks the league's draft has: teams times roster spots. */
export const DraftLengthContext = createContext(Infinity);

export type Order = "value" | "draft";

/** The order chosen on this device; by value wherever the choice is not offered. */
export function useOrder(
  spot: DraftSpot | null,
  players: readonly BoardPlayer[],
): { readonly offered: boolean; readonly order: Order; readonly choose: (order: Order) => void } {
  const [chosen, setChosen] = useState<Order | null>(null);
  const offered = spot !== null && players.some((p) => usualPick(p) !== null);
  const order = offered ? (chosen ?? savedOrder(spot.storage)) : "value";
  const choose = (next: Order): void => {
    setChosen(next);
    try {
      spot?.storage.setItem(ORDER_KEY, next);
    } catch {
      // Blocked or full storage: the choice lasts until the page is left.
    }
  };
  return { offered, order, choose };
}

function savedOrder(storage: DraftSpot["storage"]): Order {
  try {
    return storage.getItem(ORDER_KEY) === "draft" ? "draft" : "value";
  } catch {
    return "value";
  }
}

export function OrderChoice(props: {
  readonly order: Order;
  readonly onOrder: (order: Order) => void;
}): JSX.Element {
  return (
    <div class="ot-chips otb-order" role="group" aria-label="Order">
      {(["value", "draft"] as const).map((order) => (
        <button
          key={order}
          type="button"
          class="otb-chip"
          aria-pressed={props.order === order}
          // A phone shows the draft's button alone (styles.ts): pressing it again goes back.
          onClick={() => props.onOrder(props.order === order ? "value" : order)}
        >
          {order === "value" ? "By value" : "In draft order"}
        </button>
      ))}
    </div>
  );
}

export function OrderWords({ spot }: { readonly spot: DraftSpot }): JSX.Element {
  return (
    <>
      <p class="otb-count">Where players usually go. It is not our ranking.</p>
      {spot.picks.length === 0 && (
        <p class="otb-count">
          <button type="button" class="otb-link" onClick={spot.setSpot}>
            Set your draft spot
          </button>{" "}
          to see your picks here.
        </p>
      )}
    </>
  );
}

/** "Your pick 3.05 · 29th overall"; picks with nobody between them share the line. */
export function PickLine({ picks }: { readonly picks: readonly Pick[] }): JSX.Element {
  const several = picks.length > 1;
  return (
    <h3 class="otb-yourpick">
      <span>
        Your pick{several ? "s" : ""} {listed(picks.map(pickName))}
      </span>{" "}
      <small>{listed(picks.map((p) => ordinal(p.pickNo)))} overall</small>
    </h3>
  );
}

function listed(words: readonly string[]): string {
  const last = words[words.length - 1] ?? "";
  return words.length < 2 ? last : `${words.slice(0, -1).join(", ")} and ${last}`;
}
