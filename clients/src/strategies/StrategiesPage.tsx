/**
 * The strategies page: draft strategies tested on real drafts. The answer comes first,
 * a headline worked out from the data, then one row per strategy grouped by verdict
 * (Helps, Hurts, Mixed or leaning, No clear effect, Pending). Tapping a row opens its
 * rule, finding and table; the method and the chart are folded away. Adding a strategy
 * is a data change only (backend `showcase/strategies.json`).
 */
import type { JSX } from "preact";

import type { SeasonResult, Strategies, Strategy, Verdict } from "../core/api.gen";
import { IntervalChart, type IntervalRow, Legend, Sized } from "../stats/charts";
import { count, REPO_URL, signed } from "../stats/StatsPage";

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

function StrategyBody({ strategy }: { readonly strategy: Strategy }): JSX.Element {
  const odds = strategy.withOdds.length > 0;
  return (
    <div class="otg-body">
      <span class={`otg-verdict otg-${seen(strategy)}`}>{SEEN_TEXT[seen(strategy)]}</span>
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
    </div>
  );
}

/** "+19 and +12 points a season": each measured season's effect, in season order. */
export function effects(strategy: Strategy): string {
  const results = shown(strategy);
  if (results.length === 0)
    return strategy.verdict === "pending" ? "Waiting on data" : "Not measured here";
  const numbers = results.map((r) => signed(r.points.value));
  const last = numbers.pop() as string;
  const list = numbers.length === 0 ? last : `${numbers.join(", ")} and ${last}`;
  return `${list} points a season`;
}

/** One strategy as a row: its name and what it did, opening to the rule, the finding and
 * the table. `tag` shows its verdict word where the row's group mixes verdicts. */
export function StrategyCard(props: {
  readonly strategy: Strategy;
  readonly tag?: boolean;
}): JSX.Element {
  const { strategy } = props;
  return (
    <details class="otg-row" id={`otg-${strategy.id}`}>
      <summary>
        <span class="otg-name">{strategy.name}</span>
        <span class="otg-effects">{effects(strategy)}</span>
        {props.tag === true && (
          <span class={`otg-verdict otg-${seen(strategy)}`}>{SEEN_TEXT[seen(strategy)]}</span>
        )}
      </summary>
      <StrategyBody strategy={strategy} />
    </details>
  );
}

/** Season luck: all the drafts of a season share the same player results, so a
 * strategy's gap moves by about 30 points (2026, 13 weeks) to 55 (2025) from luck alone
 *. Two seasons can't tell a smaller gap from that. */
export const CLEAR_POINTS = 25;

/** The verdict the page shows. The data file's `helps` / `hurts` only say the interval
 * cleared zero in both seasons; the page calls it "clearly" only when the smaller season's
 * gap is also bigger than `CLEAR_POINTS`, and "maybe" otherwise. */
export type Seen = Verdict | "maybe-helps" | "maybe-hurts";

export const SEEN_TEXT: Record<Seen, string> = {
  ...VERDICT_TEXT,
  helps: "Clearly helps",
  hurts: "Clearly hurts",
  "maybe-helps": "Maybe helps",
  "maybe-hurts": "Maybe hurts",
};

export function seen(strategy: Strategy): Seen {
  if (strategy.verdict !== "helps" && strategy.verdict !== "hurts") return strategy.verdict;
  const smallest = Math.min(...shown(strategy).map((r) => Math.abs(r.points.value)));
  if (smallest >= CLEAR_POINTS) return strategy.verdict;
  return strategy.verdict === "helps" ? "maybe-helps" : "maybe-hurts";
}

export interface Group {
  readonly key: string;
  readonly title: string;
  readonly verdicts: readonly Seen[];
}

/** The groups, in the order the page shows them. Every shown verdict is in exactly one. */
export const GROUPS: readonly Group[] = [
  { key: "helps", title: "Clearly helps", verdicts: ["helps"] },
  { key: "hurts", title: "Clearly hurts", verdicts: ["hurts"] },
  {
    key: "mixed",
    title: "Maybe: small against season luck, or mixed",
    verdicts: ["maybe-helps", "maybe-hurts", "leans-helps", "leans-hurts", "mixed"],
  },
  { key: "none", title: "No clear effect", verdicts: ["noise", "too-small"] },
  { key: "pending", title: "Waiting on data", verdicts: ["pending"] },
];

export function grouped(list: readonly Strategy[]): { group: Group; items: Strategy[] }[] {
  return GROUPS.map((group) => ({
    group,
    items: list.filter((s) => group.verdicts.includes(seen(s))),
  })).filter((g) => g.items.length > 0);
}

const WORDS = ["No", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten"];

/** "2025 and 2026": the seasons the strategies were measured on. */
export function seasonsTested(list: readonly Strategy[]): string {
  const seasons = [
    ...new Set(list.flatMap((s) => [...s.results, ...s.withOdds].map((r) => r.season))),
  ].toSorted();
  return seasons.length <= 1
    ? (seasons[0] ?? "no season")
    : `${seasons.slice(0, -1).join(", ")} and ${seasons.at(-1)}`;
}

const lower = (word: string): string => word.toLowerCase();

/** The answer, worked out from the data: how many strategies clearly beat the advice
 * (verdict `helps` and a gap bigger than season luck in both seasons), and how many
 * maybe did. Says plainly that it is two seasons. */
export function headline(list: readonly Strategy[]): string {
  const n = list.filter((s) => seen(s) === "helps").length;
  const maybe = list.filter((s) => seen(s) === "maybe-helps").length;
  const tested = `in the ${seasonsTested(list)} seasons tested`;
  if (n > 0) {
    const word = WORDS[n] ?? String(n);
    return `${word} ${n === 1 ? "strategy" : "strategies"} clearly beat the advice ${tested}`;
  }
  const tail = maybe === 0 ? "" : `; ${lower(WORDS[maybe] ?? String(maybe))} maybe did`;
  return `No strategy clearly beat the advice ${tested}${tail}`;
}

/** Under the headline: how the rest came out, and why "clearly" is a high bar. */
export function breakdown(list: readonly Strategy[]): string {
  const of = (...kinds: Seen[]): number => list.filter((s) => kinds.includes(seen(s))).length;
  const parts = [
    `${of("hurts")} clearly did worse`,
    `${of("noise", "too-small")} showed no clear effect`,
  ];
  const other = list.length - of("helps") - of("hurts") - of("noise", "too-small");
  if (other > 0) parts.push(`${other} are maybe, mixed or waiting on data`);
  return (
    `Of ${count(list.length)} strategies tested: ${parts.join("; ")}. ` +
    `Two seasons can't tell a small gap from season luck (about 30 to 55 points a season), ` +
    `so "clearly" needs a gap over ${CLEAR_POINTS} points in both.`
  );
}

export function StrategiesPage({ page }: { readonly page: Strategies }): JSX.Element {
  const rows = chartRows(page.strategies);
  return (
    <div class="ots-page">
      <section class="ots-hero">
        <p class="ots-kicker">Draft strategies</p>
        <h2>{headline(page.strategies)}</h2>
        <p class="ots-sub">{breakdown(page.strategies)} Tap a strategy for its numbers.</p>
      </section>
      {grouped(page.strategies).map(({ group, items }) => (
        <section
          key={group.key}
          class="ots-card otg-group"
          aria-labelledby={`otg-group-${group.key}`}
        >
          <h3 id={`otg-group-${group.key}`}>
            {group.title} <span class="otg-count">{items.length}</span>
          </h3>
          <div class="otg-rows">
            {items.map((s) => (
              <StrategyCard key={s.id} strategy={s} tag={group.key === "mixed"} />
            ))}
          </div>
        </section>
      ))}
      <details class="ots-card otg-fold">
        <summary>How this was tested</summary>
        <p class="ots-meaning">{page.method}</p>
      </details>
      <details class="ots-card otg-fold">
        <summary>Chart: every strategy's points per season against the advice</summary>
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
      </details>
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
