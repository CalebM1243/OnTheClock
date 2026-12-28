/**
 * Schedule luck: each team's real record against what its weekly scores earn against
 * every team every week (docs/LUCK.md). Luck is real wins minus expected wins.
 */
import type { JSX } from "preact";

import type { LuckOut, LuckTeamOut } from "../core/api.gen";
import { ChatCopy } from "./ChatCopy";
import { type ChatFacts, luckText } from "./chat-text";
import { NO_MATCHUPS_START } from "./season-over";
import { Stale } from "./Stale";
import { TeamDisc } from "../site/TeamDisc";
import { TeamTap } from "./TeamTap";
import { DivergingBars } from "./DivergingBars";
import { LuckLines } from "./LuckLines";
import { More } from "./More";
import { Figure, toneOf } from "./TeamRow";
import { signed } from "./signed-wins";
import { teamLabel } from "./names";
import { MEDIAN_NOTE } from "./whatif-standings";

/** Why the Luck tab is empty: no finished head-to-head games, or an extension too old to
 * read the ESPN schedule. */
export const NO_LUCK =
  "No finished games to compare yet. For ESPN, open your league on ESPN with an extension " +
  "from after 16 Dec 2026 once a week has been played.";

/** The same for a Sleeper league: this page waits for week 1 elsewhere, so a league with no
 * luck here has no matchups. */
export const NO_LUCK_SLEEPER = `${NO_MATCHUPS_START}, so the schedule can't help or hurt them.`;

/** The Luck tab's body, from the graded card's `luck` (null: no schedule known). */
export function LuckPanel(props: {
  readonly luck: LuckOut | null | undefined;
  readonly label: (team: number) => string;
  /** Which platform's league this is; without it the ESPN wording is used. */
  readonly platform?: "sleeper" | "espn" | "yahoo";
  /** Your team, where the answer knows it: its line is amber. */
  readonly mine?: number | null | undefined;
  /** For "Copy for the chat"; without it there is no button. */
  readonly chat?: ChatFacts | undefined;
}): JSX.Element {
  const { luck } = props;
  if (luck === null || luck === undefined || luck.teams.length === 0) {
    return <Stale message={props.platform === "sleeper" ? NO_LUCK_SLEEPER : NO_LUCK} />;
  }
  return <LuckView luck={luck} label={props.label} mine={props.mine ?? null} chat={props.chat} />;
}

type Label = (team: number) => string;

const plain: Label = (team) => teamLabel(undefined, team);

export const STANDINGS_NOTE =
  "Your league's standings don't match its weekly scores, which happens when scoring settings " +
  "change during the season. Records, points and luck here follow the standings. The record against everyone and " +
  "expected wins use the weekly scores as Sleeper shows them now, so there is no week-by-week chart.";

export function record(wins: number, losses: number, ties: number): string {
  return ties > 0 ? `${wins}-${losses}-${ties}` : `${wins}-${losses}`;
}

/** One sentence on what a team's luck means, for the headline cards. */
export function luckSentence(team: LuckTeamOut): string {
  const real = record(team.wins, team.losses, team.ties);
  const expected = team.expectedWins.toFixed(1);
  if (Math.abs(team.luck) < 0.05)
    return `${real}, as its scores earned (${expected} expected wins)`;
  return team.luck > 0
    ? `${real}: ${team.luck.toFixed(1)} wins more than its scores earned (${expected} expected)`
    : `${real}: ${(-team.luck).toFixed(1)} wins fewer than its scores earned (${expected} expected)`;
}

function LuckView(props: {
  readonly luck: LuckOut;
  readonly label: Label;
  readonly mine: number | null;
  readonly chat: ChatFacts | undefined;
}): JSX.Element {
  const { luck, label: teamLabel, chat } = props;
  const first = luck.teams[0] as LuckTeamOut;
  const last = luck.teams[luck.teams.length - 1] as LuckTeamOut;
  const differ = luck.standingsDiffer === true;
  return (
    <div class="otl-page" data-cols="">
      <section class="ots-card otl-leadcard otl-wide" aria-labelledby="otl-luck-title">
        <h2 id="otl-luck-title" data-page-heading>
          Who the schedule helped and hurt
        </h2>
        <ul class="otl-halves">
          <LuckHalf kicker="Luckiest" team={first} name={teamLabel(first.team)} />
          <LuckHalf kicker="Unluckiest" team={last} name={teamLabel(last.team)} />
        </ul>
        {chat && (
          <ChatCopy
            tab="luck"
            league={chat.league}
            text={(head) => luckText(head, luck.teams, chat.label, luck.weeks.length)}
          />
        )}
      </section>
      <div class="otl-col">
        <section class="ots-card" aria-labelledby="otl-luckbars-title">
          <h2 id="otl-luckbars-title">Wins above or below what each team earned</h2>
          <LuckBars teams={luck.teams} label={teamLabel} />
          <More label="How luck is counted">
            <LuckNote median={luck.medianGame === true} />
          </More>
          {differ ? <p class="otl-note">{STANDINGS_NOTE}</p> : null}
        </section>
      </div>
      {differ ? null : (
        <section class="ots-card" aria-labelledby="otl-luckweeks-title">
          <h2 id="otl-luckweeks-title">How luck built up, week by week</h2>
          <LuckLines luck={luck} label={teamLabel} mine={props.mine} />
        </section>
      )}
      <LuckTable luck={luck} label={teamLabel} />
    </div>
  );
}

function LuckHalf(props: {
  readonly kicker: string;
  readonly team: LuckTeamOut;
  readonly name: string;
}): JSX.Element {
  const { team, name } = props;
  return (
    <li class="otl-half-team ot-taps">
      <TeamTap team={team.team} name={name} size="l" />
      <span class="otl-team-words">
        <span class="otl-kicker">{props.kicker}</span>
        <strong class="otl-team-name">{name}</strong>
        <span class="otl-team-sub">{luckSentence(team)}</span>
      </span>
      <Figure tone={toneOf(Number(team.luck.toFixed(1)))} under="wins">
        {signed(team.luck)}
      </Figure>
    </li>
  );
}

function LuckTable(props: { readonly luck: LuckOut; readonly label: Label }): JSX.Element {
  const { luck, label: teamLabel } = props;
  return (
    <section class="ots-card otl-wide" aria-labelledby="otl-lucktable-title">
      <h2 id="otl-lucktable-title">Records against every team</h2>
      <div
        class="otc-scroll"
        tabindex={0}
        role="region"
        aria-label="Records table, scrolls sideways"
      >
        <table class="otl-table otl-lucktable">
          <thead>
            <tr>
              <th scope="col">Team</th>
              <th scope="col">Record</th>
              <th scope="col">vs everyone</th>
              <th scope="col">Expected wins</th>
              <th scope="col">Luck</th>
              <th scope="col">Points for</th>
              <th scope="col">Points against</th>
            </tr>
          </thead>
          <tbody>
            {luck.teams.map((team) => (
              <tr key={team.team}>
                <td>
                  <span class="otl-cell-team">
                    <TeamDisc team={team.team} name={teamLabel(team.team)} size="s" />
                    <span>{teamLabel(team.team)}</span>
                  </span>
                </td>
                <td class="num">{record(team.wins, team.losses, team.ties)}</td>
                <td class="num">
                  {record(team.allPlayWins, team.allPlayLosses, team.allPlayTies)}
                </td>
                <td class="num">{team.expectedWins.toFixed(1)}</td>
                <td class="num">{signed(team.luck)}</td>
                <td class="num">{team.pointsFor.toFixed(1)}</td>
                <td class="num">{team.pointsAgainst.toFixed(1)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p class="otl-note">
        "Vs everyone" is the record if each team played all the others every week. Over{" "}
        {luck.weeks.length} regular-season {luck.weeks.length === 1 ? "week" : "weeks"}.
      </p>
    </section>
  );
}

function LuckNote(props: { readonly median: boolean }): JSX.Element {
  return (
    <p class="otl-note">
      Luck is a team's real wins minus the wins its scores earned: each week, a team's score against
      every other team's. Right of the line, the schedule gave it wins its scores didn't earn; left,
      it took losses they shouldn't have been.
      {props.median
        ? ` ${MEDIAN_NOTE} Those results are in both the real and the expected wins.`
        : ""}
    </p>
  );
}

/** Horizontal bars of luck per team, zero in the middle. */
export function LuckBars(props: {
  readonly teams: readonly LuckTeamOut[];
  readonly label?: Label;
}): JSX.Element {
  const teamLabel = props.label ?? plain;
  return (
    <DivergingBars
      summary={`Luck in wins by team: ${props.teams
        .map((t) => `${teamLabel(t.team)} ${signed(t.luck)}`)
        .join(", ")}`}
      rows={props.teams.map((t) => ({
        key: t.team,
        name: teamLabel(t.team),
        value: t.luck,
        text: signed(t.luck),
      }))}
    />
  );
}
