/**
 * The stats page: what Handcuff has measured about itself, each number with what it
 * means, its interval where it has one, and its source. Everything shown comes from
 * the server's `GET /api/v1/stats`, which serves the checked-in scoreboard data, so the
 * page never holds a number of its own.
 */
import type { ComponentChildren, JSX } from "preact";
import { useEffect, useRef } from "preact/hooks";

import type {
  Auction,
  Edge,
  Highlight,
  Prediction,
  Scoreboard,
  SeasonRate,
  Seasons,
  Speed,
} from "../core/api.gen";
import { IntervalChart, Legend, OTHER, PairedBars, Sized, type IntervalRow } from "./charts";
import { headToHead, pooledEdge, seasonList } from "./pooled";
import { count, longDate, pct, points, REPO_URL, seconds, signed } from "./words";

function SourceLink(props: { readonly path: string }): JSX.Element {
  return (
    <a class="ots-source" href={REPO_URL + props.path} rel="noreferrer noopener" target="_blank">
      The test behind these numbers
    </a>
  );
}

/** The one-line finding a section shows, then what the numbers are. The long explanation folds away (see `Fold`). */
function Head(props: {
  readonly id: string;
  readonly headline: string;
  readonly sub: string;
}): JSX.Element {
  return (
    <header class="ots-head">
      <h3 id={props.id} class="ots-headline">
        {props.headline}
      </h3>
      <p class="ots-head-sub">{props.sub}</p>
    </header>
  );
}

/** What the numbers mean, the notes and the table, folded under one plain line. */
function Fold(props: {
  readonly meaning: string;
  readonly notes?: readonly string[];
  readonly path: string;
  readonly children?: ComponentChildren;
}): JSX.Element {
  return (
    <details class="ots-fold">
      <summary>How this works</summary>
      <p class="ots-meaning">{props.meaning}</p>
      {props.notes !== undefined && (
        <ul class="ots-notes">
          {props.notes.map((note) => (
            <li key={note}>{note}</li>
          ))}
        </ul>
      )}
      {props.children}
      <SourceLink path={props.path} />
    </details>
  );
}

/** A hundred seats, the ones the advice did better in filled: the share as a picture. The
 * words beside it say the number. */
function SeatGrid(props: { readonly share: number }): JSX.Element {
  const better = Math.round(props.share * 100);
  return (
    <span class="ots-seats" aria-hidden="true">
      {Array.from({ length: 100 }, (_, i) => (
        <i key={i} class={i < better ? "ots-seat-on" : undefined} />
      ))}
    </span>
  );
}

/** The likely range as a line with a dot at the estimate, on a scale that starts at the
 * real manager (zero). The words above it say the numbers. */
function RangeBar(props: {
  readonly low: number;
  readonly value: number;
  readonly high: number;
}): JSX.Element {
  const from = Math.min(0, props.low);
  const span = Math.max(1, Math.max(0, props.high) * 1.05 - from);
  const at = (n: number): string => `${(((n - from) / span) * 100).toFixed(1)}%`;
  return (
    <span
      class="ots-range"
      aria-hidden="true"
      style={{ "--a": at(props.low), "--b": at(props.high), "--p": at(props.value) }}
    />
  );
}

/** The result and its likely range as two lines of the same size (docs/CLAIMS.md), with
 * the range drawn under them. */
function HeroFigures(props: {
  readonly pooled: NonNullable<ReturnType<typeof pooledEdge>>;
}): JSX.Element {
  const { pooled } = props;
  return (
    <h2 id="ots-hero-title">
      <span class="ots-figure">
        <span class="ots-big">{signed(pooled.value)}</span>{" "}
        <span class="ots-big-unit">points per 17 weeks on average</span>
      </span>{" "}
      <span class="ots-figure">
        <span class="ots-big">
          {signed(pooled.low)} to {signed(pooled.high)}
        </span>{" "}
        <span class="ots-big-unit">likely range</span>
      </span>
      <RangeBar low={pooled.low} value={pooled.value} high={pooled.high} />
    </h2>
  );
}

function Hero(props: {
  readonly edge: Edge;
  readonly seasons: Seasons | null;
}): JSX.Element | null {
  const pooled = pooledEdge(props.edge);
  if (pooled === null) return null;
  const many = pooled.seasons.length > 1;
  const head = headToHead(props.seasons);
  return (
    <section class="ots-hero" aria-labelledby="ots-hero-title">
      <div class="ots-hero-main">
        <div>
          <p class="ots-sub">
            Draft advice vs the real managers, {seasonList(pooled.seasons)}
            {many ? " together" : ""}
          </p>
          <HeroFigures pooled={pooled} />
          <p class="ots-sub ots-who">
            The real manager is whoever drafted that team, of any skill. We have not shown that the
            draft advice beats the most active managers.
          </p>
          <p class="ots-sub">
            {many ? "All the seasons we measured, together, each scaled to 17 weeks. " : ""}
            {count(pooled.drafts)} real Sleeper drafts, {count(pooled.seats)} teams. The range is
            for the average: one season alone could end below zero, because every draft of a season
            shares the same player results.
          </p>
        </div>
        <div class="ots-share">
          <SeatGrid share={pooled.betterSeat} />
          <Tile value={pct(pooled.betterSeat)} label="of teams did better with the advice" />
        </div>
      </div>
      <div class="ots-tiles">
        <Tile
          value={`${pct(pooled.firstPlaceAdvice, 1)} vs ${pct(pooled.firstPlaceManager, 1)}`}
          label="finished first: advice vs the real manager"
          pair={[pooled.firstPlaceAdvice, pooled.firstPlaceManager]}
        />
        {head !== null && (
          <Tile
            value={`${pct(head.titleLift)} more`}
            label={`championships in replays: ${pct(head.titles.advice, 1)} vs ${pct(head.titles.manager, 1)} for the real manager`}
            pair={[head.titles.advice, head.titles.manager]}
          />
        )}
        {head !== null && (
          <Tile
            value={`${pct(head.playoffs.advice)} vs ${pct(head.playoffs.manager)}`}
            label="made the playoffs: advice vs the real manager"
            pair={[head.playoffs.advice, head.playoffs.manager]}
          />
        )}
      </div>
      <div class="ots-tiles">
        {props.edge.rows.map((row) => (
          <Tile
            key={`${row.season} ${row.scope}`}
            value={signed(row.withOdds.value)}
            label={`in ${row.season} alone (${row.weeks} weeks)`}
          />
        ))}
      </div>
      <p class="ots-sub">
        <a class="ots-source" href="#how-we-tested">
          How we tested
        </a>
        : the complete small print for every number here.
      </p>
    </section>
  );
}

/** One number with its words; `pair` draws the advice's share over the real manager's. */
function Tile(props: {
  readonly value: string;
  readonly label: string;
  readonly pair?: readonly [number, number];
}): JSX.Element {
  const most = Math.max(...(props.pair ?? [1]), 0.001);
  return (
    <div class="ots-tile">
      <strong>{props.value}</strong>
      {props.pair !== undefined && (
        <span class="ots-pair" aria-hidden="true">
          {props.pair.map((share, i) => (
            <i key={i} style={{ width: `${(share / most) * 100}%` }} />
          ))}
        </span>
      )}
      <span>{props.label}</span>
    </div>
  );
}

function edgeRows(edge: Edge): IntervalRow[] {
  return edge.rows.flatMap((row) => [
    {
      label: `${row.season}, with pick odds`,
      series: "ours" as const,
      ...row.withOdds,
      tip: `${row.season} (${row.scope}), with pick odds: ${signed(row.withOdds.value)} [${signed(row.withOdds.low)}, ${signed(row.withOdds.high)}]`,
    },
    {
      label: `${row.season}, without odds`,
      series: "other" as const,
      ...row.withoutOdds,
      tip: `${row.season} (${row.scope}), without odds: ${signed(row.withoutOdds.value)} [${signed(row.withoutOdds.low)}, ${signed(row.withoutOdds.high)}]`,
    },
  ]);
}

function EdgeSection({ edge }: { readonly edge: Edge }): JSX.Element {
  return (
    <section class="ots-card" aria-labelledby="ots-edge">
      <Head
        id="ots-edge"
        headline="By season, with and without pick odds"
        sub="Dot is the estimate, line is the 95% interval for these drafts. Hover or touch a row for its numbers."
      />
      <Legend names={["With pick odds", "Without odds"]} />
      <Sized>
        {(g) => (
          <IntervalChart
            g={g}
            rows={edgeRows(edge)}
            step={20}
            zeroLabel="real manager"
            format={signed}
            title="Advice edge per season with 95% intervals"
          />
        )}
      </Sized>
      <Sized>
        {(g) => (
          <PairedBars
            g={g}
            groups={edge.rows.map((row) => ({
              label: `${row.season} first place`,
              ours: row.firstPlaceAdvice,
              other: row.firstPlaceManager,
            }))}
            names={["Advice", "Real manager"]}
            max={0.2}
            step={0.05}
            format={(value) => pct(value, 1)}
            title="Share of teams finishing first"
          />
        )}
      </Sized>
      <Legend names={["Advice", "Real manager"]} second={OTHER} />
      <Fold meaning={edge.meaning} notes={edge.notes} path={edge.source}>
        <AnySeason edge={edge} />
        <EdgeTable edge={edge} />
      </Fold>
    </section>
  );
}

/** A table with a name, in a box the keyboard can reach and scroll sideways. */
function TableBox(props: {
  readonly name: string;
  readonly children: ComponentChildren;
}): JSX.Element {
  return (
    <div class="ots-box" role="region" tabIndex={0} aria-label={props.name}>
      <table>
        <caption class="ot-sr">{props.name}</caption>
        {props.children}
      </table>
    </div>
  );
}

/** How many drafts the key number rests on, and how far another season could fall. */
function AnySeason({ edge }: { readonly edge: Edge }): JSX.Element | null {
  const main = edge.rows[0];
  if (main === undefined) return null;
  return (
    <p class="ots-meaning">
      {main.season}: {count(main.drafts)} real Sleeper drafts, {count(main.seats)} teams. In any
      season, with its own breakouts and busts: {signed(main.withOddsAnySeason.low)} to{" "}
      {signed(main.withOddsAnySeason.high)}.
    </p>
  );
}

function EdgeTable({ edge }: { readonly edge: Edge }): JSX.Element {
  return (
    <details>
      <summary>Table</summary>
      <TableBox name="Points over the real manager, by season">
        <thead>
          <tr>
            <th>Season</th>
            <th>Drafts</th>
            <th>Teams</th>
            <th>With odds</th>
            <th>Without odds</th>
            <th>Did better</th>
            <th>First place</th>
          </tr>
        </thead>
        <tbody>
          {edge.rows.map((row) => (
            <tr key={`${row.season} ${row.scope}`}>
              <td>
                {row.season}, {row.scope}
              </td>
              <td>{count(row.drafts)}</td>
              <td>{count(row.seats)}</td>
              <td>
                {signed(row.withOdds.value)} [{signed(row.withOdds.low)},{" "}
                {signed(row.withOdds.high)}]
              </td>
              <td>
                {signed(row.withoutOdds.value)} [{signed(row.withoutOdds.low)},{" "}
                {signed(row.withoutOdds.high)}]
              </td>
              <td>{pct(row.betterSeat)}</td>
              <td>
                {pct(row.firstPlaceAdvice, 1)} vs {pct(row.firstPlaceManager, 1)}
              </td>
            </tr>
          ))}
        </tbody>
      </TableBox>
    </details>
  );
}

function rateCell(rate: SeasonRate): string {
  return `${pct(rate.advice, 1)} vs ${pct(rate.manager, 1)} (${points(rate.advice - rate.manager)}, interval ${points(rate.low)} to ${points(rate.high)})`;
}

/** A season row's scope as a short chart label: "all leagues" or "12-team". */
function scopeLabel(scope: string): string {
  const first = scope.split(",")[0] ?? scope;
  return first.replace(/-team leagues$/, "-team");
}

function seasonsHeadline(seasons: Seasons): string {
  const row = seasons.rows[0];
  if (row === undefined) return "";
  return `Advice made the playoffs in ${pct(row.playoffs.advice)} of ${row.season} seasons, the real managers in ${pct(row.playoffs.manager)}`;
}

function SeasonsTable({ seasons }: { readonly seasons: Seasons }): JSX.Element {
  return (
    <details>
      <summary>Table</summary>
      <TableBox name="Whole seasons played out">
        <thead>
          <tr>
            <th>Season</th>
            <th>Teams</th>
            <th>Weekly win rate</th>
            <th>Made the playoffs</th>
            <th>Won the title</th>
            <th>By luck alone</th>
          </tr>
        </thead>
        <tbody>
          {seasons.rows.map((row) => (
            <tr key={`${row.season} ${row.scope}`}>
              <td>
                {row.season}, {row.scope}
              </td>
              <td>{count(row.seats)}</td>
              <td>{rateCell(row.winRate)}</td>
              <td>{rateCell(row.playoffs)}</td>
              <td>{rateCell(row.title)}</td>
              <td>
                playoffs {pct(row.chancePlayoffs, 1)}, title {pct(row.chanceTitle, 1)}
              </td>
            </tr>
          ))}
        </tbody>
      </TableBox>
    </details>
  );
}

function SeasonsSection({ seasons }: { readonly seasons: Seasons }): JSX.Element {
  return (
    <section class="ots-card" aria-labelledby="ots-seasons">
      <Head
        id="ots-seasons"
        headline={seasonsHeadline(seasons)}
        sub="Share of league seasons, advice against the manager who really drafted that team."
      />
      <h4>Made the playoffs</h4>
      <Sized>
        {(g) => (
          <PairedBars
            g={g}
            groups={seasons.rows.map((row) => ({
              label: `${row.season}, ${scopeLabel(row.scope)}`,
              ours: row.playoffs.advice,
              other: row.playoffs.manager,
            }))}
            names={["Advice", "Real manager"]}
            max={0.8}
            step={0.2}
            format={(value) => pct(value, 1)}
            title="Share of seasons that made the playoffs"
          />
        )}
      </Sized>
      <h4>Won the title</h4>
      <Sized>
        {(g) => (
          <PairedBars
            g={g}
            groups={seasons.rows.map((row) => ({
              label: `${row.season}, ${scopeLabel(row.scope)}`,
              ours: row.title.advice,
              other: row.title.manager,
            }))}
            names={["Advice", "Real manager"]}
            max={0.2}
            step={0.05}
            format={(value) => pct(value, 1)}
            title="Share of seasons that won the title"
          />
        )}
      </Sized>
      <Legend names={["Advice", "Real manager"]} second={OTHER} />
      <Fold meaning={seasons.meaning} notes={seasons.notes} path={seasons.source}>
        <SeasonsTable seasons={seasons} />
      </Fold>
    </section>
  );
}

/** How far over the price the real buyer would have gone: measured per band, or a flat share. */
export const rival = (headroom: number | null): string =>
  headroom === null ? "measured by price" : `${pct(headroom)} over the price`;

/** Chart label: the measured rows are the headline, the flat shares are sensitivity. */
const rivalLabel = (headroom: number | null): string =>
  headroom === null ? "others pay as measured" : `others pay ${pct(headroom)} more`;

function auctionRows(auction: Auction): IntervalRow[] {
  return auction.rows.map((row) => ({
    label: `${row.season}, ${rivalLabel(row.headroom)}`,
    series: row.headroom === null ? ("ours" as const) : ("other" as const),
    ...row.points,
    tip: `${row.season} (${row.scope}), margin ${rival(row.headroom)}: ${signed(row.points.value)} [${signed(row.points.low)}, ${signed(row.points.high)}]`,
  }));
}

function auctionHeadline(auction: Auction): string {
  const row = auction.rows.find((r) => r.headroom === null) ?? auction.rows[0];
  if (row === undefined) return "";
  return `Auction advice finished ${signed(row.points.value)} points ahead of the real manager in ${row.season}`;
}

function AuctionSection({ auction }: { readonly auction: Auction }): JSX.Element {
  const flat = auction.rows.some((row) => row.headroom !== null);
  return (
    <section class="ots-card" aria-labelledby="ots-auction">
      <Head
        id="ots-auction"
        headline={auctionHeadline(auction)}
        sub="Amber: what other teams would have paid, measured by price. Hollow dots: the same margin for every player."
      />
      {flat && <Legend names={["Margin measured by price", "Same margin for every player"]} />}
      <Sized>
        {(g) => (
          <IntervalChart
            g={g}
            rows={auctionRows(auction)}
            step={20}
            zeroLabel="real manager"
            format={signed}
            title="Auction advice edge per season with 95% intervals"
          />
        )}
      </Sized>
      <Fold meaning={auction.meaning} notes={auction.notes} path={auction.source}>
        <details>
          <summary>Table</summary>
          <TableBox name="Auction advice, by season">
            <thead>
              <tr>
                <th>Season</th>
                <th>Auctions</th>
                <th>Teams</th>
                <th>Rival would pay</th>
                <th>Points over the manager</th>
                <th>Did better</th>
                <th>Made the playoffs</th>
                <th>Won the title</th>
              </tr>
            </thead>
            <tbody>
              {auction.rows.map((row) => (
                <tr key={`${row.season} ${row.scope}`}>
                  <td>
                    {row.season}, {row.scope}
                  </td>
                  <td>{count(row.auctions)}</td>
                  <td>{count(row.seats)}</td>
                  <td>{rival(row.headroom)}</td>
                  <td>
                    {signed(row.points.value)} [{signed(row.points.low)}, {signed(row.points.high)}]
                  </td>
                  <td>{pct(row.betterSeat)}</td>
                  <td>{rateCell(row.playoffs)}</td>
                  <td>{rateCell(row.title)}</td>
                </tr>
              ))}
            </tbody>
          </TableBox>
        </details>
      </Fold>
    </section>
  );
}

function PredictionTable(props: {
  readonly prediction: Prediction;
  readonly names: readonly [string, string];
}): JSX.Element {
  const { prediction, names } = props;
  return (
    <details>
      <summary>Table</summary>
      <TableBox name="How well the next pick was guessed">
        <thead>
          <tr>
            <th>Tested on</th>
            <th>Picks</th>
            <th>Model</th>
            <th>How surprised the model was by the real pick (lower is better)</th>
            <th>First guess right</th>
            <th>Among its first five</th>
            <th>How far off "still there" was (lower is better)</th>
          </tr>
        </thead>
        <tbody>
          {prediction.rows.flatMap((row) =>
            [
              [`${names[0]} (trained on ${row.trainedOn})`, row.model] as const,
              [names[1], row.baseline] as const,
            ].map(([name, scores]) => (
              <tr key={`${row.testedOn}-${name}`}>
                <td>{row.testedOn}</td>
                <td>{count(row.picks)}</td>
                <td>{name}</td>
                <td>{scores.logLoss.toFixed(3)}</td>
                <td>{pct(scores.top1, 1)}</td>
                <td>{pct(scores.top5, 1)}</td>
                <td>{scores.brier.toFixed(4)}</td>
              </tr>
            )),
          )}
        </tbody>
      </TableBox>
    </details>
  );
}

function predictionHeadline(prediction: Prediction): string {
  const row = prediction.rows[0];
  if (row === undefined) return "";
  return `The model's first five guesses held the real pick ${pct(row.model.top5)} of the time, against ${pct(row.baseline.top5)} for ${prediction.baselineName}`;
}

/** The data file calls the pick model "Archetypes"; the page says what it is. */
export const modelLabel = (name: string): string => (name === "Archetypes" ? "Our model" : name);

function PredictionSection({ prediction }: { readonly prediction: Prediction }): JSX.Element {
  const names: [string, string] = [modelLabel(prediction.modelName), prediction.baselineName];
  return (
    <section class="ots-card" aria-labelledby="ots-pred">
      <Head
        id="ots-pred"
        headline={predictionHeadline(prediction)}
        sub="Every real pick of a season the model never saw, replayed."
      />
      <Legend names={names} second={OTHER} />
      <h4>Real pick among the model's first five guesses (higher is better)</h4>
      <Sized>
        {(g) => (
          <PairedBars
            g={g}
            groups={prediction.rows.map((row) => ({
              label: `${row.testedOn} season`,
              ours: row.model.top5,
              other: row.baseline.top5,
            }))}
            names={names}
            max={0.6}
            step={0.1}
            format={(value) => pct(value, 1)}
            title="Top-five hit rate by season"
          />
        )}
      </Sized>
      <h4>How surprised the model was by the real pick (lower is better)</h4>
      <Sized>
        {(g) => (
          <PairedBars
            g={g}
            groups={prediction.rows.map((row) => ({
              label: `${row.testedOn} season`,
              ours: row.model.logLoss,
              other: row.baseline.logLoss,
            }))}
            names={names}
            max={5}
            step={1}
            format={(value) => value.toFixed(2)}
            title="How surprised the model was by the real pick, by season"
          />
        )}
      </Sized>
      <Fold meaning={prediction.meaning} path={prediction.source}>
        <PredictionTable prediction={prediction} names={names} />
      </Fold>
    </section>
  );
}

function SpeedSection({ speed }: { readonly speed: Speed }): JSX.Element {
  const names: [string, string] = ["First advice", "Advice on the board's own odds"];
  return (
    <section aria-labelledby="ots-speed">
      <Head
        id="ots-speed"
        headline={`The slowest turn took ${seconds(Math.max(...speed.rows.map((row) => row.slowest))).replace(" ", "\u00a0")}, inside the ${speed.budgetFirstSeconds} s we allow`}
        sub="Slowest turn of each timed replay of a real draft."
      />
      <Legend names={names} second={OTHER} />
      <Sized>
        {(g) => (
          <PairedBars
            g={g}
            groups={speed.rows.map((row) => ({
              label: row.replay,
              ours: row.slowest,
              other: row.slowestOwnOdds,
            }))}
            names={names}
            max={speed.budgetFirstSeconds}
            step={1}
            format={seconds}
            marker={{
              value: speed.budgetFirstSeconds,
              label: `limit ${speed.budgetFirstSeconds} s`,
            }}
            title="Slowest turn per replay, seconds"
          />
        )}
      </Sized>
      <Fold
        meaning={`${speed.meaning} Limits: ${speed.budgetFirstSeconds} s to the first advice, ${speed.budgetOwnOddsSeconds} s to advice on the board's own odds. Measured ${speed.measured}.`}
        path={speed.source}
      />
    </section>
  );
}

function HighlightCard({ item }: { readonly item: Highlight }): JSX.Element {
  return (
    <article class="ots-card ots-highlight">
      <strong class="ots-hl-value">{item.value.replace(" → ", " to ")}</strong>
      <h3 class="ots-hl-title">{item.title}</h3>
      <Fold meaning={item.detail} path={item.source} />
    </article>
  );
}

/** The measurement about speed; it goes with the speed chart, not with the draft's. */
const SPEED_HIGHLIGHT = "sleeper-lag";

function Highlights({ items }: { readonly items: readonly Highlight[] }): JSX.Element | null {
  if (items.length === 0) return null;
  return (
    <section class="ots-highlights" aria-label="More measurements">
      {items.map((item) => (
        <HighlightCard key={item.id} item={item} />
      ))}
    </section>
  );
}

/** The season holding more than half of the summed title leads, worked out from the rows. */
function titleLeader(rows: readonly Seasons["rows"][number][]): string | null {
  const leads = rows.map((row) => ({
    season: row.season,
    lead: Math.max(0, row.title.advice - row.title.manager),
  }));
  const total = leads.reduce((sum, row) => sum + row.lead, 0);
  const top = [...leads].sort((a, b) => b.lead - a.lead)[0];
  return top !== undefined && leads.length > 1 && top.lead > total / 2 ? top.season : null;
}

/** The complete small print for every claim made elsewhere in short form (ads, the front
 * page, the store): who the comparison was with, what was and was not included, and the
 * numbers we keep out of headlines. Linked as "How we tested" (docs/CLAIMS.md). */
function HowWeTested(props: { readonly board: Scoreboard }): JSX.Element {
  const { seasons } = props.board;
  const head = headToHead(seasons);
  const rows = seasons?.rows.filter((row) => row.scope.startsWith("all leagues")) ?? [];
  const target = useRef<HTMLElement>(null);
  // The section is drawn only after the numbers arrive, so the browser cannot jump to
  // `#how-we-tested` itself: scroll to it, and move focus, once it exists.
  useEffect(() => {
    if (globalThis.location?.hash === "#how-we-tested") {
      target.current?.scrollIntoView();
      target.current?.focus({ preventScroll: true });
    }
  }, []);
  return (
    <section
      class="ots-card"
      id="how-we-tested"
      aria-labelledby="ots-how"
      tabIndex={-1}
      ref={target}
    >
      <Head
        id="ots-how"
        headline="How we tested: what each claim rests on, and what it doesn't show"
        sub="Short claims elsewhere (the store, the front page) point here for the full detail."
      />
      <ul class="ots-notes">
        <li>
          Draft claims come from replays of real Sleeper drafts: one team in each draft is drafted
          by our advice instead of the real manager, scored on real results. Same draft spot, no
          trades or waiver claims for either side. The real managers are of any skill. We have not
          shown that the draft advice beats the most active managers, and the replays are not
          results users got.
        </li>
        {rows.map((row) => (
          <li key={`${row.season} ${row.scope}`}>
            {row.season}: {count(row.drafts)} drafts, made the playoffs {pct(row.playoffs.advice)}{" "}
            vs {pct(row.playoffs.manager)}, won the title {pct(row.title.advice, 1)} vs{" "}
            {pct(row.title.manager, 1)}. Scored on {row.regularWeeks + row.playoffWeeks} weeks, with
            weeks {row.regularWeeks + 1} to {row.regularWeeks + row.playoffWeeks} as the playoffs.
          </li>
        ))}
        {head !== null && (
          <li>
            Championships,{" "}
            {rows.length > 1
              ? `${seasonList(rows.map((r) => r.season))} together`
              : "all measured seasons"}
            : {pct(head.titles.advice, 1)} vs {pct(head.titles.manager, 1)}, {pct(head.titleLift)}{" "}
            more than the real managers, over {count(head.drafts)} drafts.
            {titleLeader(rows) !== null && ` ${titleLeader(rows)} did most of it.`} Titles swing
            with one hot player, so no single season is a headline. This was measured on the version
            of {longDate(props.board.updated)}.
          </li>
        )}
        <li>
          Lineups: on past Sleeper leagues, checking before every kickoff gained about 0.7 points a
          week over managers who check often; about 0.5 with ESPN's lineup spots. It needs you to
          act on the messages.
        </li>
        <li>
          Waivers and trades are suggestions. They are not shown to beat active managers. Nothing
          here is a promise or a guarantee.
        </li>
      </ul>
      <SourceLink path="docs/CLAIMS.md" />
    </section>
  );
}

/** Speed and caching: worth having, but not what a reader comes for, so closed and last. */
function SpeedFold({ board }: { readonly board: Scoreboard }): JSX.Element {
  return (
    <details class="ots-card ots-speed-fold">
      <summary>How fast the advice arrives</summary>
      <SpeedSection speed={board.speed} />
      {board.highlights
        .filter((item) => item.id === SPEED_HIGHLIGHT)
        .map((item) => (
          <HighlightCard key={item.id} item={item} />
        ))}
    </details>
  );
}

export function StatsPage({ board }: { readonly board: Scoreboard }): JSX.Element {
  return (
    <div class="ots-page" data-commit={board.commit}>
      <Hero edge={board.edge} seasons={board.seasons} />
      <div class="ots-two">
        <EdgeSection edge={board.edge} />
        {board.seasons !== null && <SeasonsSection seasons={board.seasons} />}
      </div>
      {board.auction !== null && <AuctionSection auction={board.auction} />}
      <PredictionSection prediction={board.prediction} />
      <Highlights items={board.highlights.filter((item) => item.id !== SPEED_HIGHLIGHT)} />
      <HowWeTested board={board} />
      <SpeedFold board={board} />
      <footer class="ots-footer">
        Updated {longDate(board.updated)}. Every number measures past drafts and seasons. It is not
        a promise.
      </footer>
    </div>
  );
}
