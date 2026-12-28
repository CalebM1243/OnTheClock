/**
 * Who's left (issue #1465): a guillotine league's whole race on one page. The teams still
 * in by this week's chance to survive, then those that are out, latest first. It reads the
 * two answers This week reads and works nothing out: without a chance, teams go by name.
 */
import type { JSX } from "preact";

import type { Guillotine, LineupOut, LineupSurviveOut } from "../core/api.gen";
import { ProblemRow } from "../site/Problem";
import { TeamTap } from "./TeamTap";
import { chance } from "./lineup-words";
import { Loading } from "./Loading";
import { aimWords, isSettled } from "./guillotine-week";
import { NoLeague, useChosenLeague } from "./Moves";
import { PicturesFrom } from "./pics";
import { useAnswers } from "./ThisWeek";
import type { LeagueTab, TabProps } from "./types";
import { WHO_CSS } from "./who.styles";

interface Team {
  readonly id: number;
  readonly name: string;
  readonly mine: boolean;
  /** This week's chance to survive; `null` when the server sends none. */
  readonly stays: number | null;
  /** The team's score, once the week is decided and there is no chance left to give. */
  readonly points: number | null;
}

/** The teams still in: highest chance first, those without one by name. In a decided week,
 * highest score first. */
export function stillIn(league: Guillotine, lineup: LineupOut | null): readonly Team[] {
  const survive = lineup?.survive ?? null;
  const settled = survive !== null && isSettled(survive);
  return league.teams
    .map((team) => {
      const risk = survive?.teams.find((r) => Number(r.teamId) === team.teamId);
      const stays = risk === undefined || settled ? null : 1 - risk.chanceOut;
      const points = settled ? (risk?.points ?? null) : null;
      return { id: team.teamId, name: team.name, mine: team.mine, stays, points };
    })
    .sort((a, b) => worth(b) - worth(a) || a.name.localeCompare(b.name));
}

const worth = (team: Team): number => team.points ?? team.stays ?? -Infinity;

/** What the numbers beside the teams are. */
function numbersText(survive: LineupSurviveOut): string {
  return isSettled(survive) ? "This week's final scores." : `Chance to ${aimWords(survive)}.`;
}

function You(props: { readonly mine: boolean }): JSX.Element | null {
  return props.mine ? <small class="otl-who-you">you</small> : null;
}

export function WhosLeft(props: {
  readonly league: Guillotine;
  readonly lineup: LineupOut | null;
}): JSX.Element {
  const { league } = props;
  const teams = stillIn(league, props.lineup);
  const survive = props.lineup?.survive ?? null;
  const rated = teams.some((team) => team.stays !== null || team.points !== null);
  // A kept answer from before the server sent this has no list.
  const out = (league as { readonly out?: Guillotine["out"] }).out ?? [];
  return (
    <section class="ots-card otl-who" aria-labelledby="otl-who-title">
      <h2 id="otl-who-title" data-page-heading>
        {teams.length === 1 ? "1 team still in" : `${teams.length} teams still in`}
      </h2>
      {rated && survive !== null && <p class="otl-note">{numbersText(survive)}</p>}
      <ul class="otl-who-list">
        {teams.map((team) => (
          <li key={team.id} class="ot-taps" data-mine={team.mine ? "true" : undefined}>
            <TeamTap team={team.id} name={team.name} mine={team.mine} />
            <span class="otl-who-name">
              {team.name} <You mine={team.mine} />
            </span>
            {team.stays !== null && <strong class="num">{chance(team.stays)}</strong>}
            {team.points !== null && <strong class="num">{team.points.toFixed(1)}</strong>}
          </li>
        ))}
      </ul>
      {out.length > 0 && (
        <>
          <h3 class="otl-group">Out</h3>
          <ul class="otl-who-list" data-out>
            {out.map((team) => (
              <li key={team.teamId} class="ot-taps" data-mine={team.mine ? "true" : undefined}>
                <TeamTap team={team.teamId} name={team.name} mine={team.mine} />
                <span class="otl-who-name">
                  {team.week === null ? "" : `Week ${team.week} · `}
                  {team.name} <You mine={team.mine} />
                </span>
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}

function Loaded(props: TabProps & { readonly leagueId: string }): JSX.Element {
  const { lineup, advice, again } = useAnswers(props, props.leagueId);
  const mine = lineup.loaded?.kind === "ok" ? lineup.loaded.lineup : null;
  const theirs = advice.loaded?.kind === "ok" ? advice.loaded.advice.guillotine : null;
  if (advice.loaded === null || lineup.loaded === null) {
    return <Loading>Reading who&apos;s left…</Loading>;
  }
  if (advice.loaded.kind !== "ok") {
    const message = "message" in advice.loaded ? advice.loaded.message : undefined;
    return <ProblemRow part="Who's left" message={message} onRetry={again} />;
  }
  if (!theirs) return <p class="ots-status">This isn&apos;t a guillotine league.</p>;
  return <WhosLeft league={theirs} lineup={mine} />;
}

function Panel(props: TabProps): JSX.Element {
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
  return <Loaded {...props} leagueId={leagueId} />;
}

export const whosLeftTab: LeagueTab = {
  id: "whos-left",
  label: "Who's left",
  css: WHO_CSS,
  panel: (props) => (
    <PicturesFrom platform={props.platform}>
      <Panel {...props} />
    </PicturesFrom>
  ),
};
