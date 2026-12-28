/**
 * How he is used: his share of the snaps week by week, what was thrown and handed to him in
 * his last games, and one sentence when his share has clearly changed. It describes; it gives
 * no advice. A number the stats don't have is a dash, never a 0.
 */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import type { PlayerUsage } from "../core/api.gen";

// Here, not with the sheet's styles: the prep pages open the sheet too and never show this.
const CSS = `
.otv .otv-usage h3 { font-family: var(--ot-font-head); font-size: var(--ot-text-lg); font-weight: 700; line-height: 1.3; }
.otv .otv-changed { margin-top: var(--ot-space-1); font-size: var(--ot-text-base); line-height: 1.45; }
.otv .otv-share { margin: var(--ot-space-3) 0 0; }
.otv-share svg { display: block; width: 100%; height: auto; }
.otv-share line { stroke: var(--ot-axis); }
.otv-share polyline { fill: none; stroke: var(--ot-text); stroke-width: 1.5; }
.otv-share circle { fill: var(--ot-text); }
.otv-share figcaption { display: flex; justify-content: space-between; gap: var(--ot-space-2); margin-top: 2px; color: var(--ot-muted); font-size: var(--ot-text-xs); font-variant-numeric: tabular-nums; }
.otv .otv-used { display: table; width: 100%; margin-top: var(--ot-space-3); border-collapse: collapse; font-size: var(--ot-text-sm); font-variant-numeric: tabular-nums; }
.otv-used :is(th, td) { padding: var(--ot-space-2) 0 var(--ot-space-2) var(--ot-space-1); border-top: 1px solid var(--ot-line); text-align: right; font-weight: 400; }
.otv .otv-used thead th { border-top: 0; letter-spacing: normal; text-transform: none; color: var(--ot-muted); font-size: var(--ot-text-xs); vertical-align: bottom; }
.otv-used tr > :first-child { padding-left: 0; text-align: left; color: var(--ot-text-2); }
.otv .otv-used-key { margin-top: var(--ot-space-1); color: var(--ot-muted); font-size: var(--ot-text-xs); }
.otv-usage > .ot-btn { margin-top: var(--ot-space-2); width: 100%; }
`;

const RECENT = 3;
const CLEAR = 10;
/** Under this in his last game he likely left it, so no sentence is drawn from it. */
const LEFT_EARLY = 20;
const ROWS = 5;

interface Share {
  readonly week: number;
  readonly snaps: number;
}

function shares(usage: readonly PlayerUsage[]): Share[] {
  return usage.flatMap(({ week, snaps }) => (snaps === undefined ? [] : [{ week, snaps }]));
}

function mean(weeks: readonly Share[]): number {
  return Math.round(weeks.reduce((sum, one) => sum + one.snaps, 0) / weeks.length);
}

/** "Snaps: 71% over the last 3 games, 48% before.", when the change is clear. */
export function usageSentence(usage: readonly PlayerUsage[]): string | null {
  const known = shares(usage);
  const before = known.slice(0, -RECENT);
  const last = known.at(-1);
  if (before.length < RECENT || last === undefined || last.snaps < LEFT_EARLY) return null;
  const now = mean(known.slice(-RECENT));
  const then = mean(before);
  if (Math.abs(now - then) < CLEAR) return null;
  return `Snaps: ${now}% over the last ${RECENT} games, ${then}% before.`;
}

const WIDE = 300;
const HIGH = 44;
const EDGE = 4;

function Line(props: { readonly known: readonly Share[] }): JSX.Element {
  const { known } = props;
  const first = known[0]?.week ?? 0;
  const last = known.at(-1)?.week ?? 0;
  const x = (week: number): number => EDGE + ((week - first) / (last - first)) * (WIDE - 2 * EDGE);
  const y = (snaps: number): number => EDGE + (1 - snaps / 100) * (HIGH - 2 * EDGE);
  const points = known.map((one) => `${x(one.week)},${y(one.snaps)}`).join(" ");
  const words = known.map((one) => `week ${one.week}, ${one.snaps}%`).join("; ");
  return (
    <figure class="otv-share">
      <svg
        viewBox={`0 0 ${WIDE} ${HIGH}`}
        role="img"
        aria-label={`Share of snaps by week: ${words}.`}
      >
        <line x1="0" x2={WIDE} y1={y(0)} y2={y(0)} />
        <polyline points={points} />
        {known.map((one) => (
          <circle key={one.week} cx={x(one.week)} cy={y(one.snaps)} r="3" />
        ))}
      </svg>
      <figcaption aria-hidden="true">
        <span>Week {first}</span>
        <span>Share of snaps</span>
        <span>
          Week {last}: {known.at(-1)?.snaps}%
        </span>
      </figcaption>
    </figure>
  );
}

const COLUMNS = [
  { key: "passes", name: "Passes" },
  { key: "snaps", name: "Snaps" },
  { key: "targets", name: "Targets" },
  { key: "carries", name: "Carries" },
  { key: "nearGoal", name: "Near goal" },
] as const;

type Column = (typeof COLUMNS)[number];

function Cell(props: { readonly week: PlayerUsage; readonly column: Column }): JSX.Element {
  const value = props.week[props.column.key];
  if (value === undefined)
    return (
      <td>
        <span aria-hidden="true">–</span>
        <span class="ot-sr">not given</span>
      </td>
    );
  return <td>{props.column.key === "snaps" ? `${value}%` : value}</td>;
}

function Table(props: { readonly usage: readonly PlayerUsage[] }): JSX.Element {
  const [all, setAll] = useState(false);
  const newest = [...props.usage].reverse();
  const rows = all ? newest : newest.slice(0, ROWS);
  const columns = COLUMNS.filter(({ key }) => props.usage.some((week) => week[key] !== undefined));
  return (
    <>
      <table class="otv-used">
        <caption class="ot-sr">His use in each game, newest first</caption>
        <thead>
          <tr>
            <th scope="col">Week</th>
            {columns.map((column) => (
              <th key={column.key} scope="col">
                {column.name}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((week) => (
            <tr key={week.week}>
              <th scope="row">{week.week}</th>
              {columns.map((column) => (
                <Cell key={column.key} week={week} column={column} />
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      {columns.some((column) => column.key === "nearGoal") && (
        <p class="otv-used-key">Near goal: targets and carries inside the 20.</p>
      )}
      {newest.length > ROWS && (
        <button type="button" class="ot-btn" onClick={() => setAll((on) => !on)}>
          {all ? `Show last ${ROWS}` : `Show all ${newest.length} games`}
        </button>
      )}
    </>
  );
}

export function Usage(props: {
  readonly usage: readonly PlayerUsage[] | undefined;
}): JSX.Element | null {
  const { usage } = props;
  if (usage === undefined || usage.length === 0) return null;
  const known = shares(usage);
  const sentence = usageSentence(usage);
  return (
    <section class="otv-usage">
      <style>{CSS}</style>
      <h3>How he is used</h3>
      {sentence !== null && <p class="otv-changed">{sentence}</p>}
      {known.length > 1 && <Line known={known} />}
      <Table usage={usage} />
    </section>
  );
}
