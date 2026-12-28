/** "What if" and its questions: another team's schedule, best lineups, or no trades. With
 * nothing to replay for the first two, the page is the trades' one alone. */
import type { JSX } from "preact";
import { useMemo, useState } from "preact/hooks";

import type { TransactionCard } from "../core/api.gen";
import { swapsOf } from "./schedule-swap";
import { ScheduleSwap } from "./ScheduleSwap";
import { WhatIfLineups } from "./WhatIfLineups";

const VIEWS = [
  ["schedules", "Schedules"],
  ["lineups", "Lineups"],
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
  // Best ball plays the best lineup already.
  const views = VIEWS.filter(([value]) => value !== "lineups" || card.regret?.bestBall !== true);
  const view = chosen ?? (card.whatif === null ? "schedules" : "trades");
  return (
    <>
      <div class="ot-seg otw-views" role="group" aria-label="What if">
        {views.map(([value, words]) => (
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
      {view === "trades" && trades}
      {view === "lineups" && <WhatIfLineups card={card} />}
      {view === "schedules" && (
        <ScheduleSwap swaps={swaps} names={card.teamNames} mine={card.mine} />
      )}
    </>
  );
}
