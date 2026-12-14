/**
 * The stats page: what OnTheClock has measured about itself, each number with what it
 * means, its interval where it has one, and its source. Everything shown comes from
 * the server's `GET /api/v1/stats`, which serves the checked-in scoreboard data, so the
 * page never holds a number of its own.
 */
import type { JSX } from "preact";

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
import { IntervalChart, Legend, PairedBars, Sized, type IntervalRow } from "./charts";

export const REPO_URL = "https://github.com/CalebM1243/OnTheClock/blob/main/";

export const signed = (value: number): string =>
  `${value > 0 ? "+" : value < 0 ? "−" : ""}${Math.abs(Math.round(value))}`;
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

function Hero(props: {
  readonly edge: Edge;
  readonly seasons: Seasons | null;
}): JSX.Element | null {
  const [main, ...others] = props.edge.rows;
  if (main === undefined) return null;
  const titles = props.seasons?.rows.find((row) => row.season === main.season);
  return (
    <section class="ots-hero" aria-labelledby="ots-hero-title">
      <p class="ots-kicker">Draft advice vs the real managers, {main.season} season</p>
      <h2 id="ots-hero-title">
        <span class="ots-big">{signed(main.withOdds.value)}</span> points a season
      </h2>
      <p class="ots-sub">
        95% interval {signed(main.withOdds.low)} to {signed(main.withOdds.high)} · {main.drafts}{" "}
        real Sleeper drafts, {main.seats.toLocaleString("en-US")} seats
      </p>
      <div class="ots-tiles">
        <Tile value={pct(main.betterSeat)} label="of seats did better with the advice" />
        <Tile
          value={`${pct(main.firstPlaceAdvice, 1)} vs ${pct(main.firstPlaceManager, 1)}`}
          label="finished first: advice vs the real manager"
        />
        {titles !== undefined && (
          <Tile
            value={`${pct(titles.title.advice, 1)} vs ${pct(titles.title.manager, 1)}`}
            label="won the league title: advice vs the real manager"
          />
        )}
        {others.map((row) => (
          <Tile
            key={row.season}
            value={signed(row.withOdds.value)}
            label={`in ${row.season}, out of sample (${row.weeks} weeks so far)`}
          />
        ))}
      </div>
    </section>
  );
}

function Tile(props: { readonly value: string; readonly label: string }): JSX.Element {
  return (
    <div class="ots-tile">
      <strong>{props.value}</strong>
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
      <h3 id="ots-edge">Points per season over the real manager</h3>
      <p class="ots-meaning">{edge.meaning}</p>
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
      <ul class="ots-notes">
        {edge.notes.map((note) => (
          <li key={note}>{note}</li>
        ))}
      </ul>
      <EdgeTable edge={edge} />
      <SourceLink path={edge.source} />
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
              <td>{row.drafts}</td>
              <td>{row.seats}</td>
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

function SeasonsSection({ seasons }: { readonly seasons: Seasons }): JSX.Element {
  return (
    <section class="ots-card" aria-labelledby="ots-seasons">
      <h3 id="ots-seasons">Head to head: weekly wins, playoffs and titles</h3>
      <p class="ots-meaning">{seasons.meaning}</p>
      <Sized>
        {(g) => (
          <PairedBars
            g={g}
            groups={seasons.rows.map((row) => ({
              label: `${row.season} made the playoffs`,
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
      <Sized>
        {(g) => (
          <PairedBars
            g={g}
            groups={seasons.rows.map((row) => ({
              label: `${row.season} won the title`,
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
      <ul class="ots-notes">
        {seasons.notes.map((note) => (
          <li key={note}>{note}</li>
        ))}
      </ul>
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
                <td>{row.seats}</td>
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
      <SourceLink path={seasons.source} />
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

function AuctionSection({ auction }: { readonly auction: Auction }): JSX.Element {
  const flat = auction.rows.some((row) => row.headroom !== null);
  return (
    <section class="ots-card" aria-labelledby="ots-auction">
      <h3 id="ots-auction">Auction drafts: points per season over the real manager</h3>
      <p class="ots-meaning">{auction.meaning}</p>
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
      <ul class="ots-notes">
        {auction.notes.map((note) => (
          <li key={note}>{note}</li>
        ))}
      </ul>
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
                <td>{row.auctions}</td>
                <td>{row.seats}</td>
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
      <SourceLink path={auction.source} />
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
            <th>Log-loss</th>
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
                <td>{row.picks.toLocaleString("en-US")}</td>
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

function PredictionSection({ prediction }: { readonly prediction: Prediction }): JSX.Element {
  const names: [string, string] = [prediction.modelName, prediction.baselineName];
  return (
    <section class="ots-card" aria-labelledby="ots-pred">
      <h3 id="ots-pred">Who the other managers take</h3>
      <p class="ots-meaning">{prediction.meaning}</p>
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
      <h4>Log-loss of the real pick (lower is better)</h4>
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
            title="Log-loss by season"
          />
        )}
      </Sized>
      <PredictionTable prediction={prediction} names={names} />
      <SourceLink path={prediction.source} />
    </section>
  );
}

function SpeedSection({ speed }: { readonly speed: Speed }): JSX.Element {
  const names: [string, string] = ["First advice", "Advice on the board's own odds"];
  return (
    <section class="ots-card" aria-labelledby="ots-speed">
      <h3 id="ots-speed">How fast advice arrives</h3>
      <p class="ots-meaning">{speed.meaning}</p>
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
      <p class="ots-meaning">
        Slowest turn of each replay. Budgets: {speed.budgetFirstSeconds} s to the first advice,{" "}
        {speed.budgetOwnOddsSeconds} s to advice on the board's own odds. Measured {speed.measured}.
      </p>
      <SourceLink path={speed.source} />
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
          <h3>{item.title}</h3>
          <p class="ots-meaning">{item.detail}</p>
          <SourceLink path={item.source} />
        </article>
      ))}
    </section>
  );
}

export function StatsPage({ board }: { readonly board: Scoreboard }): JSX.Element {
  return (
    <main class="ots-page">
      <Hero edge={board.edge} seasons={board.seasons} />
      <EdgeSection edge={board.edge} />
      {board.seasons !== null && <SeasonsSection seasons={board.seasons} />}
      {board.auction !== null && <AuctionSection auction={board.auction} />}
      <div class="ots-two">
        <PredictionSection prediction={board.prediction} />
        <SpeedSection speed={board.speed} />
      </div>
      <Highlights items={board.highlights} />
      <footer class="ots-footer">
        Updated {board.updated} from the scoreboard at commit {board.commit.slice(0, 7)}. Every
        number is a measurement of past drafts and seasons, not a promise; intervals are 95%.
      </footer>
    </main>
  );
}
