/** The sheet for the trade chart's picture, fetched at the first press of its button. */
import type { JSX } from "preact";
import { useMemo } from "preact/hooks";

import { ShareSheet } from "./ShareSheet";
import { tradeChartCard, type TradeChartData } from "./trade-chart-card";

export function TradeChartSheet(
  props: TradeChartData & { readonly onClose: () => void },
): JSX.Element {
  const { give, get, players, weeks } = props;
  const card = useMemo(
    () => tradeChartCard({ give, get, players, weeks }),
    [give.map((p) => p.playerId).join(), get.map((p) => p.playerId).join(), players, weeks],
  );
  return <ShareSheet card={card} onClose={props.onClose} />;
}
