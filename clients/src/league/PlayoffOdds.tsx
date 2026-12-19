/**
 * Each team's playoff (and title) chances after every week of the season: the story of
 * when a season was won or lost. Lines are told apart by more than colour: your team
 * is thick with round markers, a team you pick is thick with square markers, every
 * team is labelled at the end of its line, and a table gives the same numbers.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { PlayoffOdds as Odds, OddsSwingOut } from "../core/api.gen";
import type { TextStore } from "../dashboard/remembered";
import type { LeagueFetch, Platform } from "./load";
import { ChartBox, ChartHead } from "./chartkit";
import { loadPlayoffOdds, type LoadedOdds } from "./oddsLoad";
import {
  CHART,
  chartSummary,
  curveOf,
  labelRows,
  oddsReadout,
  pathOf,
  percent,
  swingText,
  xAt,
  yAt,
  type Metric,
} from "./oddsChart";

export interface PlayoffOddsProps {
  readonly serverUrl: string;
  readonly fetch: LeagueFetch;
  readonly token: string;
  readonly platform: Platform;
  readonly leagueId: string;
  readonly username: string;
  /** Remembers the team picked on the chart, per league (ESPN doesn't say which is yours). */
  readonly storage: TextStore;
}

const PICKED_KEY = "ontheclock.league.odds-team.v1";

/** The team this browser last picked on the chart of `leagueId`, or `null`. */
export function loadPicked(storage: TextStore, leagueId: string): number | null {
  try {
    const saved: unknown = JSON.parse(storage.getItem(PICKED_KEY) ?? "{}");
    const team = (saved as Record<string, unknown>)[leagueId];
    return typeof team === "number" && Number.isInteger(team) ? team : null;
  } catch {
    return null;
  }
}

export function savePicked(storage: TextStore, leagueId: string, team: number | null): void {
  let saved: Record<string, unknown> = {};
  try {
    const parsed: unknown = JSON.parse(storage.getItem(PICKED_KEY) ?? "{}");
    if (typeof parsed === "object" && parsed !== null) saved = parsed as Record<string, unknown>;
  } catch {
    saved = {};
  }
  const kept = Object.fromEntries(Object.entries(saved).filter(([id]) => id !== leagueId));
  storage.setItem(PICKED_KEY, JSON.stringify(team === null ? kept : { ...kept, [leagueId]: team }));
}

export function PlayoffOdds(props: PlayoffOddsProps): JSX.Element {
  const { serverUrl, fetch, token, platform, leagueId, username, storage } = props;
  const [loaded, setLoaded] = useState<LoadedOdds | null>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let live = true;
    setLoaded(null);
    void loadPlayoffOdds(fetch, serverUrl, token, { platform, leagueId, username }).then(
      (result) => {
        if (live) setLoaded(result);
      },
    );
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, platform, leagueId, username, attempt]);
  if (loaded === null) return <p class="ots-status">Playing out your league's season…</p>;
  if (loaded.kind === "needs-key") {
    return (
      <p class="otd-problem" role="alert">
        Enter your access key on the Waivers tab first.
      </p>
    );
  }
  if (loaded.kind === "problem") {
    return (
      <div class="ots-status">
        <p class="otd-problem" role="alert">
          {loaded.message}
        </p>
        <button type="button" onClick={() => setAttempt((n) => n + 1)}>
          Try again
        </button>
      </div>
    );
  }
  return <OddsView odds={loaded.odds} storage={storage} leagueId={leagueId} />;
}

function OddsView(props: {
  readonly odds: Odds;
  readonly storage: TextStore;
  readonly leagueId: string;
}): JSX.Element {
  const { odds, storage, leagueId } = props;
  const [metric, setMetric] = useState<Metric>("playoffs");
  const [picked, setPickedState] = useState<number | null>(() => loadPicked(storage, leagueId));
  const setPicked = (team: number | null): void => {
    savePicked(storage, leagueId, team);
    setPickedState(team);
  };
  const label = metric === "title" ? "Title chances" : "Playoff chances";
  return (
    <section class="ots-card" aria-labelledby="otl-odds-title">
      <ChartHead
        id="otl-odds-title"
        kicker={`${label}, week by week`}
        headline={oddsHeadline(odds, metric, picked)}
        sub={`Odds after each week, from the games played by then and the schedule ahead. ${odds.playoffTeams} of ${odds.teams.length} teams make the playoffs${odds.inSeason ? "; the season is still going" : ""}.`}
      />
      <div class="otl-platforms" role="group" aria-label="Chances to show">
        {(["playoffs", "title"] as const).map((name) => (
          <button
            key={name}
            type="button"
            aria-pressed={metric === name}
            onClick={() => setMetric(name)}
          >
            {name === "playoffs" ? "Playoffs" : "Title"}
          </button>
        ))}
      </div>
      <div class="otl-scroll" tabindex={0} role="region" aria-label="Chart, scrolls sideways">
        <Chart odds={odds} metric={metric} picked={picked} />
      </div>
      <Legend odds={odds} picked={picked} onPick={setPicked} />
      <Swings odds={odds} />
      <OddsTable odds={odds} metric={metric} />
    </section>
  );
}

const TICKS = [0, 0.25, 0.5, 0.75, 1] as const;

/** The finding the chart shows: how the chosen team's chances moved over the season. */
export function oddsHeadline(odds: Odds, metric: Metric, picked: number | null): string {
  const id = picked ?? odds.mine;
  const team = odds.teams.find((t) => t.team === id);
  const what = metric === "title" ? "title" : "playoff";
  if (team === undefined) {
    const best = [...odds.teams].sort(
      (a, b) => (curveOf(b, metric).at(-1) ?? 0) - (curveOf(a, metric).at(-1) ?? 0),
    )[0];
    return best === undefined
      ? "Playoff odds"
      : `Team ${best.team} has the best ${what} chances now (${percent(curveOf(best, metric).at(-1) ?? 0)})`;
  }
  const curve = curveOf(team, metric);
  return `Team ${team.team}'s ${what} chances went from ${percent(curve[0] ?? 0)} to ${percent(curve.at(-1) ?? 0)}`;
}

function OddsAxes(props: { readonly weeks: readonly number[] }): JSX.Element {
  const count = props.weeks.length;
  return (
    <>
      {TICKS.map((tick) => (
        <g key={tick}>
          <line
            class="otc-grid"
            x1={CHART.left}
            x2={CHART.width - CHART.right}
            y1={yAt(tick)}
            y2={yAt(tick)}
          />
          <text class="otc-tick" x={CHART.left - 6} y={yAt(tick) + 4} text-anchor="end">
            {Math.round(tick * 100)}%
          </text>
        </g>
      ))}
      {props.weeks.map((week, i) => (
        <text
          key={week}
          class="otc-tick"
          x={xAt(i, count)}
          y={CHART.height - 12}
          text-anchor="middle"
        >
          {week}
        </text>
      ))}
    </>
  );
}

function Chart(props: {
  readonly odds: Odds;
  readonly metric: Metric;
  readonly picked: number | null;
}): JSX.Element {
  const { odds, metric, picked } = props;
  const labels = labelRows(odds.teams, metric);
  const count = odds.weeks.length;
  const swung = new Set(odds.swings.map((s) => `${s.team}:${s.week}`));
  const order = [...odds.teams].sort(
    (a, b) =>
      Number(a.team === odds.mine || a.team === picked) -
      Number(b.team === odds.mine || b.team === picked),
  );
  return (
    <ChartBox
      height={CHART.height}
      fixedWidth={CHART.width}
      top={CHART.top}
      bottom={CHART.bottom}
      label={chartSummary(odds, metric)}
      readout={(px) => oddsReadout(odds, metric, picked, px)}
    >
      {() => (
        <>
          <OddsAxes weeks={odds.weeks} />
          {order.map((team) => {
            const curve = curveOf(team, metric);
            const kind =
              team.team === odds.mine ? "mine" : team.team === picked ? "picked" : "other";
            return (
              <g key={team.team} class={`otl-line otl-${kind}`}>
                <path d={pathOf(curve)} fill="none" />
                {kind !== "other" &&
                  curve.map((v, i) => <Marker key={i} kind={kind} x={xAt(i, count)} y={yAt(v)} />)}
                {metric === "playoffs" &&
                  curve.map((v, i) =>
                    swung.has(`${team.team}:${odds.weeks[i]}`) ? (
                      <circle
                        key={`s${i}`}
                        class="otl-swing"
                        cx={xAt(i, count)}
                        cy={yAt(v)}
                        r={9}
                      />
                    ) : null,
                  )}
                <text
                  class="otl-end"
                  x={CHART.width - CHART.right + 6}
                  y={(labels.get(team.team) ?? 0) + 4}
                >
                  T{team.team}
                </text>
              </g>
            );
          })}
        </>
      )}
    </ChartBox>
  );
}

function Marker(props: {
  readonly kind: "mine" | "picked";
  readonly x: number;
  readonly y: number;
}): JSX.Element {
  const { kind, x, y } = props;
  return kind === "mine" ? (
    <circle cx={x} cy={y} r={4} />
  ) : (
    <rect x={x - 3.5} y={y - 3.5} width={7} height={7} />
  );
}

function Legend(props: {
  readonly odds: Odds;
  readonly picked: number | null;
  readonly onPick: (team: number | null) => void;
}): JSX.Element {
  const { odds, picked, onPick } = props;
  return (
    <div class="otl-legend" role="group" aria-label="Highlight a team">
      {odds.teams.map((team) => (
        <button
          key={team.team}
          type="button"
          aria-pressed={picked === team.team}
          onClick={() => onPick(picked === team.team ? null : team.team)}
        >
          Team {team.team}
          {team.team === odds.mine ? " (you)" : ""}
        </button>
      ))}
    </div>
  );
}

function Swings(props: { readonly odds: Odds }): JSX.Element | null {
  const { odds } = props;
  if (odds.swings.length === 0) return null;
  return (
    <div>
      <h3 class="otl-sub">Swing weeks (ringed on the chart)</h3>
      <ul class="otl-swings">
        {odds.swings.map((swing: OddsSwingOut) => (
          <li key={`${swing.team}-${swing.week}`}>{swingText(odds, swing)}</li>
        ))}
      </ul>
    </div>
  );
}

function OddsTable(props: { readonly odds: Odds; readonly metric: Metric }): JSX.Element {
  const { odds, metric } = props;
  return (
    <details class="otl-details">
      <summary>Show as a table</summary>
      <div class="otl-scroll" tabindex={0} role="region" aria-label="Chart, scrolls sideways">
        <table class="otl-table otl-odds-table">
          <caption class="otl-sr">
            {metric === "title" ? "Title" : "Playoff"} chances after each week
          </caption>
          <thead>
            <tr>
              <th scope="col">Team</th>
              {odds.weeks.map((week) => (
                <th key={week} scope="col">
                  Wk {week}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {odds.teams.map((team) => (
              <tr key={team.team}>
                <th scope="row">
                  Team {team.team}
                  {team.team === odds.mine ? " (you)" : ""}
                </th>
                {curveOf(team, metric).map((v, i) => (
                  <td key={i} class="num">
                    {percent(v)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </details>
  );
}
