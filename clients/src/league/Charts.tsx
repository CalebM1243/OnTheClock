/** Two charts: each team's net points from trades and pickups, and how they built up. */
import type { JSX } from "preact";

import type { TransactionCard } from "../core/api.gen";
import { CHART } from "../site/tokens";
import { lastWeek, teamSeries } from "./insights";

const GOOD = CHART.gain;
const BAD = CHART.loss;

function label(names: Readonly<Partial<Record<string, string>>> | undefined, team: number): string {
  return names?.[String(team)] ?? `Team ${team}`;
}

function short(text: string): string {
  return text.length > 14 ? `${text.slice(0, 13)}…` : text;
}

export function Charts(props: { readonly card: TransactionCard }): JSX.Element | null {
  const { card } = props;
  if (card.teams.length === 0) return null;
  return (
    <>
      <NetBars card={card} />
      <Race card={card} />
    </>
  );
}

function NetBars(props: { readonly card: TransactionCard }): JSX.Element {
  const { card } = props;
  const rows = [...card.teams].sort((a, b) => b.total - a.total);
  const max = Math.max(1, ...rows.map((t) => Math.abs(t.total)));
  const rowH = 30;
  const left = 120;
  const width = 640;
  const mid = left + (width - left) / 2;
  const half = (width - left) / 2 - 56;
  const height = rows.length * rowH + 8;
  return (
    <section class="ots-card" aria-labelledby="otl-bars-title">
      <h2 id="otl-bars-title">Net points from moves, by team</h2>
      <svg
        class="otl-chart"
        viewBox={`0 0 ${width} ${height}`}
        role="img"
        aria-label={`Net starting-lineup points from trades and pickups. ${rows
          .map((t) => `${label(card.teamNames, t.team)} ${t.total.toFixed(1)}`)
          .join(", ")}.`}
      >
        <line x1={mid} x2={mid} y1={0} y2={height} stroke={CHART.axis} />
        {rows.map((t, i) => {
          const w = (Math.abs(t.total) / max) * half;
          const y = i * rowH + 4;
          const up = t.total >= 0;
          return (
            <g key={t.team}>
              <text x={left - 8} y={y + 17} text-anchor="end" fill={CHART.label} font-size="13">
                {short(label(card.teamNames, t.team))}
              </text>
              <rect
                x={up ? mid : mid - w}
                y={y}
                width={Math.max(w, 1)}
                height={22}
                rx={4}
                fill={up ? GOOD : BAD}
              />
              <text
                x={up ? mid + w + 6 : mid - w - 6}
                y={y + 16}
                text-anchor={up ? "start" : "end"}
                fill={CHART.label}
                font-size="13"
              >
                {`${up ? "+" : ""}${t.total.toFixed(1)}`}
              </text>
            </g>
          );
        })}
      </svg>
      <p class="otl-note">Green: the team's moves added points. Red: they cost points.</p>
    </section>
  );
}

function Race(props: { readonly card: TransactionCard }): JSX.Element | null {
  const { card } = props;
  const series = teamSeries(card);
  const weeks = lastWeek(card);
  if (weeks < 2) return null;
  const ranked = [...series].sort(
    (a, b) => (b.values[weeks - 1] ?? 0) - (a.values[weeks - 1] ?? 0),
  );
  const shown = [...ranked.slice(0, 3), ...ranked.slice(-2)].filter(
    (s, i, all) => all.findIndex((o) => o.team === s.team) === i,
  );
  const all = series.flatMap((s) => s.values);
  const hi = Math.max(1, ...all);
  const lo = Math.min(0, ...all);
  const w = 640;
  const h = 260;
  const padL = 44;
  const padR = 110;
  const padT = 12;
  const padB = 28;
  const x = (week: number) => padL + ((week - 1) / (weeks - 1)) * (w - padL - padR);
  const y = (v: number) => padT + ((hi - v) / (hi - lo)) * (h - padT - padB);
  const path = (values: readonly number[]) =>
    values
      .map((v, i) => `${i === 0 ? "M" : "L"}${x(i + 1).toFixed(1)},${y(v).toFixed(1)}`)
      .join(" ");
  const ticks = [lo, 0, hi].filter((t, i, a) => a.indexOf(t) === i);
  return (
    <section class="ots-card" aria-labelledby="otl-race-title">
      <h2 id="otl-race-title">How the gains built up, week by week</h2>
      <svg
        class="otl-chart"
        viewBox={`0 0 ${w} ${h}`}
        role="img"
        aria-label={`Running total of points gained from moves, over ${weeks} weeks. ${shown
          .map(
            (s) =>
              `${label(card.teamNames, s.team)} ends at ${(s.values[weeks - 1] ?? 0).toFixed(1)}`,
          )
          .join(", ")}.`}
      >
        <Axes ticks={ticks} weeks={weeks} x={x} y={y} left={padL} right={w - padR} height={h} />
        {series
          .filter((s) => !shown.includes(s))
          .map((s) => (
            <path
              key={s.team}
              d={path(s.values)}
              fill="none"
              stroke={CHART.grid}
              stroke-width={1.5}
            />
          ))}
        {shown.map((s) => {
          const end = s.values[weeks - 1] ?? 0;
          // The leaders end up (green), the trailers down (red); each is named at its end.
          const colour = end >= 0 ? GOOD : BAD;
          return (
            <g key={s.team}>
              <path
                d={path(s.values)}
                fill="none"
                stroke={colour}
                stroke-width={3}
                stroke-linejoin="round"
              />
              <circle cx={x(weeks)} cy={y(end)} r={4} fill={colour} />
              <text x={x(weeks) + 8} y={y(end) + 4} fill={CHART.label} font-size="12">
                {short(label(card.teamNames, s.team))}
              </text>
            </g>
          );
        })}
      </svg>
      <p class="otl-note">
        Each line adds up everything a team's trades and pickups were worth so far. The three best
        and two worst teams are named at the end of their lines; the rest are gray.
      </p>
    </section>
  );
}

function Axes(props: {
  readonly ticks: readonly number[];
  readonly weeks: number;
  readonly x: (week: number) => number;
  readonly y: (value: number) => number;
  readonly left: number;
  readonly right: number;
  readonly height: number;
}): JSX.Element {
  const { ticks, weeks, x, y, left: padL, right, height: h } = props;
  const w = right;
  return (
    <>
      {ticks.map((t) => (
        <g key={t}>
          <line x1={padL} x2={w} y1={y(t)} y2={y(t)} stroke={t === 0 ? CHART.axis : CHART.grid} />
          <text x={padL - 6} y={y(t) + 4} text-anchor="end" fill={CHART.label} font-size="12">
            {Math.round(t)}
          </text>
        </g>
      ))}
      {[1, Math.ceil(weeks / 2), weeks].map((wk) => (
        <text key={wk} x={x(wk)} y={h - 8} text-anchor="middle" fill={CHART.label} font-size="12">
          {`Wk ${wk}`}
        </text>
      ))}
    </>
  );
}
