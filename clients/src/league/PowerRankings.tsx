/**
 * Weekly power rankings: every team ordered by how strong it has played (its all-play
 * rate, recent weeks weighted more), with the move since last week, a one-line note
 * built from its numbers, and its rank week by week.
 */
import { ordinal } from "../core/ordinal";
import { Icon } from "../site/Icon";
import { Problem } from "../site/Problem";
import { TeamTap } from "./TeamTap";
import { BeforeWeekOne } from "./BeforeWeekOne";
import { Stale } from "./Stale";
import { chatLeague, ChatCopy } from "./ChatCopy";
import { powerText } from "./chat-text";
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { PowerRankings as Power, PowerTeamOut } from "../core/api.gen";
import { usernameFor, type LeagueFetch, type Platform } from "./load";
import { YOU } from "./names";
import { NoLeague, useChosenLeague } from "./Moves";
import { loadPower, type LoadedPower } from "./power-load";
import type { LeagueTab, TabProps } from "./types";
import { StrengthsCard, useStrengths } from "./Strengths";
import { Loading } from "./Loading";
import { More } from "./More";
import { NeedsKey } from "./NeedsKey";
import { useMoreLines } from "./more-facts";
import { powerLine } from "./more-lines";
import { meta } from "./more-meta";

export interface PowerRankingsProps {
  readonly serverUrl: string;
  readonly fetch: LeagueFetch;
  readonly token: string;
  readonly platform: Platform;
  readonly leagueId: string;
  readonly username?: string | undefined;
  /** The league's name for "Copy for the chat", where this browser knows it. */
  readonly leagueName?: string | null | undefined;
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
      <PowerView power={power} platform={platform} league={props.leagueName ?? null} />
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
          <TeamTap team={team.team} name={team.name} mine size="s" alone />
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

function PowerView(props: {
  readonly power: Power;
  readonly platform: Platform;
  readonly league: string | null;
}): JSX.Element {
  const { power } = props;
  const teams = power.teams.length;
  const said = callouts(power.teams);
  const mine = power.teams.find((t) => t.team === power.myTeam);
  return (
    <section class="ots-card otl-page otl-topcard" aria-labelledby="otl-power-title">
      <h2 id="otl-power-title" class="otl-once" data-page-heading>
        <span class="otl-again">Power rankings </span>after week {power.week}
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
      <ChatCopy
        tab="power"
        league={props.league}
        text={(head) => powerText(head, power.teams, power.week)}
      />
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
      <TeamTap team={team.team} name={name} size={big ? "l" : "m"} alone />
      {said ? (
        <strong class="otl-team-name">{name}</strong>
      ) : (
        <button
          type="button"
          class="otl-team-name otl-power-open ot-cover"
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
      leagueName={chatLeague(props.storage, props.platform, leagueId)}
    />
  );
}

export const powerTab: LeagueTab = {
  ...meta("power"),
  panel: (props) => <PowerPanel {...props} />,
};
