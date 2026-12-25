/**
 * Weekly power rankings: every team ordered by how strong it has played (its all-play
 * rate, recent weeks weighted more), with the move since last week, a one-line note
 * built from its numbers, and its rank week by week.
 */
import { Problem } from "../site/Problem";
import { WIDE_FROM } from "../site/wide";
import { Stale } from "./Stale";
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { PowerRankings as Power, PowerTeamOut } from "../core/api.gen";
import type { LeagueFetch, Platform } from "./load";
import { NoLeague, useChosenLeague } from "./Moves";
import { loadPower, type LoadedPower } from "./power-load";
import type { LeagueTab, TabProps } from "./types";
import { Loading } from "./Loading";
import { More } from "./More";
import { NeedsKey } from "./NeedsKey";
import { Figure, TeamRow } from "./TeamRow";
import { MORE } from "./more-meta";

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
      <Problem
        page
        what="the power rankings"
        message={loaded.message}
        onRetry={() => setAttempt((n) => n + 1)}
      />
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
    <section class="ots-card otl-page otl-topcard" aria-labelledby="otl-power-title">
      <h2 id="otl-power-title" data-page-heading>
        Power rankings after week {power.week}
      </h2>
      <ol class="otl-teams ots-list2">
        {power.teams.map((team) => (
          <PowerRow key={team.team} team={team} teams={teams} />
        ))}
      </ol>
      <More label="How the ranking works">
        <p class="otl-note">
          Against everyone: your record if you had played every team, every week. Ranked by that
          record: how many of the other teams each team would have beaten each week, with recent
          weeks counting more (a week's weight halves every 6 weeks). Ties go to points per game. On
          40 real Sleeper seasons this predicted the rest of the regular season better than the
          win-loss record did. League average: {power.leagueAveragePoints.toFixed(1)} points a game.
          {power.includesPlayoffs ? " Includes playoff weeks." : ""}
        </p>
      </More>
    </section>
  );
}

/** The team's sentence without its points a game: that number stands beside it. */
export function withoutAverage(blurb: string): string {
  return blurb
    .replace(/^Holds at /, "Holds steady at ")
    .replace(/ at \d+(\.\d+)? points a game/, "");
}

function PowerRow(props: { readonly team: PowerTeamOut; readonly teams: number }): JSX.Element {
  const { team, teams } = props;
  const move = movementText(team.movement, team.previousRank);
  return (
    <li class="otl-power-row">
      <TeamRow
        team={team.team}
        name={team.name}
        size={team.rank === 1 ? "l" : "m"}
        place={
          <>
            <span aria-hidden="true">{team.rank}</span>
            <span class="otl-sr">Rank {team.rank}: </span>
            <span class={`otl-power-move otl-${move.tone}`}>
              {move.glyph !== "–" && <span aria-hidden="true">{move.glyph}</span>}
              <span class="otl-sr">{move.words}</span>
            </span>
          </>
        }
        right={
          <>
            <Figure under="pts a game">{team.averagePoints.toFixed(1)}</Figure>
            <RankLine history={team.history} teams={teams} />
          </>
        }
      >
        <span class="otl-power-blurb">
          {withoutAverage(team.blurb)}{" "}
          <span class="otl-power-stats">{allPlayRecord(team)} against everyone.</span>
        </span>
      </TeamRow>
    </li>
  );
}

const LINE_W = 72;
const LINE_H = 24;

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
      preserveAspectRatio="xMaxYMid meet"
      role="img"
      aria-label={`Rank by week: ${history.join(", ")}`}
    >
      <polyline points={points.join(" ")} fill="none" stroke="var(--ot-other)" stroke-width="2" />
      <circle cx={LINE_W} cy={y(last)} r="3" fill="var(--ot-text)" />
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
.ots-card .otl-power-row { align-items: flex-start; }
.otl-power-row .otl-place { padding-top: 9px; }
.otl-power-row:first-child .otl-place { color: var(--ot-text); font-size: var(--ot-text-title); padding-top: 16px; }
.otl-power-row:first-child .otl-team-name { font-family: var(--ot-font-head); font-size: var(--ot-text-xl); font-weight: 700; line-height: 1.1; }
.otl-power-row:first-child .otl-fig-num { font-size: var(--ot-text-title); }
.otl-power-move { font-family: var(--ot-font); font-size: var(--ot-text-xs); font-weight: 700; white-space: nowrap; }
.otl-up { color: var(--ot-good); }
.otl-down { color: var(--ot-bad); }
.otl-same { color: var(--ot-muted); }
.otl-power-blurb { color: var(--ot-text-2); font-size: var(--ot-text-sm); line-height: 1.35; overflow-wrap: anywhere; }
.otl-power-stats { color: var(--ot-muted); white-space: nowrap; font-variant-numeric: tabular-nums; }
.otl-power-line { display: block; }
/* On a phone the words under the name take the row's whole width. */
@media (max-width: 520px) {
  .otl-power-row.otl-power-row { display: grid; grid-template-columns: auto auto minmax(0, 1fr) auto; column-gap: var(--ot-space-3); row-gap: 2px; align-items: center; }
  .otl-power-row .otl-team-words { display: contents; }
  .otl-power-row .otl-team-name { grid-area: 1 / 3; }
  .otl-power-row .otl-team-right { grid-area: 1 / 4; }
  .otl-power-row .otl-power-blurb { grid-column: 1 / -1; margin-top: 2px; }
  .otl-power-row .otl-place, .otl-power-row:first-child .otl-place { padding-top: 0; }
}
@media (min-width: 700px) {
  .otl-power-row .otl-team-right { flex-direction: row-reverse; align-items: center; gap: var(--ot-space-5); align-self: center; }
  .otl-power-row .otl-fig { min-width: 80px; }
  .otl-power-line { width: 216px; height: 48px; }
}
/* A line of words a team: two columns only where they are wide enough to read. */
@media (max-width: 1199px) { .ots-list2.ots-list2:has(> .otl-power-row) { columns: 1; } }
@media ${WIDE_FROM} {
  .otl-power-row .otl-team-right { gap: var(--ot-space-3); }
  .otl-power-row .otl-fig { min-width: 72px; }
  .otl-power-line { width: 120px; }
}
`;

export const powerTab: LeagueTab = {
  ...MORE.power,
  panel: (props) => <PowerPanel {...props} />,
  css: POWER_CSS,
};
