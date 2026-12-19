/**
 * Geometry and wording for the playoff-odds chart: pure functions, so the picture can
 * be tested without a browser.
 */
import type { Readout } from "./chartkit";
import type { OddsSwingOut, OddsTeamOut, PlayoffOdds } from "../core/api.gen";

export const CHART = { width: 720, height: 360, left: 44, right: 64, top: 16, bottom: 36 } as const;

export type Metric = "playoffs" | "title";

/** x of the i-th of n weeks. One week sits in the middle. */
export function xAt(index: number, count: number): number {
  const span = CHART.width - CHART.left - CHART.right;
  return count <= 1 ? CHART.left + span / 2 : CHART.left + (span * index) / (count - 1);
}

/** y of a chance between 0 and 1 (1 at the top). */
export function yAt(chance: number): number {
  const span = CHART.height - CHART.top - CHART.bottom;
  return CHART.top + span * (1 - Math.min(1, Math.max(0, chance)));
}

export function pathOf(values: readonly number[]): string {
  return values
    .map((v, i) => `${i === 0 ? "M" : "L"}${xAt(i, values.length).toFixed(1)},${yAt(v).toFixed(1)}`)
    .join(" ");
}

export function percent(chance: number): string {
  const value = chance * 100;
  if (value > 0 && value < 1) return "<1%";
  if (value > 99 && value < 100) return ">99%";
  return `${Math.round(value)}%`;
}

export function curveOf(team: OddsTeamOut, metric: Metric): readonly number[] {
  return metric === "title" ? team.title : team.playoffs;
}

/** "Team 3: playoff odds up 38 points in week 7 (24% to 62%)". */
export function swingText(odds: PlayoffOdds, swing: OddsSwingOut): string {
  const team = odds.teams.find((t) => t.team === swing.team);
  const at = odds.weeks.indexOf(swing.week);
  const after = team?.playoffs[at];
  const before = team?.playoffs[at - 1];
  const points = Math.round(Math.abs(swing.change) * 100);
  const range =
    before === undefined || after === undefined ? "" : ` (${percent(before)} to ${percent(after)})`;
  return `Team ${swing.team}: playoff odds ${swing.change >= 0 ? "up" : "down"} ${points} points in week ${swing.week}${range}`;
}

/** A line's label at its right end; teams whose labels would touch are nudged apart. */
export function labelRows(
  teams: readonly OddsTeamOut[],
  metric: Metric,
  gap = 13,
): ReadonlyMap<number, number> {
  const rows = teams
    .map((t) => ({ team: t.team, y: yAt(curveOf(t, metric).at(-1) ?? 0) }))
    .sort((a, b) => a.y - b.y || a.team - b.team);
  for (let i = 1; i < rows.length; i++) {
    const prev = rows[i - 1];
    const row = rows[i];
    if (prev && row && row.y - prev.y < gap) row.y = prev.y + gap;
  }
  // Labels pushed past the bottom edge move back up, pushing the ones above them.
  const bottom = CHART.height - CHART.bottom;
  for (let i = rows.length - 1; i >= 0; i--) {
    const row = rows[i];
    const below = rows[i + 1];
    if (row) row.y = Math.min(row.y, below ? below.y - gap : bottom);
  }
  return new Map(rows.map((r) => [r.team, r.y]));
}

/** The summary a screen reader gets for the whole chart. */
export function chartSummary(odds: PlayoffOdds, metric: Metric): string {
  const last = odds.teams
    .map((t) => ({ team: t.team, value: curveOf(t, metric).at(-1) ?? 0 }))
    .sort((a, b) => b.value - a.value);
  const lead = last[0];
  const what = metric === "title" ? "title" : "playoff";
  return (
    `Line chart of each team's ${what} chances after each of ${odds.weeks.length} weeks.` +
    (lead ? ` Highest now: Team ${lead.team} at ${percent(lead.value)}.` : "")
  );
}

/** What pointing at `px` shows: the week nearest it and every team's chance that week,
 * best first, with your team and the picked team in their chart colours. */
export function oddsReadout(
  odds: PlayoffOdds,
  metric: Metric,
  picked: number | null,
  px: number,
): Readout | null {
  const count = odds.weeks.length;
  const span = CHART.width - CHART.left - CHART.right;
  const i = count <= 1 ? 0 : Math.round(((px - CHART.left) / span) * (count - 1));
  if (i < 0 || i >= count) return null;
  const rows = odds.teams
    .map((t) => ({ team: t.team, value: curveOf(t, metric)[i] ?? 0 }))
    .sort((a, b) => b.value - a.value || a.team - b.team)
    .map((r) => ({
      colour: r.team === odds.mine ? "#ffb224" : r.team === picked ? "#4d8ff0" : "#6b7585",
      name: r.team === odds.mine ? `Team ${r.team} (you)` : `Team ${r.team}`,
      value: percent(r.value),
    }));
  return { x: xAt(i, count), title: `After week ${odds.weeks[i]}`, rows };
}
