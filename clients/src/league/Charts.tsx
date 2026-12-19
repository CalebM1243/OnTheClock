/** Two charts: each team's net points from trades and pickups, and how they built up. */
import type { JSX } from "preact";

import type { TransactionCard } from "../core/api.gen";
import { ChartBox, ChartHead, type Readout, LineLegend, niceTicks, tickText } from "./chartkit";
import { DivergingBars } from "./DivergingBars";
import { lastWeek, teamSeries } from "./insights";

const GAIN = "#2fb487";
// Series colours from the shared chart palette (the chart palette of the shared look); every line is
// also named, with its final value, in the legend under the chart.
const LINES = ["#ffb224", "#4d8ff0", "#b58cf0", "#2fb487", "#ee6a5c"];

function label(names: Readonly<Partial<Record<string, string>>> | undefined, team: number): string {
  return names?.[String(team)] ?? `Team ${team}`;
}

export function signed(value: number): string {
  const text = Math.abs(value).toFixed(1);
  if (Number(text) === 0) return text;
  return `${value > 0 ? "+" : "\u2212"}${text}`;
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

/** The finding the net-points bars show. */
export function movesHeadline(
  rows: readonly { readonly team: number; readonly total: number }[],
  name: (team: number) => string,
): string {
  const top = rows[0];
  const bottom = rows[rows.length - 1];
  if (top === undefined || bottom === undefined || (top.total <= 0 && bottom.total >= 0))
    return "No team's moves moved the needle";
  if (top.total > 0 && bottom.total < 0)
    return `${name(top.team)} gained ${top.total.toFixed(1)} points from moves; ${name(bottom.team)} lost ${(-bottom.total).toFixed(1)}`;
  return top.total > 0
    ? `${name(top.team)} gained the most: ${top.total.toFixed(1)} points from moves`
    : `${name(bottom.team)} lost the most: ${(-bottom.total).toFixed(1)} points from moves`;
}

function NetBars(props: { readonly card: TransactionCard }): JSX.Element {
  const { card } = props;
  const rows = [...card.teams].sort((a, b) => b.total - a.total);
  return (
    <section class="ots-card" aria-labelledby="otl-bars-title">
      <ChartHead
        id="otl-bars-title"
        kicker="Net points from moves"
        headline={movesHeadline(rows, (t) => label(card.teamNames, t))}
        sub="Starting-lineup points each team's trades and pickups added or cost."
      />
      <DivergingBars
        summary={`Net starting-lineup points from trades and pickups. ${rows
          .map((t) => `${label(card.teamNames, t.team)} ${t.total.toFixed(1)}`)
          .join(", ")}.`}
        rows={rows.map((t) => ({
          key: t.team,
          name: label(card.teamNames, t.team),
          value: t.total,
          text: signed(t.total),
          detail: [
            { label: "Trades", value: signed(t.trades) },
            { label: "Pickups", value: signed(t.waivers) },
            { label: "Total", value: `${signed(t.total)} pts` },
            { label: "Moves made", value: String(t.moves) },
          ],
        }))}
      />
    </section>
  );
}

const H = 280;
const PAD = { left: 52, right: 26, top: 14, bottom: 30 };

interface Line {
  readonly team: number;
  readonly values: readonly number[];
}

function RaceLines(props: {
  readonly w: number;
  readonly weeks: number;
  readonly series: readonly Line[];
  readonly shown: readonly Line[];
  readonly ticks: readonly number[];
  readonly lo: number;
  readonly hi: number;
  readonly colourOf: (i: number) => string;
  readonly endOf: (s: Line) => number;
}): JSX.Element {
  const { w, weeks, series, shown, ticks, lo, hi, colourOf, endOf } = props;
  const x = (week: number) => PAD.left + ((week - 1) / (weeks - 1)) * (w - PAD.left - PAD.right);
  const y = (v: number) => PAD.top + ((hi - v) / (hi - lo)) * (H - PAD.top - PAD.bottom);
  const path = (values: readonly number[]) =>
    values
      .map((v, i) => `${i === 0 ? "M" : "L"}${x(i + 1).toFixed(1)},${y(v).toFixed(1)}`)
      .join(" ");
  const step = Math.max(1, Math.ceil(weeks / Math.max(2, Math.floor(w / 64))));
  return (
    <>
      {ticks.map((t) => (
        <g key={t}>
          <line
            class={t === 0 ? "otc-zero" : "otc-grid"}
            x1={PAD.left}
            x2={w - PAD.right}
            y1={y(t)}
            y2={y(t)}
          />
          <text class="otc-tick" x={PAD.left - 8} y={y(t) + 4} text-anchor="end">
            {t > 0 ? `+${tickText(t)}` : tickText(t)}
          </text>
        </g>
      ))}
      {Array.from({ length: weeks }, (_, i) => i + 1)
        .filter((wk) => (wk - 1) % step === 0)
        .map((wk) => (
          <text key={wk} class="otc-tick" x={x(wk)} y={H - 8} text-anchor="middle">
            {`Wk ${wk}`}
          </text>
        ))}
      {series
        .filter((s) => !shown.includes(s))
        .map((s) => (
          <path key={s.team} d={path(s.values)} fill="none" stroke="#4a5361" stroke-width={1.5} />
        ))}
      {shown.map((s, i) => (
        <g key={s.team}>
          <path
            d={path(s.values)}
            fill="none"
            stroke={colourOf(i)}
            stroke-width={2.5}
            stroke-linejoin="round"
          />
          <circle cx={x(weeks)} cy={y(endOf(s))} r={4} fill={colourOf(i)} />
        </g>
      ))}
    </>
  );
}

function raceReadout(
  px: number,
  w: number,
  weeks: number,
  shown: readonly Line[],
  colourOf: (i: number) => string,
  name: (team: number) => string,
): Readout | null {
  const span = w - PAD.left - PAD.right;
  const week = Math.round(((px - PAD.left) / span) * (weeks - 1)) + 1;
  if (week < 1 || week > weeks) return null;
  return {
    x: PAD.left + ((week - 1) / (weeks - 1)) * span,
    title: `Week ${week}`,
    rows: shown.map((t, i) => ({
      colour: colourOf(i),
      name: name(t.team),
      value: signed(t.values[week - 1] ?? 0),
    })),
  };
}

function Race(props: { readonly card: TransactionCard }): JSX.Element | null {
  const { card } = props;
  const series = teamSeries(card);
  const weeks = lastWeek(card);
  if (weeks < 2) return null;
  const endOf = (s: { readonly values: readonly number[] }): number => s.values[weeks - 1] ?? 0;
  const ranked = [...series].sort((a, b) => endOf(b) - endOf(a));
  const shown = [...ranked.slice(0, 3), ...ranked.slice(-2)].filter(
    (s, i, all) => all.findIndex((o) => o.team === s.team) === i,
  );
  const all = series.flatMap((s) => s.values);
  const ticks = niceTicks(Math.min(0, ...all), Math.max(1, ...all), 4);
  const lo = Math.min(0, ...all, ...ticks);
  const hi = Math.max(1, ...all, ...ticks);
  const colourOf = (i: number): string => LINES[i % LINES.length] ?? GAIN;
  const summary = `Running total of points gained from moves, over ${weeks} weeks. ${shown
    .map((s) => `${label(card.teamNames, s.team)} ends at ${endOf(s).toFixed(1)}`)
    .join(", ")}.`;
  return (
    <section class="ots-card" aria-labelledby="otl-race-title">
      <ChartHead
        id="otl-race-title"
        kicker="Week by week"
        headline={`${label(card.teamNames, (ranked[0] as Line).team)} led the league's moves all the way`}
        sub="Running total of points gained from trades and pickups. The three best and two worst teams are colored."
      />
      <ChartBox
        height={H}
        label={summary}
        readout={(px, w) =>
          raceReadout(px, w, weeks, shown, colourOf, (t) => label(card.teamNames, t))
        }
      >
        {(w) => (
          <RaceLines
            w={w}
            weeks={weeks}
            series={series}
            shown={shown}
            ticks={ticks}
            lo={lo}
            hi={hi}
            colourOf={colourOf}
            endOf={endOf}
          />
        )}
      </ChartBox>
      <LineLegend
        items={shown.map((s, i) => ({
          key: s.team,
          colour: colourOf(i),
          name: label(card.teamNames, s.team),
          value: signed(endOf(s)),
        }))}
      />
    </section>
  );
}
