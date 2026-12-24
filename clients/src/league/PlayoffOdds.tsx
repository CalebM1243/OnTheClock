/**
 * Each team's playoff (and title) chances after every week of the season: the story of
 * when a season was won or lost. Lines are told apart by more than colour: your team
 * is thick with round markers, a team you pick is thick with square markers, every
 * team is labelled at the end of its line, and a table gives the same numbers.
 */
import { Stale } from "./Stale";
import type { ComponentChildren, JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import type { PlayoffOdds as Odds, OddsSwingOut } from "../core/api.gen";
import type { TextStore } from "../dashboard/remembered";
import type { LeagueFetch, Platform } from "./load";
import { teamLabelFor } from "./names";
import { loadPlayoffOdds, type LoadedOdds } from "./oddsLoad";
import {
  CHART,
  chanceWords,
  chartSummary,
  curveOf,
  labelRows,
  ownChance,
  pathOf,
  percent,
  roundText,
  swingText,
  xAt,
  yAt,
  type Metric,
} from "./oddsChart";
import { Loading } from "./Loading";
import { NeedsKey } from "./NeedsKey";

export interface PlayoffOddsProps {
  readonly serverUrl: string;
  readonly fetch: LeagueFetch;
  readonly token: string;
  readonly platform: Platform;
  readonly leagueId: string;
  readonly username: string;
  /** Remembers the team picked on the chart, per league (ESPN doesn't say which is yours; with a waivers read of the league the server marks it). */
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
  if (loaded === null) return <Loading>Playing out your league's season…</Loading>;
  if (loaded.kind === "needs-key") {
    return <NeedsKey wrongKey={loaded.wrongKey} />;
  }
  if (loaded.kind === "stale") return <Stale message={loaded.message} />;
  if (loaded.kind !== "ok") {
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
      <h2 id="otl-odds-title" data-page-heading>
        {odds.bracket ? "Your title chance" : `${label}, week by week`}
      </h2>
      <OwnChance odds={odds} metric={metric} picked={picked} />
      <BracketList odds={odds} picked={picked} />
      {odds.bracket ? <h3 class="otl-before">Before the playoffs started, week by week</h3> : null}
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
      <Scroller>
        <Chart odds={odds} metric={metric} picked={picked} />
      </Scroller>
      <p class="otl-note">
        Each point is what the odds were after that week, using only the games played by then and
        the schedule ahead. {odds.playoffTeams} of {odds.teams.length} teams make the playoffs
        {odds.inSeason ? "; the season is still going" : ""}.
      </p>
      <Legend odds={odds} picked={picked} onPick={setPicked} />
      <Swings odds={odds} />
      <OddsTable odds={odds} metric={metric} />
    </section>
  );
}

/** The chance this page is about, first: yours (or the picked team's), in words. */
function OwnChance(props: {
  readonly odds: Odds;
  readonly metric: Metric;
  readonly picked: number | null;
}): JSX.Element {
  const own = ownChance(props.odds, props.metric, props.picked);
  if (own === null) {
    return <p class="otl-now-none">Pick your team below to see its chance.</p>;
  }
  return (
    <div class="otl-now" role="group" aria-label={own.spoken}>
      <div class="otl-now-num" aria-hidden="true">
        {own.big}
      </div>
      <div class="otl-now-text" aria-hidden="true">
        <div class="otl-now-about">{own.about}</div>
        <div class="otl-now-detail">{own.detail}</div>
      </div>
    </div>
  );
}

const CAVEATS: Readonly<Record<string, string>> = {
  "rebuilt from the seeds":
    "The league's own bracket wasn't read, so this one is rebuilt from the seeds and the weeks played.",
  "ESPN brackets are untested":
    "ESPN playoff brackets have not been tested on a real league yet: check the pairings.",
};

/** Who is still in once the playoffs have started, best chance first, and who is out. */
function BracketList(props: {
  readonly odds: Odds;
  readonly picked: number | null;
}): JSX.Element | null {
  const { odds, picked } = props;
  const bracket = odds.bracket;
  if (!bracket) return null;
  const name = (team: number): string => teamLabelFor(odds.teamNames, team, odds.mine);
  const stillIn = bracket.teams.filter((t) => t.state !== "out");
  const out = bracket.teams.filter((t) => t.state === "out" && t.outRound !== null);
  return (
    <div class="otl-bk">
      {stillIn.length > 0 && (
        <ul class="otl-bk-list" aria-label="Teams still in the playoffs, best chance first">
          {stillIn.map((t) => (
            <li
              key={t.team}
              class={
                t.team === odds.mine || t.team === picked ? "otl-bk-row otl-bk-mine" : "otl-bk-row"
              }
            >
              <span class="otl-bk-team">{name(t.team)}</span>
              <span class="otl-bk-chance">
                {t.state === "champion" ? "Champion" : chanceWords(t.title, false)}
              </span>
              {t.state === "in" && (
                <span class="otl-bk-vs">
                  {t.opponent === null ? "bye" : `vs ${name(t.opponent)}`}
                </span>
              )}
            </li>
          ))}
        </ul>
      )}
      {out.length > 0 && (
        <ul class="otl-bk-out" aria-label="Teams out of the playoffs">
          {out.map((t) => (
            <li key={t.team}>
              {name(t.team)}: out in {roundText(t.outRound ?? "")}
            </li>
          ))}
        </ul>
      )}
      {bracket.round !== "done" && (
        <p class="otl-note">Good to a few points. Lineups can still change.</p>
      )}
      {bracket.note !== null && <p class="otl-note">{bracket.note}</p>}
      {bracket.caveats.map((c) => (
        <p key={c} class="otl-note">
          {CAVEATS[c] ?? c}
        </p>
      ))}
    </div>
  );
}

/** A box that scrolls sideways and opens on the newest week (the right-hand end), where a
 * narrow screen would otherwise show the oldest weeks and cut the rest off. */
function Scroller(props: { readonly children: ComponentChildren }): JSX.Element {
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = box.current;
    if (el === null) return;
    const toEnd = (): void => {
      el.scrollLeft = el.scrollWidth;
    };
    toEnd();
    // The table sits in a closed <details>, which has no width until it opens.
    const details = el.closest("details");
    details?.addEventListener("toggle", toEnd);
    return () => details?.removeEventListener("toggle", toEnd);
  }, []);
  return (
    <div
      ref={box}
      class="otl-scroll"
      tabindex={0}
      role="region"
      aria-label="Chart, scrolls sideways"
    >
      {props.children}
    </div>
  );
}

const TICKS = [0, 0.25, 0.5, 0.75, 1] as const;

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
    <svg
      class="otl-chart"
      viewBox={`0 0 ${CHART.width} ${CHART.height}`}
      role="img"
      aria-label={chartSummary(odds, metric)}
    >
      {TICKS.map((tick) => (
        <g key={tick}>
          <line
            class="otl-grid"
            x1={CHART.left}
            x2={CHART.width - CHART.right}
            y1={yAt(tick)}
            y2={yAt(tick)}
          />
          <text class="otl-axis" x={CHART.left - 6} y={yAt(tick) + 4} text-anchor="end">
            {Math.round(tick * 100)}%
          </text>
        </g>
      ))}
      {odds.weeks.map((week, i) => (
        <text
          key={week}
          class="otl-axis"
          x={xAt(i, count)}
          y={CHART.height - 12}
          text-anchor="middle"
        >
          {week}
        </text>
      ))}
      {order.map((team) => {
        const curve = curveOf(team, metric);
        const kind = team.team === odds.mine ? "mine" : team.team === picked ? "picked" : "other";
        return (
          <g key={team.team} class={`otl-line otl-${kind}`}>
            <title>{teamLabelFor(odds.teamNames, team.team, odds.mine)}</title>
            <path d={pathOf(curve)} fill="none" />
            {kind !== "other" &&
              curve.map((v, i) => <Marker key={i} kind={kind} x={xAt(i, count)} y={yAt(v)} />)}
            {metric === "playoffs" &&
              curve.map((v, i) =>
                swung.has(`${team.team}:${odds.weeks[i]}`) ? (
                  <circle key={`s${i}`} class="otl-swing" cx={xAt(i, count)} cy={yAt(v)} r={9} />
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
    </svg>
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
          {teamLabelFor(odds.teamNames, team.team, odds.mine)}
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
      <Scroller>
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
                <th scope="row">{teamLabelFor(odds.teamNames, team.team, odds.mine)}</th>
                {curveOf(team, metric).map((v, i, all) => (
                  <td key={i} class="num">
                    {percent(v, !odds.inSeason && metric === "playoffs" && i === all.length - 1)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </Scroller>
    </details>
  );
}
