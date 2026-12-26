/**
 * Reading the playoff-odds chart by touch: a finger dragged across it (or a mouse over it, or
 * the arrow keys) picks a week, a line stands at that week with a dot on every team's line,
 * and a small card says your chance then, the picked team's and the best one's. Letting go
 * puts the chart back. Up and down still scrolls the page.
 */
import type { ComponentChildren, JSX } from "preact";
import { useRef, useState } from "preact/hooks";

import type { PlayoffOdds } from "../core/api.gen";
import { teamLabelFor } from "./names";
import { CHART, curveOf, percent, xAt, yAt, type Metric } from "./oddsChart";

/** The week nearest to `x` (from the chart's left edge) of `count` weeks drawn `width` wide. */
export function weekAt(x: number, count: number, width: number): number {
  if (count <= 1) return 0;
  const span = width - CHART.left - CHART.right;
  const at = Math.round(((x - CHART.left) / span) * (count - 1));
  return Math.min(count - 1, Math.max(0, at));
}

/** Where an arrow key takes the mark from `at` (null: nothing marked yet, start at the newest). */
export function keyWeek(key: string, at: number | null, count: number): number | null {
  if (count === 0) return null;
  const from = at ?? count - 1;
  if (key === "ArrowLeft") return at === null ? from : Math.max(0, from - 1);
  if (key === "ArrowRight") return at === null ? from : Math.min(count - 1, from + 1);
  if (key === "Home") return 0;
  if (key === "End") return count - 1;
  return null;
}

export interface ScrubRow {
  readonly team: number;
  readonly name: string;
  readonly value: string;
  readonly kind: "mine" | "picked" | "best";
}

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

/** The card's words in one sentence, for a screen reader. */
export function scrubSpoken(week: number, rows: readonly ScrubRow[]): string {
  return `After week ${week}: ${rows.map((row) => `${row.name} ${row.value}`).join(", ")}.`;
}

export interface Scrub {
  /** The marked week's place in the list of weeks, or null. */
  readonly at: number | null;
  /** The chart's width when the week was marked. */
  readonly width: number;
}

const NONE: Scrub = { at: null, width: 0 };

/** The marked week, and the box that listens for the finger, the mouse and the keys. */
export function useScrub(count: number) {
  const box = useRef<HTMLDivElement>(null);
  const [scrub, setScrub] = useState<Scrub>(NONE);
  const widthNow = (): number =>
    box.current?.querySelector("svg")?.getBoundingClientRect().width ?? 0;
  const mark = (at: number | null): void => {
    if (at === null) return void setScrub(NONE);
    if (at !== scrub.at && navigator.maxTouchPoints > 0) navigator.vibrate?.(4);
    setScrub({ at, width: widthNow() });
  };
  const onPointer = (event: PointerEvent): void => {
    const rect = box.current?.querySelector("svg")?.getBoundingClientRect();
    if (rect === undefined || rect.width === 0) return;
    mark(weekAt(event.clientX - rect.left, count, rect.width));
  };
  const clear = (): void => mark(null);
  const onKey = (event: KeyboardEvent): void => {
    if (event.key === "Escape") return void clear();
    const next = keyWeek(event.key, scrub.at, count);
    if (next === null) return;
    event.preventDefault();
    mark(next);
  };
  const listeners = {
    onPointerDown: onPointer,
    onPointerMove: onPointer,
    onPointerUp: (event: PointerEvent) => {
      if (event.pointerType !== "mouse") clear();
    },
    onPointerLeave: clear,
    onPointerCancel: clear,
    onKeyDown: onKey,
    onBlur: clear,
  };
  return { box, scrub, listeners };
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
  const x = xAt(at, odds.weeks.length, width);
  const kindOf = (team: number): string =>
    team === odds.mine ? "mine" : team === picked ? "picked" : "other";
  return (
    <g class="otl-scrub-marks" aria-hidden="true">
      <line x1={x} x2={x} y1={CHART.top} y2={CHART.height - CHART.bottom} />
      {odds.teams.map((team) => {
        const value = curveOf(team, metric)[at];
        const kind = kindOf(team.team);
        return value === undefined ? null : (
          <circle
            key={team.team}
            data-kind={kind}
            cx={x}
            cy={yAt(value)}
            r={kind === "other" ? 3 : 6}
          />
        );
      })}
    </g>
  );
}

/** The card beside the line, on the side with more room. */
function ScrubCard(props: {
  readonly odds: PlayoffOdds;
  readonly rows: readonly ScrubRow[];
  readonly scrub: Scrub;
}): JSX.Element | null {
  const { odds, rows, scrub } = props;
  if (scrub.at === null) return null;
  const x = xAt(scrub.at, odds.weeks.length, scrub.width);
  const onRight = x < scrub.width / 2;
  const place = onRight ? { left: `${x + 12}px` } : { right: `${scrub.width - x + 12}px` };
  return (
    <div class="otl-scrub-card" style={place} aria-hidden="true">
      <b>After week {odds.weeks[scrub.at]}</b>
      {rows.map((row) => (
        <span key={row.team} data-kind={row.kind}>
          <i>{row.name}</i>
          <em>{row.value}</em>
        </span>
      ))}
    </div>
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
  const { box, scrub, listeners } = useScrub(odds.weeks.length);
  const rows = scrub.at === null ? [] : scrubRows(odds, metric, picked, scrub.at);
  const week = scrub.at === null ? undefined : odds.weeks[scrub.at];
  return (
    <div
      ref={box}
      class="otl-scrub"
      tabindex={0}
      role="group"
      aria-label="Chart. Drag across it, or use the left and right arrow keys, to read a week."
      data-noswipe=""
      {...listeners}
    >
      {props.children(scrub.at)}
      <ScrubCard odds={odds} rows={rows} scrub={scrub} />
      <p class="ot-sr" role="status">
        {week === undefined ? "" : scrubSpoken(week, rows)}
      </p>
    </div>
  );
}

export const SCRUB_CSS = `
.otl-scrub { position: relative; touch-action: pan-y; -webkit-user-select: none; user-select: none; -webkit-touch-callout: none; cursor: crosshair; border-radius: var(--ot-radius-md); }
.otl-scrub:focus-visible { outline: 2px solid var(--ot-focus); outline-offset: 2px; }
.otl-scrub-marks line { stroke: var(--ot-text-2); stroke-width: 1; stroke-dasharray: 3 3; }
.otl-scrub-marks circle { fill: var(--ot-text-2); stroke: var(--ot-surface); stroke-width: 1.5; }
.otl-scrub-marks circle[data-kind="mine"] { fill: var(--ot-series-1); stroke-width: 2.5; }
.otl-scrub-marks circle[data-kind="picked"] { fill: var(--ot-series-2); stroke-width: 2.5; }
.otl-scrub-card { position: absolute; top: 0; z-index: 1; display: grid; gap: 2px; min-width: 132px; max-width: 60%; padding: var(--ot-space-2) var(--ot-space-3); box-sizing: border-box; border: 1px solid var(--ot-line-strong); border-radius: var(--ot-radius-md); background: var(--ot-raised); box-shadow: 0 8px 24px rgb(0 0 0 / 0.3); font-size: var(--ot-text-sm); color: var(--ot-text-2); pointer-events: none; }
.otl-scrub-card b { color: var(--ot-muted); font-size: var(--ot-text-xs); font-weight: 600; }
.otl-scrub-card span { display: flex; justify-content: space-between; gap: var(--ot-space-3); }
.otl-scrub-card i { font-style: normal; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.otl-scrub-card em { font-style: normal; font-weight: 700; color: var(--ot-text); font-variant-numeric: tabular-nums; }
.otl-scrub-card span[data-kind="mine"] i { color: var(--ot-accent-mark); font-weight: 700; }
.otl-scrub-card span[data-kind="picked"] i { color: var(--ot-link); font-weight: 650; }
@supports ((-webkit-backdrop-filter: blur(1px)) or (backdrop-filter: blur(1px))) {
  .otl-scrub-card { background: color-mix(in srgb, var(--ot-raised) 78%, transparent); -webkit-backdrop-filter: blur(14px) saturate(1.5); backdrop-filter: blur(14px) saturate(1.5); }
}
@media (prefers-reduced-transparency: reduce), (forced-colors: active) { .otl-scrub-card { background: var(--ot-raised); -webkit-backdrop-filter: none; backdrop-filter: none; } }
@media (forced-colors: active) { .otl-scrub-marks line { stroke: CanvasText; } .otl-scrub-marks circle { fill: CanvasText; } }
@media print { .otl-scrub-card, .otl-scrub-marks { display: none; } }
`;
