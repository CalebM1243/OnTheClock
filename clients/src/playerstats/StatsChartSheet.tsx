/** The sheet a chart's Share button opens. */
import type { JSX } from "preact";
import { useMemo } from "preact/hooks";

import { ShareSheet } from "../share/ShareSheet";
import { statsChartCard, type StatsChartData } from "../share/stats-chart-card";

export function StatsChartSheet(props: {
  readonly data: StatsChartData;
  readonly onClose: () => void;
}): JSX.Element {
  const card = useMemo(() => statsChartCard(props.data), [props.data]);
  return <ShareSheet card={card} onClose={props.onClose} />;
}
