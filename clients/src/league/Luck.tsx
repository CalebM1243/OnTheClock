/**
 * Schedule luck: each team's real record against what its weekly scores earn against
 * every team every week (docs/LUCK.md). Luck is real wins minus expected wins.
 */
import type { JSX } from "preact";

import type { LuckOut, LuckTeamOut } from "../core/api.gen";
import { TeamDisc } from "../site/TeamDisc";
import { ChartBox, LineLegend, niceTicks, tickText } from "./chartkit";
import { DivergingBars } from "./DivergingBars";
import { More } from "./More";
import { Figure, toneOf } from "./TeamRow";
import { teamLabel } from "./names";
import { MEDIAN_NOTE } from "./whatif-standings";

/** Why the Luck tab is empty: no finished head-to-head games, or an extension too old to
 * read the ESPN schedule. */
export const NO_LUCK =
  "No finished games to compare yet. For ESPN, open your league on ESPN with an extension " +
  "from after 16 Dec 2026 once a week has been played.";

/** The same for a Sleeper league, which has no extension to be too old. */
export const NO_LUCK_SLEEPER = "No finished games to compare yet.";

/** The Luck tab's body, from the graded card's `luck` (null: no schedule known). */
export function LuckPanel(props: {
  readonly luck: LuckOut | null | undefined;
  readonly label: (team: number) => string;
  /** Which platform's league this is; without it the ESPN wording is used. */
  readonly platform?: "sleeper" | "espn";
}): JSX.Element {
  const { luck } = props;
  if (luck === null || luck === undefined || luck.teams.length === 0) {
    return <p class="ots-status">{props.platform === "sleeper" ? NO_LUCK_SLEEPER : NO_LUCK}</p>;
  }
  return <LuckView luck={luck} label={props.label} />;
}

type Label = (team: number) => string;

const plain: Label = (team) => teamLabel(undefined, team);

export const STANDINGS_NOTE =
  "Your league's standings don't match its weekly scores, which happens when scoring settings " +
  "change during the season. Records, points and luck here follow the standings. The record against everyone and " +
  "expected wins use the weekly scores as Sleeper shows them now, so there is no week-by-week chart.";

/** "+1.2" / "-0.8" / "0.0": a signed one-decimal number. */
export function signed(value: number): string {
  const rounded = value.toFixed(1);
  return value > 0 && rounded !== "0.0" ? `+${rounded}` : rounded === "-0.0" ? "0.0" : rounded;
}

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

function LuckView(props: { readonly luck: LuckOut; readonly label: Label }): JSX.Element {
  const { luck, label: teamLabel } = props;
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
          <LuckLines luck={luck} label={teamLabel} />
          <p class="otl-note">
            The luckiest and unluckiest teams are highlighted; the others are grey.
          </p>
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
    <li class="otl-half-team">
      <TeamDisc team={team.team} name={name} size="l" />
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

const CH = 280;
const PAD = { left: 48, right: 26, top: 14, bottom: 30 };
const LUCKY = "var(--ot-gain)";
const UNLUCKY = "var(--ot-loss)";

/** Cumulative luck by week: the luckiest and unluckiest teams in colour, the rest grey. */
export function LuckLines(props: { readonly luck: LuckOut; readonly label?: Label }): JSX.Element {
  const { luck } = props;
  const teamLabel = props.label ?? plain;
  const { weeks, teams } = luck;
  const best = teams[0] as LuckTeamOut;
  const worst = teams[teams.length - 1] as LuckTeamOut;
  const others = teams.filter((t) => t !== best && t !== worst);
  const values = teams.flatMap((t) => [0, ...t.byWeek]);
  const top = Math.max(1, ...values);
  const bottom = Math.min(-1, ...values);
  const ticks = niceTicks(bottom, top, 4);
  const lo = Math.min(bottom, ...ticks);
  const hi = Math.max(top, ...ticks);
  const label = `Cumulative luck by week. ${teamLabel(best.team)} ends at ${signed(best.luck)}, ${teamLabel(worst.team)} at ${signed(worst.luck)}.`;
  return (
    <>
      <ChartBox height={CH} label={label}>
        {(width) => {
          const x = (i: number): number =>
            PAD.left +
            (weeks.length <= 1 ? 0.5 : i / (weeks.length - 1)) * (width - PAD.left - PAD.right);
          const y = (v: number): number =>
            PAD.top + ((hi - v) / (hi - lo)) * (CH - PAD.top - PAD.bottom);
          const path = (t: LuckTeamOut): string =>
            t.byWeek
              .map((v, i) => `${i === 0 ? "M" : "L"}${x(i).toFixed(1)} ${y(v).toFixed(1)}`)
              .join(" ");
          const step = Math.max(1, Math.ceil(weeks.length / Math.max(2, Math.floor(width / 64))));
          return (
            <>
              {ticks.map((t) => (
                <g key={t}>
                  <line
                    class={t === 0 ? "otc-zero" : "otc-grid"}
                    x1={PAD.left}
                    x2={width - PAD.right}
                    y1={y(t)}
                    y2={y(t)}
                  />
                  <text class="otc-tick" x={PAD.left - 8} y={y(t) + 4} text-anchor="end">
                    {t > 0 ? `+${tickText(t)}` : tickText(t)}
                  </text>
                </g>
              ))}
              {weeks.map((week, i) =>
                i % step === 0 ? (
                  <text key={week} class="otc-tick" x={x(i)} y={CH - 8} text-anchor="middle">
                    {week}
                  </text>
                ) : null,
              )}
              {others.map((t) => (
                <path key={t.team} class="otl-line-other" d={path(t)} fill="none" />
              ))}
              <path class="otl-line-unlucky" d={path(worst)} fill="none" />
              <path class="otl-line-lucky" d={path(best)} fill="none" />
              <circle
                cx={x(weeks.length - 1)}
                cy={y(worst.byWeek.at(-1) ?? 0)}
                r={4}
                fill={UNLUCKY}
              />
              <circle cx={x(weeks.length - 1)} cy={y(best.byWeek.at(-1) ?? 0)} r={4} fill={LUCKY} />
            </>
          );
        }}
      </ChartBox>
      <LineLegend
        items={[
          { key: "best", colour: LUCKY, name: teamLabel(best.team), value: signed(best.luck) },
          { key: "worst", colour: UNLUCKY, name: teamLabel(worst.team), value: signed(worst.luck) },
        ]}
      />
    </>
  );
}
