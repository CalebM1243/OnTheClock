/** Two charts: each team's net points from trades and pickups, and how they built up. */
import type { JSX } from "preact";

import type { TransactionCard } from "../core/api.gen";
import { ScrubFrame, ScrubLine, weekX, type ScrubRow } from "./chart-scrub";
import { ChartBox, LineLegend, niceTicks, tickText } from "./chartkit";
import { DivergingBars } from "./DivergingBars";
import { teamLabel } from "./names";
import { plural } from "./plural";
import { lastWeek, teamSeries } from "./insights";

const GAIN = "var(--ot-gain)";
// Series colours from the shared chart palette (the chart palette of the shared look); every line is
// also named, with its final value, in the legend under the chart.
const LINES = [
  "var(--ot-accent-mark)",
  "var(--ot-series-2)",
  "var(--ot-pos-k)",
  "var(--ot-gain)",
  "var(--ot-loss)",
];

const label = teamLabel;

export function signed(value: number): string {
  const text = Math.abs(value).toFixed(1);
  if (Number(text) === 0) return text;
  return `${value > 0 ? "+" : "\u2212"}${text}`;
}

interface ChartsProps {
  readonly card: TransactionCard;
  /** Inside a card that opens, so without cards of their own. */
  readonly folded?: boolean;
}

export function Charts(props: ChartsProps): JSX.Element | null {
  const { card } = props;
  if (card.teams.length === 0) return null;
  return (
    <>
      <NetBars {...props} />
      <Race {...props} />
    </>
  );
}

function NetBars(props: ChartsProps): JSX.Element {
  const { card } = props;
  const rows = [...card.teams].sort((a, b) => b.total - a.total);
  return (
    <section class={props.folded ? "otl-graph" : "ots-card"} aria-labelledby="otl-bars-title">
      <h2 id="otl-bars-title" data-page-heading>
        Net points from moves, by team
      </h2>
      <DivergingBars
        summary={`Net starting-lineup points from trades and pickups. ${rows
          .map((t) => `${label(card.teamNames, t.team)} ${t.total.toFixed(1)}`)
          .join(", ")}.`}
        rows={rows.map((t) => ({
          key: t.team,
          name: label(card.teamNames, t.team),
          value: t.total,
          text: signed(t.total),
        }))}
      />
      <p class="otl-note">Green: the team's moves added points. Red: they cost points.</p>
    </section>
  );
}

const H = 280;
const PAD = { left: 52, right: 26, top: 14, bottom: 30 };

export interface Line {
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
          <path
            key={s.team}
            d={path(s.values)}
            fill="none"
            stroke="var(--ot-other)"
            stroke-width={1.5}
            opacity={0.45}
          />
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

/** What the card says for one week: each colored line's running total by then. */
export function raceRows(
  shown: readonly Line[],
  nameOf: (team: number) => string,
  at: number,
): readonly ScrubRow[] {
  return shown.flatMap((line) => {
    const value = line.values[at];
    if (value === undefined) return [];
    return [{ team: line.team, name: nameOf(line.team), value: signed(value), kind: "other" }];
  });
}

function Race(props: ChartsProps): JSX.Element | null {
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
  const summary = `Running total of points gained from moves, over ${plural(weeks, "week")}. ${shown
    .map((s) => `${label(card.teamNames, s.team)} ends at ${endOf(s).toFixed(1)}`)
    .join(", ")}.`;
  return (
    <section class={props.folded ? "otl-graph" : "ots-card"} aria-labelledby="otl-race-title">
      <h2 id="otl-race-title">How the gains built up, week by week</h2>
      <ScrubFrame
        count={weeks}
        sides={PAD}
        title={(at) => `Points gained after week ${at + 1}`}
        rows={(at) => raceRows(shown, (team) => label(card.teamNames, team), at)}
      >
        {(at) => (
          <ChartBox height={H} label={summary}>
            {(w) => (
              <>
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
                {at !== null && (
                  <ScrubLine
                    x={weekX(at, weeks, w, PAD)}
                    top={PAD.top}
                    bottom={H - PAD.bottom}
                    dots={shown.flatMap((s, i) => {
                      const value = s.values[at];
                      if (value === undefined) return [];
                      const y = PAD.top + ((hi - value) / (hi - lo)) * (H - PAD.top - PAD.bottom);
                      return [{ team: s.team, y, kind: "other" as const, colour: colourOf(i) }];
                    })}
                  />
                )}
              </>
            )}
          </ChartBox>
        )}
      </ScrubFrame>
      <LineLegend
        items={shown.map((s, i) => ({
          key: s.team,
          colour: colourOf(i),
          name: label(card.teamNames, s.team),
          value: signed(endOf(s)),
        }))}
      />
      <p class="otl-note">
        Each line adds up everything a team's trades and pickups were worth so far. The three best
        and two worst teams are colored; the rest are gray.
      </p>
    </section>
  );
}
