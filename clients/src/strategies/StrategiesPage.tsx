/**
 * The strategies page: draft strategies tested on real drafts, best first. One card
 * per strategy with its verdict, what the data says and each season's effect with
 * its 95% interval; a chart of every strategy's points up top. Adding a strategy is a
 * data change only (backend `showcase/strategies.json`).
 */
import type { JSX } from "preact";

import type { SeasonResult, Strategies, Strategy, Verdict } from "../core/api.gen";
import { IntervalChart, type IntervalRow, Legend, Sized } from "../stats/charts";
import { REPO_URL, signed } from "../stats/StatsPage";

export const VERDICT_TEXT: Record<Verdict, string> = {
  helps: "Helps",
  hurts: "Hurts",
  "leans-helps": "Leans helps",
  "leans-hurts": "Leans hurts",
  mixed: "Mixed",
  noise: "Noise",
  "too-small": "Too small to matter",
  pending: "Pending data",
};

/** One decimal with a sign, for the effect cells: `+18.7`, `-0.6`. */
export const tenth = (value: number): string => (value >= 0 ? "+" : "") + value.toFixed(1);

/** `+18.7 [+8.0, +29.8]` */
export const interval = (r: { value: number; low: number; high: number }): string =>
  `${tenth(r.value)} [${tenth(r.low)}, ${tenth(r.high)}]`;

/** The results a strategy is judged on: with pick odds where that was run. */
export function shown(strategy: Strategy): readonly SeasonResult[] {
  return strategy.withOdds.length > 0 ? strategy.withOdds : strategy.results;
}

export function chartRows(list: readonly Strategy[]): IntervalRow[] {
  return list
    .filter((s) => s.results.length > 0)
    .flatMap((s) =>
      shown(s).map((r, i) => ({
        label: `${s.name}, ${r.season}`,
        series: i === 0 ? ("ours" as const) : ("other" as const),
        value: r.points.value,
        low: r.points.low,
        high: r.points.high,
        tip: `${s.name}, ${r.season}: ${interval(r.points)} points per season`,
      })),
    );
}

function ResultTable(props: {
  readonly results: readonly SeasonResult[];
  readonly caption: string;
}): JSX.Element {
  return (
    <table>
      <caption class="otg-caption">{props.caption}</caption>
      <thead>
        <tr>
          <th scope="col">Season</th>
          <th scope="col">Points per season</th>
          <th scope="col">Playoff rate (pp)</th>
          <th scope="col">Seats</th>
        </tr>
      </thead>
      <tbody>
        {props.results.map((r) => (
          <tr key={r.season}>
            <th scope="row">
              {r.season} <span class="otg-weeks">({r.weeks} wk)</span>
            </th>
            <td>{interval(r.points)}</td>
            <td>{interval(r.playoffs)}</td>
            <td>{r.seats.toLocaleString("en-US")}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export function StrategyCard({ strategy }: { readonly strategy: Strategy }): JSX.Element {
  const odds = strategy.withOdds.length > 0;
  return (
    <section class="ots-card otg-card" aria-labelledby={`otg-${strategy.id}`}>
      <div class="otg-head">
        <h3 id={`otg-${strategy.id}`}>{strategy.name}</h3>
        <span class={`otg-verdict otg-${strategy.verdict}`}>{VERDICT_TEXT[strategy.verdict]}</span>
      </div>
      <p class="otg-rule">{strategy.rule}</p>
      <p class="ots-meaning">{strategy.finding}</p>
      {strategy.evidence !== null && <p class="otg-evidence">{strategy.evidence}</p>}
      {strategy.results.length > 0 && (
        <ResultTable
          results={shown(strategy)}
          caption={
            odds ? "Against the full advice, with pick odds" : "Against the advice (no pick odds)"
          }
        />
      )}
      {odds && (
        <details>
          <summary>The same test without pick odds</summary>
          <ResultTable results={strategy.results} caption="Against the advice (no pick odds)" />
        </details>
      )}
    </section>
  );
}

export function StrategiesPage({ page }: { readonly page: Strategies }): JSX.Element {
  const rows = chartRows(page.strategies);
  return (
    <div class="ots-page">
      <section class="ots-hero">
        <p class="ots-kicker">Draft strategies</p>
        <h2>What real drafts say about popular strategies</h2>
        <p class="ots-sub">{page.method}</p>
      </section>
      <section class="ots-card" aria-labelledby="otg-chart">
        <h3 id="otg-chart">Points per season against the advice</h3>
        <p class="ots-meaning">
          Each dot is a strategy's average effect in one season, with its 95% interval. Right of the
          line means the strategy's teams scored more than the advice's.
        </p>
        <Legend names={["2025 season", "2026 season"]} />
        <Sized>
          {(g) => (
            <IntervalChart
              g={g}
              rows={rows}
              step={20}
              zeroLabel="advice"
              format={signed}
              title="Each strategy's points per season against the advice, with 95% intervals"
            />
          )}
        </Sized>
      </section>
      {page.strategies.map((s) => (
        <StrategyCard key={s.id} strategy={s} />
      ))}
      <p class="ots-footer">
        Updated {page.updated}. Method and every number:{" "}
        <a class="ots-source" href={REPO_URL + page.source} rel="noreferrer">
          {page.source}
        </a>
        . A verdict needs the interval to clear zero; anything else is labelled noise.
      </p>
    </div>
  );
}
