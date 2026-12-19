/**
 * Schedule luck: each team's real record against what its weekly scores earn against
 * every team every week (docs/LUCK.md). Luck is real wins minus expected wins.
 */
import type { JSX } from "preact";

import type { LuckOut, LuckTeamOut } from "../core/api.gen";
import { fitName } from "./bar-names";

/** Why the Luck tab is empty: no finished head-to-head games, or an extension too old to
 * read the ESPN schedule. */
export const NO_LUCK =
  "No finished games to compare yet. For ESPN, open your league on ESPN with an extension " +
  "from after 16 Dec 2026 once a week has been played.";

/** The Luck tab's body, from the graded card's `luck` (null: no schedule known). */
export function LuckPanel(props: {
  readonly luck: LuckOut | null | undefined;
  readonly label: (team: number) => string;
}): JSX.Element {
  const { luck } = props;
  if (luck === null || luck === undefined || luck.teams.length === 0) {
    return <p class="ots-status">{NO_LUCK}</p>;
  }
  return <LuckView luck={luck} label={props.label} />;
}

type Label = (team: number) => string;

const plain: Label = (team) => `Team ${team}`;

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
    ? `${real}: ${signed(team.luck)} wins more than its scores earned (${expected} expected)`
    : `${real}: ${signed(team.luck)} wins fewer than its scores earned (${expected} expected)`;
}

function LuckView(props: { readonly luck: LuckOut; readonly label: Label }): JSX.Element {
  const { luck, label: teamLabel } = props;
  const first = luck.teams[0] as LuckTeamOut;
  const last = luck.teams[luck.teams.length - 1] as LuckTeamOut;
  return (
    <>
      <section class="ots-card" aria-labelledby="otl-luck-title">
        <h2 id="otl-luck-title">Who the schedule helped and hurt</h2>
        <div class="otl-luckcards">
          <div class="otl-luckcard otl-lucky">
            <span>Luckiest</span>
            <strong>{teamLabel(first.team)}</strong>
            <small>{luckSentence(first)}</small>
          </div>
          <div class="otl-luckcard otl-unlucky">
            <span>Unluckiest</span>
            <strong>{teamLabel(last.team)}</strong>
            <small>{luckSentence(last)}</small>
          </div>
        </div>
        <LuckBars teams={luck.teams} label={teamLabel} />
        <p class="otl-note">
          Luck is a team's real wins minus the wins its scores earned: each week, a team's score
          against every other team's. Right of the line, the schedule gave it wins its scores didn't
          earn; left, it took losses they shouldn't have been.
        </p>
      </section>
      <section class="ots-card" aria-labelledby="otl-luckweeks-title">
        <h2 id="otl-luckweeks-title">How luck built up, week by week</h2>
        <LuckLines luck={luck} label={teamLabel} />
        <p class="otl-note">
          The luckiest and unluckiest teams are highlighted; the others are grey.
        </p>
      </section>
      <section class="ots-card" aria-labelledby="otl-lucktable-title">
        <h2 id="otl-lucktable-title">Records against every team</h2>
        <table class="otl-table otl-lucktable">
          <thead>
            <tr>
              <th scope="col">Team</th>
              <th scope="col">Record</th>
              <th scope="col">All-play</th>
              <th scope="col">Expected wins</th>
              <th scope="col">Luck</th>
              <th scope="col">Points for</th>
              <th scope="col">Points against</th>
            </tr>
          </thead>
          <tbody>
            {luck.teams.map((team) => (
              <tr key={team.team}>
                <td>{teamLabel(team.team)}</td>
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
        <p class="otl-note">
          All-play is the record if each team played all the others every week. Over{" "}
          {luck.weeks.length} regular-season {luck.weeks.length === 1 ? "week" : "weeks"}.
        </p>
      </section>
    </>
  );
}

const ROW = 30;
/** Team names in the first LABEL px, then room for a value label on each side of the
 * bars, so the longest bar's label never lands on a name. */
export const LABEL = 180;
export const VALUE_ROOM = 44;
const WIDTH = 640;
const HALF = (WIDTH - LABEL - 2 * VALUE_ROOM) / 2;

/** A name short enough for the chart's label column (the table has it whole). */
export function shortName(name: string): string {
  return fitName(name, LABEL - 10);
}

/** Horizontal bars of luck per team, zero in the middle. */
export function LuckBars(props: {
  readonly teams: readonly LuckTeamOut[];
  readonly label?: Label;
}): JSX.Element {
  const { teams } = props;
  const teamLabel = props.label ?? plain;
  const reach = Math.max(0.5, ...teams.map((t) => Math.abs(t.luck)));
  const zero = LABEL + VALUE_ROOM + HALF;
  const scale = HALF / reach;
  const height = teams.length * ROW + 8;
  return (
    <svg
      class="otl-chart"
      viewBox={`0 0 ${WIDTH} ${height}`}
      role="img"
      aria-label={`Luck in wins by team: ${teams
        .map((t) => `${teamLabel(t.team)} ${signed(t.luck)}`)
        .join(", ")}`}
    >
      <line class="otl-axis" x1={zero} x2={zero} y1={0} y2={height} />
      {teams.map((team, i) => {
        const y = i * ROW + 4;
        const width = Math.abs(team.luck) * scale;
        const x = team.luck >= 0 ? zero : zero - width;
        return (
          <g key={team.team}>
            <text class="otl-label" x={LABEL - 8} y={y + 18} text-anchor="end">
              {shortName(teamLabel(team.team))}
            </text>
            <rect
              class={team.luck >= 0 ? "otl-bar-lucky" : "otl-bar-unlucky"}
              x={x}
              y={y + 3}
              width={Math.max(width, 1)}
              height={ROW - 10}
              rx={3}
            />
            <text
              class="otl-value"
              x={team.luck >= 0 ? x + width + 6 : x - 6}
              y={y + 18}
              text-anchor={team.luck >= 0 ? "start" : "end"}
            >
              {signed(team.luck)}
            </text>
          </g>
        );
      })}
    </svg>
  );
}

const CH = 260;
const PAD = { left: 40, right: 16, top: 12, bottom: 28 };

/** Cumulative luck by week: the luckiest and unluckiest teams in colour, the rest grey. */
export function LuckLines(props: { readonly luck: LuckOut; readonly label?: Label }): JSX.Element {
  const { luck } = props;
  const teamLabel = props.label ?? plain;
  const { weeks, teams } = luck;
  const values = teams.flatMap((t) => [0, ...t.byWeek]);
  const top = Math.max(1, ...values);
  const bottom = Math.min(-1, ...values);
  const x = (i: number): number =>
    PAD.left + (weeks.length <= 1 ? 0.5 : i / (weeks.length - 1)) * (WIDTH - PAD.left - PAD.right);
  const y = (v: number): number =>
    PAD.top + ((top - v) / (top - bottom)) * (CH - PAD.top - PAD.bottom);
  const path = (t: LuckTeamOut): string =>
    t.byWeek.map((v, i) => `${i === 0 ? "M" : "L"}${x(i).toFixed(1)} ${y(v).toFixed(1)}`).join(" ");
  const best = teams[0] as LuckTeamOut;
  const worst = teams[teams.length - 1] as LuckTeamOut;
  const others = teams.filter((t) => t !== best && t !== worst);
  return (
    <svg
      class="otl-chart"
      viewBox={`0 0 ${WIDTH} ${CH}`}
      role="img"
      aria-label={`Cumulative luck by week. ${teamLabel(best.team)} ends at ${signed(best.luck)}, ${teamLabel(worst.team)} at ${signed(worst.luck)}.`}
    >
      <line class="otl-axis" x1={PAD.left} x2={WIDTH - PAD.right} y1={y(0)} y2={y(0)} />
      <text class="otl-label" x={PAD.left - 6} y={y(top) + 4} text-anchor="end">
        {signed(top)}
      </text>
      <text class="otl-label" x={PAD.left - 6} y={y(bottom) + 4} text-anchor="end">
        {signed(bottom)}
      </text>
      {weeks.map((week, i) =>
        weeks.length <= 8 || i % 2 === 0 ? (
          <text key={week} class="otl-label" x={x(i)} y={CH - 8} text-anchor="middle">
            {week}
          </text>
        ) : null,
      )}
      {others.map((t) => (
        <path key={t.team} class="otl-line-other" d={path(t)} fill="none" />
      ))}
      <path class="otl-line-unlucky" d={path(worst)} fill="none" />
      <path class="otl-line-lucky" d={path(best)} fill="none" />
    </svg>
  );
}
