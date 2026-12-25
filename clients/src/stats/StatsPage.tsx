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
import { PageTitle } from "../site/PageTitle";
import { IntervalChart, Legend, PairedBars, Sized, type IntervalRow } from "./charts";
import { headToHead, pooledEdge, seasonList } from "./pooled";

export const REPO_URL = "https://github.com/CalebM1243/OnTheClock/blob/main/";

export const signed = (value: number): string =>
  `${value > 0 ? "+" : value < 0 ? "−" : ""}${Math.abs(Math.round(value))}`;
/** A whole count with thousands separators, the same everywhere on the page. */
export const count = (n: number): string => n.toLocaleString("en-US");
export const pct = (share: number, digits = 0): string => `${(share * 100).toFixed(digits)}%`;
export const seconds = (value: number): string => `${value.toFixed(value < 10 ? 1 : 0)} s`;
/** A difference of two shares in percentage points, e.g. "+11.5 pts". */
export const points = (share: number): string =>
  `${share > 0 ? "+" : share < 0 ? "−" : ""}${Math.abs(share * 100).toFixed(1)} pts`;

function SourceLink(props: { readonly path: string }): JSX.Element {
  return (
    <a class="ots-source" href={REPO_URL + props.path} rel="noreferrer noopener" target="_blank">
      Source: {props.path}
    </a>
  );
}

/** A section's name in small capitals, the one-line finding it shows, then what the
 * numbers are. The long explanation folds away (see `Fold`). */
function Head(props: {
  readonly id: string;
  readonly kicker: string;
  readonly headline: string;
  readonly sub: string;
}): JSX.Element {
  return (
    <header class="ots-head">
      <h3 id={props.id} class="ots-head-kicker">
        {props.kicker}
      </h3>
      <p class="ots-headline">{props.headline}</p>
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
      <summary>How this is figured</summary>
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
          <p class="ots-kicker">
            Draft advice vs the real managers, {seasonList(pooled.seasons)}
            {many ? " together" : ""}
          </p>
          <h3 id="ots-hero-title">
            <span class="ots-big">{signed(pooled.value)}</span>
            <span class="ots-big-unit">points per 17 weeks on average, likely between</span>
            <span class="ots-big">
              {signed(pooled.low)} and {signed(pooled.high)}
            </span>
          </h3>
          <p class="ots-sub ots-who">
            The real manager is whoever drafted that seat, of any skill. We have not shown that the
            draft advice beats the most active managers.
          </p>
          <p class="ots-sub">
            {many
              ? "All measured seasons pooled, each scaled to 17 weeks; no single season is the headline. "
              : ""}
            {count(pooled.drafts)} real Sleeper drafts, {count(pooled.seats)} seats. The range is
            for the average: one season alone could end below zero, because every draft of a season
            shares the same player results.
          </p>
        </div>
        <div class="ots-share">
          <SeatGrid share={pooled.betterSeat} />
          <Tile value={pct(pooled.betterSeat)} label="of seats did better with the advice" />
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

function edgeHeadline(edge: Edge): string {
  const pooled = pooledEdge(edge);
  if (pooled === null) return "";
  return `Advice finished ${signed(pooled.value)} points per 17 weeks ahead of the real manager on average over ${seasonList(pooled.seasons)}, likely between ${signed(pooled.low)} and ${signed(pooled.high)}`;
}

function EdgeSection({ edge }: { readonly edge: Edge }): JSX.Element {
  return (
    <section class="ots-card" aria-labelledby="ots-edge">
      <Head
        id="ots-edge"
        kicker="Points per season over the real manager"
        headline={edgeHeadline(edge)}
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
            title="Share of seats finishing first"
          />
        )}
      </Sized>
      <Legend names={["Advice", "Real manager"]} />
      <Fold meaning={edge.meaning} notes={edge.notes} path={edge.source}>
        <EdgeTable edge={edge} />
      </Fold>
    </section>
  );
}

function EdgeTable({ edge }: { readonly edge: Edge }): JSX.Element {
  return (
    <details>
      <summary>Table</summary>
      <table>
        <thead>
          <tr>
            <th>Season</th>
            <th>Drafts</th>
            <th>Seats</th>
            <th>With odds</th>
            <th>Without odds</th>
            <th>Better seat</th>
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
      </table>
    </details>
  );
}

function rateCell(rate: SeasonRate): string {
  return `${pct(rate.advice, 1)} vs ${pct(rate.manager, 1)} (${points(rate.advice - rate.manager)}, interval ${points(rate.low)} to ${points(rate.high)})`;
}

/** A season row's scope as a short chart label: "test part" or "12-team". */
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
      <table>
        <thead>
          <tr>
            <th>Season</th>
            <th>Seats</th>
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
      </table>
    </details>
  );
}

function SeasonsSection({ seasons }: { readonly seasons: Seasons }): JSX.Element {
  return (
    <section class="ots-card" aria-labelledby="ots-seasons">
      <Head
        id="ots-seasons"
        kicker="Head to head: weekly wins, playoffs and titles"
        headline={seasonsHeadline(seasons)}
        sub="Share of league seasons, advice against the manager who really drafted that seat."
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
      <Legend names={["Advice", "Real manager"]} />
      <Fold meaning={seasons.meaning} notes={seasons.notes} path={seasons.source}>
        <SeasonsTable seasons={seasons} />
      </Fold>
    </section>
  );
}

/** How far over the price the real buyer would have gone: measured per band, or a flat share. */
export const rival = (headroom: number | null): string =>
  headroom === null ? "measured per price band" : `${pct(headroom)} over the price`;

/** Chart label: the measured rows are the headline, the flat shares are sensitivity. */
const rivalLabel = (headroom: number | null): string =>
  headroom === null ? "rival as measured" : `rival +${pct(headroom)}`;

function auctionRows(auction: Auction): IntervalRow[] {
  return auction.rows.map((row) => ({
    label: `${row.season}, ${rivalLabel(row.headroom)}`,
    series: row.headroom === null ? ("ours" as const) : ("other" as const),
    ...row.points,
    tip: `${row.season} (${row.scope}), rival limit ${rival(row.headroom)}: ${signed(row.points.value)} [${signed(row.points.low)}, ${signed(row.points.high)}]`,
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
        kicker="Auction drafts: points per season over the real manager"
        headline={auctionHeadline(auction)}
        sub="Amber rows use the rival limit measured per price band; blue rows test flat limits."
      />
      {flat && (
        <Legend
          names={["Rival limit measured per price band", "Flat rival limits (sensitivity)"]}
        />
      )}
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
          <table>
            <thead>
              <tr>
                <th>Season</th>
                <th>Auctions</th>
                <th>Seats</th>
                <th>Rival would pay</th>
                <th>Points over the manager</th>
                <th>Better seat</th>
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
          </table>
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
      <table>
        <thead>
          <tr>
            <th>Tested on</th>
            <th>Picks</th>
            <th>Model</th>
            <th>How surprised the model was by the real pick (lower is better)</th>
            <th>Top 1</th>
            <th>Top 5</th>
            <th>Brier</th>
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
      </table>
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
        kicker="Who the other managers take"
        headline={predictionHeadline(prediction)}
        sub="Every real pick of a season the model never saw, replayed."
      />
      <Legend names={names} />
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
    <section class="ots-card" aria-labelledby="ots-speed">
      <Head
        id="ots-speed"
        kicker="How fast advice arrives"
        headline={`The slowest turn took ${seconds(Math.max(...speed.rows.map((row) => row.slowest))).replace(" ", "\u00a0")}, inside the ${speed.budgetFirstSeconds} s budget`}
        sub="Slowest turn of each timed replay of a real draft."
      />
      <Legend names={names} />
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
              label: `budget ${speed.budgetFirstSeconds} s`,
            }}
            title="Slowest turn per replay, seconds"
          />
        )}
      </Sized>
      <Fold
        meaning={`${speed.meaning} Budgets: ${speed.budgetFirstSeconds} s to the first advice, ${speed.budgetOwnOddsSeconds} s to advice on the board's own odds. Measured ${speed.measured}.`}
        path={speed.source}
      />
    </section>
  );
}

function Highlights({ items }: { readonly items: readonly Highlight[] }): JSX.Element | null {
  if (items.length === 0) return null;
  return (
    <section class="ots-highlights" aria-label="More measurements">
      {items.map((item) => (
        <article key={item.id} class="ots-card ots-highlight">
          <strong class="ots-hl-value">{item.value}</strong>
          <h3 class="ots-hl-title">{item.title}</h3>
          <p class="ots-meaning">{item.detail}</p>
          <SourceLink path={item.source} />
        </article>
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
  const top = leads.toSorted((a, b) => b.lead - a.lead)[0];
  return top !== undefined && leads.length > 1 && top.lead > total / 2 ? top.season : null;
}

/** The complete small print for every claim made elsewhere in short form (ads, the front
 * page, the store): who the comparison was with, what was and was not included, and the
 * numbers we keep out of headlines. Linked as "How we tested" (docs/CLAIMS.md). */
function HowWeTested(props: { readonly board: Scoreboard }): JSX.Element {
  const { seasons } = props.board;
  const head = headToHead(seasons);
  const rows = seasons?.rows.filter((row) => row.scope.startsWith("test part")) ?? [];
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
        kicker="How we tested"
        headline="What each claim rests on, and what it does not show"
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
            at commit {props.board.commit.slice(0, 7)}, dated {props.board.updated}.
          </li>
        )}
        <li>
          Lineups: on past Sleeper leagues, checking before every kickoff gained about 0.9 points a
          week over managers who check often; about half that with ESPN's lineup spots. It needs you
          to act on the messages.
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

export function StatsPage({ board }: { readonly board: Scoreboard }): JSX.Element {
  return (
    <div class="ots-page">
      <PageTitle title="How it did">
        What the advice would have done in past drafts, and how that was measured.
      </PageTitle>
      <Hero edge={board.edge} seasons={board.seasons} />
      <div class="ots-two">
        <EdgeSection edge={board.edge} />
        {board.seasons !== null && <SeasonsSection seasons={board.seasons} />}
      </div>
      {board.auction !== null && <AuctionSection auction={board.auction} />}
      <div class="ots-two">
        <PredictionSection prediction={board.prediction} />
        <SpeedSection speed={board.speed} />
      </div>
      <Highlights items={board.highlights} />
      <HowWeTested board={board} />
      <footer class="ots-footer">
        Updated {board.updated} from the scoreboard at commit {board.commit.slice(0, 7)}. Every
        number is a measurement of past drafts and seasons, not a promise; intervals are 95%.
      </footer>
    </div>
  );
}
