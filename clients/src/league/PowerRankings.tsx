/**
 * Weekly power rankings: every team ordered by how strong it has played (its all-play
 * rate, recent weeks weighted more), with the move since last week, a one-line note
 * built from its numbers, and its rank week by week.
 */
import { ordinal } from "../core/ordinal";
import { Icon } from "../site/Icon";
import { Problem } from "../site/Problem";
import { TeamDisc } from "../site/TeamDisc";
import { WIDE_FROM } from "../site/wide";
import { BeforeWeekOne } from "./BeforeWeekOne";
import { Stale } from "./Stale";
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { PowerRankings as Power, PowerTeamOut } from "../core/api.gen";
import { usernameFor, type LeagueFetch, type Platform } from "./load";
import { YOU } from "./names";
import { NoLeague, useChosenLeague } from "./Moves";
import { loadPower, type LoadedPower } from "./power-load";
import type { LeagueTab, TabProps } from "./types";
import { StrengthsCard, STRENGTHS_CSS, useStrengths } from "./Strengths";
import { Loading } from "./Loading";
import { More } from "./More";
import { NeedsKey } from "./NeedsKey";
import { useMoreLines } from "./more-facts";
import { powerLine } from "./more-lines";
import { MORE } from "./more-meta";

export interface PowerRankingsProps {
  readonly serverUrl: string;
  readonly fetch: LeagueFetch;
  readonly token: string;
  readonly platform: Platform;
  readonly leagueId: string;
  readonly username?: string | undefined;
}

export function PowerRankings(props: PowerRankingsProps): JSX.Element {
  const { serverUrl, fetch, token, platform, leagueId, username } = props;
  const strengths = useStrengths(props);
  const [loaded, setLoaded] = useState<LoadedPower | null>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let live = true;
    setLoaded(null);
    void loadPower(fetch, serverUrl, token, platform, leagueId, undefined, username).then(
      (result) => {
        if (live) setLoaded(result);
      },
    );
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, platform, leagueId, username, attempt]);
  useMoreLines(leagueId, loaded?.kind === "ok" ? { power: powerLine(loaded.power) } : undefined);
  if (loaded === null) return <Loading>Ranking your league…</Loading>;
  if (loaded.kind === "needs-key") {
    return <NeedsKey wrongKey={loaded.wrongKey} />;
  }
  if (loaded.kind === "stale") {
    return loaded.waiting === true ? (
      <BeforeWeekOne page="power" message={loaded.message} />
    ) : (
      <Stale message={loaded.message} />
    );
  }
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
  const { power } = loaded;
  return (
    <>
      <PowerView power={power} platform={platform} />
      <StrengthsCard
        loaded={strengths.loaded}
        names={power.teams}
        mine={power.myTeam}
        onAgain={strengths.again}
      />
    </>
  );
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

/** The rows that keep their sentence in view: the leader, the week's biggest climb and its
 * biggest fall. Of two level moves the higher ranked team's counts; none in a first week. */
export function callouts(teams: readonly PowerTeamOut[]): ReadonlySet<number> {
  const moved = teams.filter((t) => t.previousRank !== null);
  const most = (way: 1 | -1): PowerTeamOut | undefined =>
    moved.reduce<PowerTeamOut | undefined>(
      (best, t) => (t.movement * way > (best?.movement ?? 0) * way ? t : best),
      undefined,
    );
  return new Set([teams[0], most(1), most(-1)].flatMap((t) => (t === undefined ? [] : [t.team])));
}

/** Your own place, over the list: the one large figure of the page, with its move and the
 * numbers behind it, and where you stood after each week. */
function YourPlace(props: { readonly team: PowerTeamOut; readonly power: Power }): JSX.Element {
  const { team, power } = props;
  const move = movementText(team.movement, team.previousRank);
  return (
    <div class="otl-yours">
      <p class="otl-yours-place">
        <span class="otl-yours-who">
          <TeamDisc team={team.team} name={team.name} mine size="s" />
          <span>Your place</span>
        </span>{" "}
        <strong>{ordinal(team.rank)}</strong>{" "}
        <span class={`otl-yours-move otl-${move.tone}`}>
          {team.movement !== 0 && <span aria-hidden="true">{move.glyph}</span>}
          <span class={team.movement === 0 ? undefined : "otl-sr"}>{move.words}</span>
        </span>
      </p>
      <PlaceChart history={team.history} teams={power.teams.length} week={power.week} />
      <ul class="otl-yours-facts">
        <li>
          <strong class="otl-fig-num">{allPlayRecord(team)}</strong> vs all
        </li>
        <li>
          <strong class="otl-fig-num">{team.averagePoints.toFixed(1)}</strong> points a game
        </li>
        <li>
          <strong class="otl-fig-num">{power.leagueAveragePoints.toFixed(1)}</strong> league average
        </li>
      </ul>
    </div>
  );
}

const CHART_W = 240;
const CHART_H = 84;

/** Your place after each week, first place at the top; nothing for a single week. */
export function PlaceChart(props: {
  readonly history: readonly number[];
  readonly teams: number;
  readonly week: number;
}): JSX.Element | null {
  const { history, teams, week } = props;
  if (history.length < 2 || teams < 2) return null;
  const x = (i: number): number => 6 + (i / (history.length - 1)) * (CHART_W - 12);
  const y = (rank: number): number => 8 + ((rank - 1) / (teams - 1)) * (CHART_H - 16);
  const at = history.map((rank, i) => ({ x: x(i).toFixed(1), y: y(rank).toFixed(1) }));
  const end = at[at.length - 1] as (typeof at)[number];
  return (
    <figure class="otl-yours-chart">
      <span aria-hidden="true">1st</span>
      <span aria-hidden="true">{ordinal(teams)}</span>
      <svg
        viewBox={`0 0 ${CHART_W} ${CHART_H}`}
        role="img"
        aria-label={`Your place by week: ${history.map(ordinal).join(", ")}`}
      >
        {[1, teams].map((rank) => (
          <line key={rank} x1="0" x2={CHART_W} y1={y(rank)} y2={y(rank)} stroke="var(--ot-line)" />
        ))}
        <polyline
          points={at.map((p) => `${p.x},${p.y}`).join(" ")}
          fill="none"
          stroke="var(--ot-other)"
          stroke-width="2.5"
          stroke-linejoin="round"
        />
        {at.slice(0, -1).map((p) => (
          <circle key={p.x} cx={p.x} cy={p.y} r="3" fill="var(--ot-other)" />
        ))}
        <circle cx={end.x} cy={end.y} r="6" fill="var(--ot-accent-mark)" />
      </svg>
      <figcaption aria-hidden="true">
        <span>Week {week - history.length + 1}</span>
        <span>Week {week}</span>
      </figcaption>
    </figure>
  );
}

function PowerView(props: { readonly power: Power; readonly platform: Platform }): JSX.Element {
  const { power } = props;
  const teams = power.teams.length;
  const said = callouts(power.teams);
  const mine = power.teams.find((t) => t.team === power.myTeam);
  return (
    <section class="ots-card otl-page otl-topcard" aria-labelledby="otl-power-title">
      <h2 id="otl-power-title" data-page-heading>
        Power rankings after week {power.week}
      </h2>
      {mine !== undefined && <YourPlace team={mine} power={power} />}
      <div>
        {/* One head for each column of the list; every row says the same to a screen reader. */}
        <div class="otl-power-heads" aria-hidden="true">
          {[0, 1].map((column) => (
            <p key={column}>
              <span>vs all</span>
              <span>pts a game</span>
            </p>
          ))}
        </div>
        <ol class="otl-teams ots-list2" data-led={mine === undefined ? undefined : ""}>
          {power.teams.map((team) => (
            <PowerRow
              key={team.team}
              team={team}
              name={team.team === power.myTeam ? `${team.name}${YOU}` : team.name}
              teams={teams}
              said={said.has(team.team)}
              big={mine === undefined && team.rank === 1}
            />
          ))}
        </ol>
      </div>
      <More label="How the ranking works">
        <p class="otl-note">
          "Vs all" is your record if you had played every team, every week. Ranked by that record:
          how many of the other teams each team would have beaten each week, with recent weeks
          counting more (a week's weight halves every 6 weeks). Ties go to points per game. On 40
          real Sleeper seasons this predicted the rest of the regular season better than the
          win-loss record did.
          {props.platform === "espn" ? " Not tested on ESPN leagues." : ""} League average:{" "}
          {power.leagueAveragePoints.toFixed(1)} points a game.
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

/** One line a team. `said`: its sentence stands under it; else a tap on the row opens it. */
function PowerRow(props: {
  readonly team: PowerTeamOut;
  readonly name: string;
  readonly teams: number;
  readonly said: boolean;
  /** The leader leads the page itself while nobody is known to be you. */
  readonly big: boolean;
}): JSX.Element {
  const { team, name, teams, said, big } = props;
  const [open, setOpen] = useState(false);
  const move = movementText(team.movement, team.previousRank);
  return (
    <li class="otl-power-row">
      <span class="otl-place">
        <span aria-hidden="true">{team.rank}</span>
        <span class="otl-sr">Rank {team.rank}: </span>
        <span class={`otl-power-move otl-${move.tone}`}>
          {team.movement !== 0 && <span aria-hidden="true">{move.glyph}</span>}
          <span class="otl-sr">{move.words}</span>
        </span>
      </span>{" "}
      <TeamDisc team={team.team} name={name} size={big ? "l" : "m"} />
      {said ? (
        <strong class="otl-team-name">{name}</strong>
      ) : (
        <button
          type="button"
          class="otl-team-name otl-power-open"
          aria-expanded={open}
          onClick={() => setOpen((now) => !now)}
        >
          {name}
          <Icon name="chevron-right" size={14} />
        </button>
      )}{" "}
      <RankLine history={team.history} teams={teams} />{" "}
      <span class="otl-power-all">
        {allPlayRecord(team)}
        <span class="otl-sr"> against everyone</span>
      </span>{" "}
      <span class="otl-fig-num">
        {team.averagePoints.toFixed(1)}
        <span class="otl-sr"> points a game</span>
      </span>
      {(said || open) && <p class="otl-power-blurb">{withoutAverage(team.blurb)}</p>}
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
      username={usernameFor(props.storage, leagueId)}
    />
  );
}

export const POWER_CSS = `${STRENGTHS_CSS}
/* With large text the chart takes a line of its own. */
.otl-yours { display: flex; flex-wrap: wrap; gap: var(--ot-space-3) var(--ot-space-5); align-items: flex-end; padding-bottom: var(--ot-space-4); border-bottom: 1px solid var(--ot-line); }
.ots-card .otl-yours-place { display: flex; flex-direction: column; align-items: flex-start; gap: var(--ot-space-2); margin: 0; }
.otl-yours-who { display: flex; align-items: center; gap: var(--ot-space-2); color: var(--ot-text-2); font-size: var(--ot-text-sm); font-weight: 600; }
.otl-yours-place > strong { font-family: var(--ot-font-head); font-size: min(var(--ot-text-big), 18vw); line-height: .9; font-variant-numeric: tabular-nums; }
.otl-yours-move { font-size: var(--ot-text-sm); font-weight: 700; }
.otl-yours-chart { flex: 1 1 calc(9 * var(--ot-text-xs)); min-width: 0; display: grid; grid-template-columns: auto minmax(0, 1fr); gap: 0 var(--ot-space-2); max-width: 360px; margin: 0; color: var(--ot-muted); font-size: var(--ot-text-xs); line-height: 1.2; }
.otl-yours-chart > span { grid-column: 1; text-align: right; }
.otl-yours-chart > span + span { align-self: end; }
.otl-yours-chart > svg { grid-area: 1 / 2 / 3 / 3; display: block; width: 100%; height: auto; }
.otl-yours-chart > figcaption { grid-column: 2; display: flex; justify-content: space-between; margin-top: var(--ot-space-1); }
.otl-yours-facts { flex: 0 0 100%; display: flex; flex-wrap: wrap; gap: var(--ot-space-2) var(--ot-space-5); margin: 0; padding: 0; list-style: none; color: var(--ot-muted); font-size: var(--ot-text-sm); }
.otl-yours-facts strong { display: block; }
.otl-power-heads { color: var(--ot-muted); font-size: var(--ot-text-xs); }
.otl-power-heads > p { display: flex; justify-content: flex-end; gap: var(--ot-space-3); margin: 0; text-align: right; }
.otl-power-heads span:last-child { min-width: max(64px, 2.6 * var(--ot-text-xl)); }
.otl-power-heads > p + p { display: none; }
.otl-page .otl-power-row { position: relative; display: grid; grid-template-columns: max(32px, 2.3 * var(--ot-text-xs)) auto minmax(0, 1fr) auto 4.5em max(64px, 2.6 * var(--ot-text-xl)); gap: 2px var(--ot-space-3); align-items: center; }
.otl-power-row .otl-place { width: auto; }
.otl-teams:not([data-led]) > .otl-power-row:first-child .otl-place { color: var(--ot-text); font-size: var(--ot-text-title); }
.otl-teams:not([data-led]) > .otl-power-row:first-child .otl-team-name { font-family: var(--ot-font-head); font-size: var(--ot-text-xl); font-weight: 700; line-height: 1.1; }
.otl-power-row .otl-fig-num { text-align: right; }
.otl-power-open { display: flex; align-items: center; gap: var(--ot-space-1); min-height: 44px; padding: 0; border: 0; background: none; color: inherit; font: inherit; font-weight: 650; line-height: 1.25; text-align: left; white-space: normal; cursor: pointer; }
/* The whole row is the button. */
.otl-power-open::after { content: ""; position: absolute; inset: 0; border-radius: var(--ot-radius-sm); }
.otl-power-open:focus-visible { outline: none; }
.otl-power-open:focus-visible::after { outline: 2px solid var(--ot-focus); outline-offset: 2px; }
.otl-power-open > svg { flex: none; color: var(--ot-muted); }
.otl-power-open[aria-expanded="true"] > svg { transform: rotate(90deg); }
.otl-power-move { font-family: var(--ot-font); font-size: var(--ot-text-xs); font-weight: 700; white-space: nowrap; }
.otl-up { color: var(--ot-good); }
.otl-down { color: var(--ot-bad); }
.otl-same { color: var(--ot-muted); }
.otl-power-all { min-width: 3.5em; color: var(--ot-text-2); font-size: var(--ot-text-sm); text-align: right; white-space: nowrap; font-variant-numeric: tabular-nums; }
.ots-card .otl-power-blurb { grid-column: 3 / -1; margin: 0 0 var(--ot-space-1); padding-left: var(--ot-space-3); border-left: 2px solid var(--ot-line-strong); color: var(--ot-text-2); font-size: var(--ot-text-base); line-height: 1.35; overflow-wrap: anywhere; }
.otl-power-line { display: block; }
@media (max-width: 699px) {
  /* Two lines: the record under the name, the chart under the points. */
  .otl-page .otl-power-row { grid-template-columns: max(28px, 2.3 * var(--ot-text-xs)) auto minmax(0, 1fr) auto; column-gap: var(--ot-space-2); min-height: 56px; padding-block: 6px; }
  .otl-power-row > * { grid-row: 1; }
  .otl-power-row > .otl-power-line { grid-area: 2 / 4; width: 60px; height: 18px; justify-self: end; }
  .otl-power-row > .otl-power-all { grid-area: 2 / 3; justify-self: start; }
  .otl-power-row > .otl-power-all::after { content: " vs all"; color: var(--ot-muted); }
  .otl-power-row > :is(.otl-place, .ots-team) { grid-row: 1 / 3; }
  .otl-power-row > .otl-power-blurb { grid-area: 3 / 3 / auto / -1; }
  /* 44 px to a finger, 19 to the row: the record stands on the rest of it. */
  .otl-power-open { min-height: 0; margin-bottom: -26px; padding-bottom: 26px; }
  .otl-power-heads span:first-child { display: none; }
}
/* Large text: the points beside the record, the name over both. */
@container (max-width: 17em) {
  .otl-page .otl-power-row > .otl-team-name { grid-column: 3 / -1; }
  .otl-page .otl-power-row > .otl-fig-num { grid-area: 2 / 4; }
  .otl-power-row > .otl-power-line { display: none; }
  .otl-power-row > .otl-power-all { min-width: 0; text-align: left; white-space: normal; }
}
@media (min-width: 700px) {
  .otl-power-line { width: 160px; height: 32px; }
}
/* Large text on a wider screen: the name takes the chart's room. */
@media (min-width: 700px) { @container (max-width: 24em) { .otl-power-row > .otl-power-line { width: 0; overflow: hidden; } } }
/* A line of words a team: two columns only where they are wide enough to read. */
@media (max-width: 1199px) { .ots-list2.ots-list2:has(> .otl-power-row) { columns: 1; } }
@media ${WIDE_FROM} {
  .otl-yours { display: grid; grid-template-columns: auto minmax(0, 360px) minmax(0, 1fr); column-gap: var(--ot-space-8); align-items: center; }
  .otl-yours-place > strong { font-size: var(--ot-text-giant); }
  .otl-yours-facts { gap: var(--ot-space-3) var(--ot-space-8); }
  .otl-yours-facts strong { font-size: var(--ot-text-title); }
  .otl-power-heads { columns: calc(1px + var(--ot-large)) 2; column-gap: var(--ot-space-8); }
  .otl-power-heads > p + p { display: flex; max-height: calc(999px - var(--ot-large)); overflow: hidden; }
  .otl-power-line { width: 104px; height: 28px; }
}
`;

export const powerTab: LeagueTab = {
  ...MORE.power,
  panel: (props) => <PowerPanel {...props} />,
  css: POWER_CSS,
};
