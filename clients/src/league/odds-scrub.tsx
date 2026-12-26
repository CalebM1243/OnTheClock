/**
 * The playoff-odds chart read by touch (chart-scrub.tsx): what its card says for a week, and
 * the dots on its lines.
 */
import type { ComponentChildren, JSX } from "preact";

import type { PlayoffOdds } from "../core/api.gen";
import { ScrubFrame, ScrubLine, type ScrubDot, type ScrubRow } from "./chart-scrub";
import { teamLabelFor } from "./names";
import { CHART, curveOf, percent, xAt, yAt, type Metric } from "./oddsChart";

/** What the card says for week `at`: you, the picked team, and the best of the rest. */
export function scrubRows(
  odds: PlayoffOdds,
  metric: Metric,
  picked: number | null,
  at: number,
): readonly ScrubRow[] {
  const settled = !odds.inSeason && metric === "playoffs" && at === odds.weeks.length - 1;
  const valueOf = (team: number): number | undefined => {
    const row = odds.teams.find((t) => t.team === team);
    return row === undefined ? undefined : curveOf(row, metric)[at];
  };
  const rows: ScrubRow[] = [];
  const add = (team: number | null, kind: ScrubRow["kind"]): void => {
    const value = team === null ? undefined : valueOf(team);
    if (team === null || value === undefined || rows.some((row) => row.team === team)) return;
    const name = kind === "mine" ? "You" : teamLabelFor(odds.teamNames, team, odds.mine);
    rows.push({ team, name, value: percent(value, settled), kind });
  };
  add(odds.mine, "mine");
  add(picked, "picked");
  const best = [...odds.teams]
    .filter((t) => rows.every((row) => row.team !== t.team))
    .sort((a, b) => (curveOf(b, metric)[at] ?? 0) - (curveOf(a, metric)[at] ?? 0))[0];
  add(best?.team ?? null, "best");
  return rows;
}

/** In the picture: the line at the marked week and a dot where each team's line crosses it. */
export function ScrubMarks(props: {
  readonly odds: PlayoffOdds;
  readonly metric: Metric;
  readonly picked: number | null;
  readonly at: number | null;
  readonly width: number;
}): JSX.Element | null {
  const { odds, metric, picked, at, width } = props;
  if (at === null) return null;
  const dots = odds.teams.flatMap((team) => {
    const value = curveOf(team, metric)[at];
    const kind: ScrubDot["kind"] =
      team.team === odds.mine ? "mine" : team.team === picked ? "picked" : "other";
    return value === undefined ? [] : [{ team: team.team, y: yAt(value), kind }];
  });
  return (
    <ScrubLine
      x={xAt(at, odds.weeks.length, width)}
      top={CHART.top}
      bottom={CHART.height - CHART.bottom}
      dots={dots}
    />
  );
}

/** The chart with its listening box around it; `children` draws the chart for the marked week. */
export function ScrubBox(props: {
  readonly odds: PlayoffOdds;
  readonly metric: Metric;
  readonly picked: number | null;
  readonly children: (at: number | null) => ComponentChildren;
}): JSX.Element {
  const { odds, metric, picked } = props;
  return (
    <ScrubFrame
      count={odds.weeks.length}
      sides={CHART}
      title={(at) => `After week ${odds.weeks[at] ?? ""}`}
      rows={(at) => scrubRows(odds, metric, picked, at)}
    >
      {props.children}
    </ScrubFrame>
  );
}
