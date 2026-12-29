/** Which points the free players are listed by, this week's or the next weeks' (issue #3095):
 * the two buttons, what is chosen until one is pressed, and what this week's order leaves out. */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import type { FreePlayersAnswer } from "../core/api.gen";
import { oneOf, useKept } from "../site/keep-choice";
import { ordinaryOrder, type FreeOrder } from "./free-groups";
import { meta } from "./more-meta";
import { overWeeks } from "./weeks";

/** How many of one position the server lists: those expected to score most over the weeks. */
const LISTED = 25;

/** This week's order of a list that was cut by the next weeks': someone good for this week
 * alone may be missing, so it says where the rest are. */
export function Cut(props: {
  readonly listed: number;
  readonly weeks: number;
  readonly onOpenTab: ((id: string) => void) | undefined;
}): JSX.Element | null {
  const { weeks, onOpenTab } = props;
  if (props.listed < LISTED) return null;
  return (
    <p class="otl-note">
      These are the {LISTED} best {overWeeks(weeks)}.{" "}
      {onOpenTab && (
        <button type="button" class="otl-free-rest" onClick={() => onOpenTab(meta("players").id)}>
          See all players
        </button>
      )}
    </p>
  );
}

/** Which number leads and sorts the list; nothing to choose where one week is all there is. */
function OrderButtons(props: {
  readonly weeks: number;
  readonly order: FreeOrder;
  readonly onOrder: (order: FreeOrder) => void;
}): JSX.Element | null {
  const { weeks, order, onOrder } = props;
  if (weeks <= 1) return null;
  const choices: readonly (readonly [FreeOrder, string])[] = [
    ["week", "This week"],
    ["ahead", `Next ${weeks} weeks`],
  ];
  return (
    <div class="otl-free-tabs otl-free-order" role="group" aria-label="Points">
      {choices.map(([one, words]) => (
        <button key={one} type="button" aria-pressed={one === order} onClick={() => onOrder(one)}>
          {words}
        </button>
      ))}
    </div>
  );
}

const AT_ORDER = oneOf<FreeOrder | null>("week", "ahead", null);

/** The order chosen, kept through a reload; until one is, what the day asks for. A list asked
 * for from an empty spot is for this week. */
export function useOrder(answer: FreePlayersAnswer | null, asked: boolean) {
  const [chosen, setChosen] = useKept("free.order", AT_ORDER, null);
  const [fromSpot, setFromSpot] = useState(asked);
  const weeks = answer?.weeks ?? 1;
  const ordinary = ordinaryOrder(weeks, answer?.players ?? [], Date.now());
  const order = weeks <= 1 || fromSpot ? "week" : (chosen ?? ordinary);
  const onOrder = (next: FreeOrder): void => {
    setFromSpot(false);
    setChosen(next);
  };
  return { order, buttons: <OrderButtons weeks={weeks} order={order} onOrder={onOrder} /> };
}
