/** The chart's Share button: the sheet and the drawing load at the first press. */
import type { JSX } from "preact";

import { ShareButton } from "../share/OpenShare";
import type { StatsChartData } from "../share/stats-chart-card";

const SCORING: Readonly<Record<string, string>> = { ppr: "PPR", half: "Half PPR", std: "Standard" };

export function ChartShare(props: {
  readonly data: Omit<StatsChartData, "about">;
  readonly season: number;
  readonly scoring: string;
  readonly per: "total" | "game";
}): JSX.Element {
  const each = props.per === "game" ? " · a game" : "";
  const about = `${props.season} · ${SCORING[props.scoring] ?? props.scoring}${each}`;
  return (
    <ShareButton
      load={() => import("./StatsChartSheet").then((m) => m.StatsChartSheet)}
      sheet={{ data: { ...props.data, about } }}
    />
  );
}
