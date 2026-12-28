/** "What if" and its two questions: another team's schedule, or no trades. With nothing to
 * replay for the schedules, the page is the trades' one alone. */
import type { JSX } from "preact";
import { useMemo, useState } from "preact/hooks";

import type { TransactionCard } from "../core/api.gen";
import { swapsOf } from "./schedule-swap";
import { ScheduleSwap } from "./ScheduleSwap";

const VIEWS = [
  ["schedules", "Schedules"],
  ["trades", "Trades"],
] as const;
type View = (typeof VIEWS)[number][0];

export function WhatIfPage(props: {
  readonly card: TransactionCard;
  /** The trades' page, or what stands in its place. */
  readonly trades: JSX.Element;
}): JSX.Element {
  const { card, trades } = props;
  const swaps = useMemo(() => swapsOf(card), [card]);
  const [chosen, setView] = useState<View | null>(null);
  if (swaps === null) return trades;
  const view = chosen ?? (card.whatif === null ? "schedules" : "trades");
  return (
    <>
      <div class="ot-seg otw-views" role="group" aria-label="What if">
        {VIEWS.map(([value, words]) => (
          <button
            key={value}
            type="button"
            aria-pressed={value === view}
            onClick={() => setView(value)}
          >
            {words}
          </button>
        ))}
      </div>
      {view === "trades" ? (
        trades
      ) : (
        <ScheduleSwap swaps={swaps} names={card.teamNames} mine={card.mine} />
      )}
    </>
  );
}
