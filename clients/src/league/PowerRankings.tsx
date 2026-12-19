/**
 * Weekly power rankings: every team ordered by how strong it has played (its all-play
 * rate, recent weeks weighted more), with the move since last week, a one-line note
 * built from its numbers, and its rank week by week.
 */
import { CHARTKIT_CSS, ChartHead, Note } from "./chartkit";
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { PowerRankings as Power, PowerTeamOut } from "../core/api.gen";
import type { LeagueFetch, Platform } from "./load";
import { NoLeague, useChosenLeague } from "./Moves";
import { loadPower, type LoadedPower } from "./power-load";
import type { LeagueTab, TabProps } from "./types";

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
  if (loaded === null) return <p class="ots-status">Ranking your league…</p>;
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

/** The finding the ranking shows: the leader, and the biggest mover if there is one. */
export function powerHeadline(power: Power): string {
  const top = power.teams[0];
  if (top === undefined) return "Power rankings";
  const mover = [...power.teams].sort((a, b) => b.movement - a.movement)[0];
  const rise =
    mover !== undefined && mover.movement >= 2 && mover.team !== top.team
      ? `; ${mover.name} climbed ${mover.movement} places`
      : "";
  return `${top.name} lead the league${rise}`;
}

function PowerView(props: { readonly power: Power }): JSX.Element {
  const { power } = props;
  const teams = power.teams.length;
  return (
    <section class="ots-card" aria-labelledby="otl-power-title">
      <ChartHead
        id="otl-power-title"
        kicker={`Power rankings · week ${power.week}`}
        headline={powerHeadline(power)}
        sub="Ranked by all-play record, recent weeks counting more. The line is each team's rank week by week."
      />
      <ol class="otl-power">
        {power.teams.map((team) => (
          <PowerRow key={team.team} team={team} teams={teams} lastWeek={power.week} />
        ))}
      </ol>
      <Note>
        All-play is how many of the other teams each team would have beaten each week; a week's
        weight halves every 6 weeks, and ties go to points per game. On 40 real Sleeper seasons this
        predicted the rest of the regular season better than the win-loss record did. League
        average: {power.leagueAveragePoints.toFixed(1)} points a game.
      </Note>
    </section>
  );
}

function PowerRow(props: {
  readonly team: PowerTeamOut;
  readonly teams: number;
  readonly lastWeek: number;
}): JSX.Element {
  const { team, teams, lastWeek } = props;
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
      </div>
      <dl class="otl-power-stats">
        <div>
          <dt>All-play</dt>
          <dd>{allPlayRecord(team)}</dd>
        </div>
        <div>
          <dt>Pts/game</dt>
          <dd>{team.averagePoints.toFixed(1)}</dd>
        </div>
        <div>
          <dt>Last 3</dt>
          <dd>{team.recentPoints.toFixed(1)}</dd>
        </div>
      </dl>
      <RankLine history={team.history} teams={teams} lastWeek={lastWeek} />
    </li>
  );
}

const LINE_W = 120;
const LINE_H = 36;

/** Rank by week as a small line (1 at the top). Pointing at or touching it reads the
 * week and rank under the pointer. `lastWeek` is the week of the final point. */
export function RankLine(props: {
  readonly history: readonly number[];
  readonly teams: number;
  readonly lastWeek?: number;
}): JSX.Element | null {
  const { history, teams } = props;
  const [at, setAt] = useState<number | null>(null);
  if (history.length < 2) return null;
  const step = LINE_W / (history.length - 1);
  const y = (rank: number): number =>
    teams <= 1 ? LINE_H / 2 : 3 + ((rank - 1) / (teams - 1)) * (LINE_H - 6);
  const points = history.map((rank, i) => `${(i * step).toFixed(1)},${y(rank).toFixed(1)}`);
  const shown = at ?? history.length - 1;
  const week = props.lastWeek === undefined ? null : props.lastWeek - (history.length - 1 - shown);
  const pick = (event: PointerEvent): void => {
    const box = (event.currentTarget as SVGElement).getBoundingClientRect();
    const f = (event.clientX - box.left) / Math.max(box.width, 1);
    setAt(Math.min(history.length - 1, Math.max(0, Math.round(f * (history.length - 1)))));
  };
  return (
    <span class="otl-power-spark">
      <svg
        class="otl-power-line"
        width={LINE_W}
        height={LINE_H}
        viewBox={`-3 0 ${LINE_W + 6} ${LINE_H}`}
        role="img"
        aria-label={`Rank by week: ${history.join(", ")}`}
        onPointerMove={pick}
        onPointerDown={pick}
        onPointerLeave={() => setAt(null)}
      >
        <polyline
          points={points.join(" ")}
          fill="none"
          stroke="#8a95a5"
          stroke-width="2"
          stroke-linejoin="round"
        />
        <circle
          cx={shown * step}
          cy={y(history[shown] as number)}
          r="4"
          fill="#ffb224"
          stroke="#161b22"
          stroke-width="2"
        />
      </svg>
      <span class="otl-power-spark-text" aria-hidden="true">
        {week === null ? "Rank" : `Wk ${week}`} #{history[shown]}
      </span>
    </span>
  );
}

/** The tab: the league chosen on the Waivers tab (Sleeper) or the ESPN one the
 * extension last sent. */
function PowerPanel(props: TabProps): JSX.Element {
  const leagueId = useChosenLeague(props);
  if (leagueId === undefined || leagueId === null) {
    return <NoLeague leagueId={leagueId} platform={props.platform} />;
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

export const POWER_CSS = `${CHARTKIT_CSS}
.otl-power { list-style: none; margin: 0 0 4px; padding: 0; }
.otl-power-row { display: grid; grid-template-columns: 34px 46px minmax(0, 1fr) auto 120px; align-items: center; gap: 4px 14px; padding: 12px 6px; margin: 0 -6px; border-top: 1px solid #232b36; border-radius: 4px; }
.otl-power-row:first-child { border-top: 0; }
.otl-power-row:hover { background: #161d26; }
.otl-power-rank { font-size: 24px; font-weight: 800; letter-spacing: -0.02em; color: #8a95a5; text-align: right; font-variant-numeric: tabular-nums; }
.otl-power-row:first-child .otl-power-rank { color: #ffb224; }
.otl-power-move { font-size: 12px; font-weight: 700; font-variant-numeric: tabular-nums; }
.otl-up { color: #5fd38d; }
.otl-down { color: #ff8a7a; }
.otl-same { color: #8a95a5; }
.otl-power-main { display: flex; flex-direction: column; gap: 1px; min-width: 0; }
.otl-power-main strong { font-size: 16px; letter-spacing: -0.005em; overflow-wrap: anywhere; }
.otl-power-blurb { color: #a7b1bf; font-size: 13px; }
.otl-power-spark { display: flex; flex-direction: column; align-items: flex-end; gap: 2px; }
.otl-power-line { touch-action: pan-y; cursor: crosshair; }
.otl-power-spark-text { font-size: 11px; color: #a7b1bf; font-variant-numeric: tabular-nums; }
.otl-power-stats { display: flex; gap: 16px; margin: 0; }
.otl-power-stats div { display: flex; flex-direction: column; align-items: flex-end; }
.otl-power-stats dt { font-size: 10px; letter-spacing: 0.1em; text-transform: uppercase; color: #8a95a5; }
.otl-power-stats dd { margin: 0; font-size: 14px; font-weight: 600; color: #f4f6f9; font-variant-numeric: tabular-nums; }
.otl-sr { position: absolute; width: 1px; height: 1px; padding: 0; margin: -1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; border: 0; }
@media (max-width: 760px) {
  .otl-power-row { grid-template-columns: 30px 40px minmax(0, 1fr) 96px; }
  .otl-power-main { grid-column: 3; grid-row: 1; }
  .otl-power-spark { grid-column: 4; grid-row: 1; }
  .otl-power-line { max-width: 96px; height: auto; }
  .otl-power-stats { grid-column: 3 / -1; grid-row: 2; gap: 18px; }
  .otl-power-stats div { align-items: flex-start; }
}
`;

export const powerTab: LeagueTab = {
  id: "power",
  label: "Power rankings",
  panel: (props) => <PowerPanel {...props} />,
  css: POWER_CSS,
};
