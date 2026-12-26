/**
 * The strategies page: draft strategies tested on real drafts. It is drawn into the built
 * HTML (`draw.tsx`), so it reads without scripts. The answer comes first,
 * a headline worked out from the data, then one row per strategy grouped by verdict
 * (Helps, Hurts, Maybe, No clear effect, Pending). Tapping a row opens its finding, its
 * rule and each season in words; the method and the chart are folded away. Adding a strategy
 * is a data change only (backend `showcase/strategies.json`).
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import { NextStep } from "../site/NextStep";

import type { SeasonResult, Strategies, Strategy, Verdict } from "../core/api.gen";
import { IntervalChart, type IntervalRow, Legend, Sized } from "../stats/charts";
import { count, longDate, REPO_URL, signed } from "../stats/words";

/** One decimal without its sign, a gap that rounds to nothing as 0.0. */
const size = (value: number): string => Math.abs(value).toFixed(1);

/** A result in words, its range always beside it: "100.5 points worse (88.4 to 113.0)";
 * "0.6 points better (5.5 worse to 6.5 better)" when the range has both sides. */
export function said(
  r: { readonly value: number; readonly low: number; readonly high: number },
  unit: string,
  less: string,
  more: string,
): string {
  const [value, low, high] = [r.value, r.low, r.high].map((n) => Math.round(n * 10) / 10) as [
    number,
    number,
    number,
  ];
  const side = (n: number): string => (n === 0 ? size(n) : `${size(n)} ${n < 0 ? less : more}`);
  const words = value === 0 ? "No difference" : `${size(value)} ${unit} ${value < 0 ? less : more}`;
  if (value > 0 && low >= 0) return `${words} (${size(low)} to ${size(high)})`;
  if (value < 0 && high <= 0) return `${words} (${size(high)} to ${size(low)})`;
  return `${words} (${side(low)} to ${side(high)})`;
}

export const pointsSaid = (r: SeasonResult): string => said(r.points, "points", "worse", "better");

export const playoffsSaid = (r: SeasonResult): string =>
  said(r.playoffs, "points of 100", "less often", "more often");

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
        tip: `${s.name}, ${r.season}: ${pointsSaid(r)} a season`,
      })),
    );
}

/** Each season in words: how many points, then how often it made the playoffs. */
function Seasons(props: {
  readonly results: readonly SeasonResult[];
  readonly caption: string;
}): JSX.Element {
  return (
    <>
      <p class="otg-caption">{props.caption}</p>
      <ul class="otg-seasons">
        {props.results.map((r) => (
          <li key={r.season}>
            <b>
              {r.season}, {r.weeks} weeks
            </b>
            <span>{pointsSaid(r)}</span>
            <span>Playoffs: {playoffsSaid(r)}</span>
          </li>
        ))}
      </ul>
    </>
  );
}

/** The evidence of a strategy tested another way, without its issue number:
 * "Issue #306: measured on ..." is "Measured on ...". */
export function testedHow(evidence: string): string {
  const words = evidence.replace(/^Issue #\d+: */, "");
  return words.charAt(0).toUpperCase() + words.slice(1);
}

function StrategyBody({ strategy }: { readonly strategy: Strategy }): JSX.Element {
  const odds = strategy.withOdds.length > 0;
  return (
    <div class="otg-body">
      <p class="otg-finding">{strategy.finding}</p>
      {typeof strategy.evidence === "string" && (
        <p class="otg-more-said">How we tested it: {testedHow(strategy.evidence)}</p>
      )}
      <p class="otg-more-said">The strategy: {strategy.rule}</p>
      {strategy.results.length > 0 && (
        <Seasons
          results={shown(strategy)}
          caption={
            odds
              ? "Against the full advice, with its odds of who is left at your next pick"
              : "Against the advice"
          }
        />
      )}
      {odds && (
        <details>
          <summary>The same test without those odds</summary>
          <Seasons results={strategy.results} caption="Against the advice" />
        </details>
      )}
      {strategy.id === "handcuff" && (
        <p class="otg-on">
          <a href="../handcuffs/">Who backs up your running back?</a>
        </p>
      )}
    </div>
  );
}

/** An effect to one decimal with its sign; a gap that rounds to nothing is a plain 0. */
export function plain(value: number): string {
  if (size(value) === "0.0") return "0";
  return (value < 0 ? "−" : "+") + size(value);
}

/** "+19.0 and +12.3 points a season": each measured season's effect, in season order. */
export function effects(strategy: Strategy): string {
  const results = shown(strategy);
  if (results.length === 0)
    return strategy.verdict === "pending" ? "Waiting on data" : "Tested another way";
  const numbers = results.map((r) => plain(r.points.value));
  const last = numbers.pop() as string;
  const list = numbers.length === 0 ? last : `${numbers.join(", ")} and ${last}`;
  return `${list} points a season`;
}

/** The most points a season any strategy gained or lost, as each side of the bars' line. */
export function reach(list: readonly Strategy[]): { readonly down: number; readonly up: number } {
  const all = list.flatMap((s) => shown(s).map((r) => r.points.value));
  return { down: Math.max(1, -Math.min(0, ...all)), up: Math.max(1, ...all) };
}

/** The row's numbers as bars, one a season, left of the line for worse than the advice. */
function EffectBars(props: {
  readonly strategy: Strategy;
  readonly reach: { readonly down: number; readonly up: number };
}): JSX.Element | null {
  if (shown(props.strategy).length === 0) return null;
  const { down, up } = props.reach;
  const zero = (down / (down + up)) * 100;
  return (
    <span class="otg-bars" style={{ "--zero": `${zero}%` }} aria-hidden="true">
      {shown(props.strategy).map((r) => {
        const width = (Math.abs(r.points.value) / (down + up)) * 100;
        const left = r.points.value < 0 ? zero - width : zero;
        return (
          <i
            key={r.season}
            class={r.points.value < 0 ? "otg-less" : "otg-more"}
            style={{ left: `${left}%`, width: `${width}%` }}
          />
        );
      })}
    </span>
  );
}

/** One strategy as a row: its name, its verdict in words, then what it did, opening to
 * the rule, the finding and the table. The name is a heading with the strategy's id, so a
 * link ending in `#zero-rb` lands on it. */
export function StrategyCard(props: {
  readonly strategy: Strategy;
  /** Shows the verdict word: only where the row's group mixes verdicts. Elsewhere the
   * group's heading says it, and the word stays for screen readers. */
  readonly tag?: boolean;
  readonly reach?: { readonly down: number; readonly up: number };
}): JSX.Element {
  const { strategy } = props;
  return (
    <details class="otg-row">
      <summary>
        <h4 class="otg-name" id={strategy.id}>
          {strategy.name}
        </h4>
        <span class={props.tag === true ? `otg-verdict otg-${seen(strategy)}` : "ot-sr"}>
          {SEEN_TEXT[seen(strategy)]}
        </span>
        <span class="otg-effects">{effects(strategy)}</span>
        <EffectBars strategy={strategy} reach={props.reach ?? reach([strategy])} />
      </summary>
      <StrategyBody strategy={strategy} />
    </details>
  );
}

/** What "clearly" means on this page: more than this many points a season, in each
 * season. The line was drawn by hand, looking at these results; two seasons are too few
 * to be sure of smaller gaps. */
export const CLEAR_POINTS = 25;

/** The verdict the page shows. The data file's `helps` / `hurts` only say the interval
 * cleared zero in both seasons; the page calls it "clearly" only when the smaller season's
 * gap is also more than `CLEAR_POINTS`, and "maybe" otherwise. A `leans-` verdict (clear in
 * one season, level in the other) is a maybe too. */
export type Seen = Exclude<Verdict, "leans-helps" | "leans-hurts"> | "maybe-helps" | "maybe-hurts";

export const SEEN_TEXT: Record<Seen, string> = {
  helps: "Clearly helps",
  hurts: "Clearly hurts",
  "maybe-helps": "Maybe helps",
  "maybe-hurts": "Maybe hurts",
  mixed: "Mixed",
  noise: "No clear effect",
  "too-small": "Too small to matter",
  pending: "Waiting on data",
};

export function seen(strategy: Strategy): Seen {
  if (strategy.verdict === "leans-helps") return "maybe-helps";
  if (strategy.verdict === "leans-hurts") return "maybe-hurts";
  if (strategy.verdict !== "helps" && strategy.verdict !== "hurts") return strategy.verdict;
  const smallest = Math.min(...shown(strategy).map((r) => Math.abs(r.points.value)));
  if (smallest > CLEAR_POINTS) return strategy.verdict;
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
    title: "Maybe: smaller gaps, or mixed",
    verdicts: ["maybe-helps", "maybe-hurts", "mixed"],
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
  ].sort();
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

/** Which seasons are not whole yet, e.g. "2026 has 13 weeks so far". */
export function partSeasons(list: readonly Strategy[]): string {
  const weeks = new Map<string, number>();
  for (const r of list.flatMap((s) => [...s.results, ...s.withOdds]))
    weeks.set(r.season, Math.min(weeks.get(r.season) ?? r.weeks, r.weeks));
  const part = [...weeks].filter(([, n]) => n < 17).sort(([x], [y]) => x.localeCompare(y));
  return part.map(([season, n]) => `${season} has ${n} weeks so far`).join("; ");
}

/** Under the headline: how the rest came out, what "clearly" means, and what a season is. */
export function breakdown(list: readonly Strategy[]): string {
  const of = (...kinds: Seen[]): number => list.filter((s) => kinds.includes(seen(s))).length;
  const parts = [
    `${of("hurts")} clearly did worse`,
    `${of("noise", "too-small")} showed no clear effect`,
  ];
  const other = list.length - of("helps") - of("hurts") - of("noise", "too-small");
  if (other > 0) parts.push(`${other} are maybe, mixed or waiting on data`);
  const short = partSeasons(list);
  return (
    `Of ${count(list.length)} strategies tested: ${parts.join("; ")}. ` +
    `Clearly means more than ${CLEAR_POINTS} points in each season. We drew that line by hand: ` +
    `two seasons are too few to be sure of smaller gaps.` +
    (short === "" ? "" : ` Points are per season; ${short}.`)
  );
}

/** "472 to 635 teams": how many each season's figures come from. */
export function teamsTested(list: readonly Strategy[]): string {
  const seats = list.flatMap((s) => [...s.results, ...s.withOdds].map((r) => r.seats));
  const [least, most] = [Math.min(...seats), Math.max(...seats)];
  return `${least === most ? "" : `${count(least)} to `}${count(most)} teams`;
}

/** False while the page is drawn at build time and on its first draw over it: the chart,
 * folded away and of no use without scripts, is left out of the built page. */
function useStarted(): boolean {
  const [started, setStarted] = useState(false);
  useEffect(() => setStarted(true), []);
  return started;
}

/** Opens the row a link names (`#zero-rb`) and brings it into view, on arriving and on
 * every later jump. The row's summary takes the focus, so Enter closes it again. */
function useLinkedRow(): void {
  useEffect(() => {
    const open = (): void => {
      const row = document.getElementById(location.hash.slice(1))?.closest("details.otg-row");
      if (!(row instanceof HTMLDetailsElement)) return;
      row.open = true;
      row.querySelector("summary")?.focus({ preventScroll: true });
      row.scrollIntoView({ block: "start" });
    };
    open();
    // While the page is still loading, the browser's own jump to the link can come after
    // this and take the focus away again: give it back once loaded, if nothing has it.
    const again = (): void => {
      window.setTimeout(() => {
        if (document.activeElement === document.body) open();
      });
    };
    if (document.readyState !== "complete") window.addEventListener("load", again);
    window.addEventListener("hashchange", open);
    return () => {
      window.removeEventListener("load", again);
      window.removeEventListener("hashchange", open);
    };
  }, []);
}

export function StrategiesPage({ page }: { readonly page: Strategies }): JSX.Element {
  const rows = chartRows(page.strategies);
  const most = reach(page.strategies);
  const short = partSeasons(page.strategies);
  useLinkedRow();
  const started = useStarted();
  return (
    <div class="ots-page">
      <section class="otg-answer" aria-labelledby="otg-answer">
        <h2 id="otg-answer">{headline(page.strategies)}</h2>
        <p class="otg-dated">
          Updated {longDate(page.updated)}.{short === "" ? "" : ` ${short}.`}
        </p>
        <p class="otg-key">
          <span class="otg-less">Worse than the advice</span>
          <span class="otg-more">Better</span>
          <span>One bar a season, {seasonsTested(page.strategies)}</span>
        </p>
        <NextStep />
      </section>
      {grouped(page.strategies).map(({ group, items }) => (
        <section
          key={group.key}
          class="ots-card otg-group"
          data-group={group.key}
          aria-labelledby={`otg-group-${group.key}`}
        >
          <h3 id={`otg-group-${group.key}`}>
            {group.title} <span class="otg-count">{items.length}</span>
          </h3>
          <div class="otg-rows">
            {items.map((s) => (
              <StrategyCard key={s.id} strategy={s} tag={group.key === "mixed"} reach={most} />
            ))}
          </div>
        </section>
      ))}
      <details class="ots-card otg-fold">
        <summary>How this works</summary>
        <p class="ots-meaning">{breakdown(page.strategies)}</p>
        <p class="ots-meaning">{page.method}</p>
        <p class="ots-meaning">
          A strategy that leans one way shows here as a maybe, and noise as no clear effect.
          {rows.length > 0 && ` A season's figures come from ${teamsTested(page.strategies)}.`} The
          range in brackets is the 95% interval over these drafts; it doesn't cover the luck of a
          season. Except where a row says so, the advice was tested without its odds of who is left
          at your next pick.{" "}
          <a class="ots-source" href={REPO_URL + page.source} rel="noreferrer">
            How we tested
          </a>
        </p>
      </details>
      <details class="ots-card otg-fold">
        <summary>Chart: every strategy's points per season against the advice</summary>
        <p class="ots-meaning">
          Each dot is a strategy's average effect in one season, with its 95% interval. Right of the
          line means the strategy's teams scored more than the advice's.
        </p>
        {started && (
          <>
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
          </>
        )}
      </details>
    </div>
  );
}
