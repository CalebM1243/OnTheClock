/**
 * Weekly power rankings: every team ordered by how strong it has played (its all-play
 * rate, recent weeks weighted more), with the move since last week, a one-line note
 * built from its numbers, and its rank week by week.
 */
import { Stale } from "./Stale";
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { PowerRankings as Power, PowerTeamOut } from "../core/api.gen";
import type { LeagueFetch, Platform } from "./load";
import { NoLeague, useChosenLeague } from "./Moves";
import { loadPower, type LoadedPower } from "./power-load";
import type { LeagueTab, TabProps } from "./types";
import { Loading } from "./Loading";
import { NeedsKey } from "./NeedsKey";

export interface PowerRankingsProps {
  readonly serverUrl: string;
  readonly fetch: LeagueFetch;
  readonly token: string;
  readonly platform: Platform;
  readonly leagueId: string;
}

export function PowerRankings(props: PowerRankingsProps): JSX.Element {
  const { serverUrl, fetch, token, platform, leagueId } = props;
  const [loaded, setLoaded] = useState<LoadedPower | null>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let live = true;
    setLoaded(null);
    void loadPower(fetch, serverUrl, token, platform, leagueId).then((result) => {
      if (live) setLoaded(result);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, platform, leagueId, attempt]);
  if (loaded === null) return <Loading>Ranking your league…</Loading>;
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
  return <PowerView power={loaded.power} />;
}

/** "▲ 2" / "▼ 1" / "–" and the words a screen reader says instead. */
export function movementText(
  movement: number,
  previous: number | null,
): {
  readonly glyph: string;
  readonly words: string;
  readonly tone: "up" | "down" | "same";
} {
  if (previous === null) return { glyph: "new", words: "first week ranked", tone: "same" };
  if (movement > 0) {
    return { glyph: `▲ ${movement}`, words: `up ${places(movement)}`, tone: "up" };
  }
  if (movement < 0) {
    return { glyph: `▼ ${-movement}`, words: `down ${places(-movement)}`, tone: "down" };
  }
  return { glyph: "–", words: "no change", tone: "same" };
}

function places(n: number): string {
  return n === 1 ? "1 place" : `${n} places`;
}

/** All-play record, "7-3" (a half win from a tie is shown as .5). */
export function allPlayRecord(team: PowerTeamOut): string {
  const wins = team.allPlayWins;
  const losses = team.allPlayGames - wins;
  const show = (n: number): string => (Number.isInteger(n) ? String(n) : n.toFixed(1));
  return `${show(wins)}-${show(losses)}`;
}

function PowerView(props: { readonly power: Power }): JSX.Element {
  const { power } = props;
  const teams = power.teams.length;
  return (
    <section class="ots-card" aria-labelledby="otl-power-title">
      <h2 id="otl-power-title" data-page-heading>
        Power rankings after week {power.week}
      </h2>
      <p class="otl-note">
        Against everyone: your record if you had played every team, every week.
      </p>
      <ol class="otl-power">
        {power.teams.map((team) => (
          <PowerRow key={team.team} team={team} teams={teams} />
        ))}
      </ol>
      <p class="otl-note">
        Ranked by that record: how many of the other teams each team would have beaten each week,
        with recent weeks counting more (a week's weight halves every 6 weeks). Ties go to points
        per game. On 40 real Sleeper seasons this predicted the rest of the regular season better
        than the win-loss record did. League average: {power.leagueAveragePoints.toFixed(1)} points
        a game.
        {power.includesPlayoffs ? " Includes playoff weeks." : ""}
      </p>
    </section>
  );
}

function PowerRow(props: { readonly team: PowerTeamOut; readonly teams: number }): JSX.Element {
  const { team, teams } = props;
  const move = movementText(team.movement, team.previousRank);
  return (
    <li class="otl-power-row">
      <span class="otl-power-rank" aria-hidden="true">
        {team.rank}
      </span>
      <span class={`otl-power-move otl-${move.tone}`}>
        <span aria-hidden="true">{move.glyph}</span>
        <span class="otl-sr">{move.words}</span>
      </span>
      <div class="otl-power-main">
        <strong>
          <span class="otl-sr">Rank {team.rank}: </span>
          {team.name}
        </strong>
        <span class="otl-power-blurb">{team.blurb}</span>
        <span class="otl-power-stats">
          {allPlayRecord(team)} against everyone · {team.averagePoints.toFixed(1)} pts a game
          {team.history.length >= 3 ? ` · last 3: ${team.recentPoints.toFixed(1)}` : ""}
        </span>
      </div>
      <RankLine history={team.history} teams={teams} />
    </li>
  );
}

const LINE_W = 96;
const LINE_H = 32;

/** Rank by week as a small line (1 at the top). */
export function RankLine(props: {
  readonly history: readonly number[];
  readonly teams: number;
}): JSX.Element | null {
  const { history, teams } = props;
  if (history.length < 2) return null;
  const step = LINE_W / (history.length - 1);
  const y = (rank: number): number =>
    teams <= 1 ? LINE_H / 2 : 3 + ((rank - 1) / (teams - 1)) * (LINE_H - 6);
  const points = history.map((rank, i) => `${(i * step).toFixed(1)},${y(rank).toFixed(1)}`);
  const last = history[history.length - 1] as number;
  return (
    <svg
      class="otl-power-line"
      width={LINE_W}
      height={LINE_H}
      viewBox={`-3 0 ${LINE_W + 6} ${LINE_H}`}
      role="img"
      aria-label={`Rank by week: ${history.join(", ")}`}
    >
      <polyline
        points={points.join(" ")}
        fill="none"
        stroke="var(--ot-series-1)"
        stroke-width="2"
      />
      <circle cx={LINE_W} cy={y(last)} r="3" fill="var(--ot-series-1)" />
    </svg>
  );
}

/** The tab: the league chosen on the Waivers tab (Sleeper) or the ESPN one the
 * extension last sent. */
function PowerPanel(props: TabProps): JSX.Element {
  const leagueId = useChosenLeague(props);
  if (typeof leagueId !== "string") {
    return (
      <NoLeague
        leagueId={leagueId}
        platform={props.platform}
        storage={props.storage}
        token={props.token}
      />
    );
  }
  return (
    <PowerRankings
      serverUrl={props.serverUrl}
      fetch={props.fetch}
      token={props.token}
      platform={props.platform}
      leagueId={leagueId}
    />
  );
}

export const POWER_CSS = `
.otl-power { list-style: none; margin: 0 0 4px; padding: 0; display: flex; flex-direction: column; gap: 8px; }
.otl-power-row { display: grid; grid-template-columns: 36px 52px 1fr auto; align-items: center; gap: 4px 12px; padding: 12px 14px; border-radius: var(--ot-radius-md); background: var(--ot-inset); border: 1px solid var(--ot-line); }
.otl-power-rank { font-size: var(--ot-text-xl); font-weight: 800; color: var(--ot-text); text-align: center; font-variant-numeric: tabular-nums; }
.otl-power-move { font-size: var(--ot-text-sm); font-weight: 700; font-variant-numeric: tabular-nums; }
.otl-up { color: var(--ot-good); }
.otl-down { color: var(--ot-bad); }
.otl-same { color: var(--ot-muted); }
.otl-power-main { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
.otl-power-main strong { font-size: var(--ot-text-base); overflow-wrap: anywhere; }
.otl-power-blurb { color: var(--ot-text-2); font-size: var(--ot-text-sm); }
.otl-power-stats { color: var(--ot-muted); font-size: var(--ot-text-xs); font-variant-numeric: tabular-nums; }
.otl-sr { position: absolute; width: 1px; height: 1px; padding: 0; margin: -1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; border: 0; }
@media (max-width: 640px) {
  .otl-power-row { grid-template-columns: 32px 44px 1fr; }
  .otl-power-line { grid-column: 3; }
}
`;

export const powerTab: LeagueTab = {
  needsOpponents: true,
  id: "power",
  label: "Power rankings",
  panel: (props) => <PowerPanel {...props} />,
  css: POWER_CSS,
};
