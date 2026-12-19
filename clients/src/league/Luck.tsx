/**
 * Schedule luck: each team's real record against what its weekly scores earn against
 * every team every week (docs/LUCK.md). Luck is real wins minus expected wins.
 */
import type { JSX } from "preact";

import type { LuckOut, LuckTeamOut } from "../core/api.gen";
import {
  ChartBox,
  ChartHead,
  type Readout,
  LineLegend,
  niceTicks,
  tickText,
  Note,
} from "./chartkit";
import { DivergingBars } from "./DivergingBars";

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

/** The finding the bar chart shows, in one sentence. */
export function luckHeadline(first: LuckTeamOut, last: LuckTeamOut, label: Label): string {
  if (first.luck < 0.05 && last.luck > -0.05) return "Nobody's schedule changed the standings";
  return `${label(first.team)} got the best breaks (${signed(first.luck)} wins); ${label(last.team)} the worst (${signed(last.luck)})`;
}

function LuckView(props: { readonly luck: LuckOut; readonly label: Label }): JSX.Element {
  const { luck, label: teamLabel } = props;
  const first = luck.teams[0] as LuckTeamOut;
  const last = luck.teams[luck.teams.length - 1] as LuckTeamOut;
  return (
    <>
      <section class="ots-card" aria-labelledby="otl-luck-title">
        <ChartHead
          id="otl-luck-title"
          kicker="Schedule luck"
          headline={luckHeadline(first, last, teamLabel)}
          sub="Wins gained or lost to the schedule, against what each team's scores earned."
        />
        <LuckBars teams={luck.teams} label={teamLabel} />
        <Note>
          Luck is a team's real wins minus the wins its scores earned: each week, a team's score
          against every other team's. Right of the line, the schedule gave it wins its scores didn't
          earn; left, it took losses they shouldn't have been.
        </Note>
      </section>
      <section class="ots-card" aria-labelledby="otl-luckweeks-title">
        <ChartHead
          id="otl-luckweeks-title"
          kicker="Week by week"
          headline={`${teamLabel(first.team)} pulled ahead; ${teamLabel(last.team)} fell behind`}
          sub="Running total of luck in wins. The other teams are grey."
        />
        <LuckLines luck={luck} label={teamLabel} />
      </section>
      <section class="ots-card" aria-labelledby="otl-lucktable-title">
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
        </div>
        <p class="otl-note">
          All-play is the record if each team played all the others every week. Over{" "}
          {luck.weeks.length} regular-season {luck.weeks.length === 1 ? "week" : "weeks"}.
        </p>
      </section>
    </>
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
      tone="luck"
      summary={`Luck in wins by team: ${props.teams
        .map((t) => `${teamLabel(t.team)} ${signed(t.luck)}`)
        .join(", ")}`}
      rows={props.teams.map((t) => ({
        key: t.team,
        name: teamLabel(t.team),
        value: t.luck,
        text: signed(t.luck),
        detail: [
          { label: "Record", value: record(t.wins, t.losses, t.ties) },
          { label: "Expected wins", value: t.expectedWins.toFixed(1) },
          { label: "All-play", value: record(t.allPlayWins, t.allPlayLosses, t.allPlayTies) },
          { label: "Luck", value: `${signed(t.luck)} wins` },
          {
            label: "Points for / against",
            value: `${t.pointsFor.toFixed(1)} / ${t.pointsAgainst.toFixed(1)}`,
          },
        ],
      }))}
    />
  );
}

function luckReadout(px: number, width: number, luck: LuckOut, name: Label): Readout | null {
  const { weeks, teams } = luck;
  const best = teams[0] as LuckTeamOut;
  const worst = teams[teams.length - 1] as LuckTeamOut;
  const span = width - PAD.left - PAD.right;
  const i = Math.round(((px - PAD.left) / span) * Math.max(weeks.length - 1, 1));
  if (i < 0 || i >= weeks.length) return null;
  const at = (t: LuckTeamOut): string => signed(t.byWeek[i] ?? 0);
  return {
    x: PAD.left + (weeks.length <= 1 ? 0.5 : i / (weeks.length - 1)) * span,
    title: `Week ${weeks[i]}`,
    rows: [
      { colour: LUCKY, name: name(best.team), value: at(best) },
      { colour: UNLUCKY, name: name(worst.team), value: at(worst) },
    ],
  };
}

const CH = 280;
const PAD = { left: 48, right: 26, top: 14, bottom: 30 };
const LUCKY = "#ffb224";
const UNLUCKY = "#4d8ff0";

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
      <ChartBox
        height={CH}
        label={label}
        readout={(px, width) => luckReadout(px, width, luck, teamLabel)}
      >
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
