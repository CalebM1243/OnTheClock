/**
 * How luck built up: a line for each team, week by week. The luckiest, the unluckiest, yours
 * and the one you tap are drawn strong, with their letters at the end; the rest are faint.
 */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import type { LuckOut, LuckTeamOut } from "../core/api.gen";
import { TeamDisc, teamLetters } from "../site/TeamDisc";
import { ScrubFrame, ScrubLine, weekX, type ScrubRow } from "./chart-scrub";
import { ChartBox, LineLegend, mainLines, niceTicks, spreadLabels, tickText } from "./chartkit";
import { teamLabel as plainLabel } from "./names";
import { signed } from "./signed-wins";

type Label = (team: number) => string;
type Kind = "mine" | "picked" | "lucky" | "unlucky";

const HEIGHT = 280;
const PAD = { left: 48, right: 36, top: 14, bottom: 30 };
const COLOURS: Readonly<Record<Kind, string>> = {
  mine: "var(--ot-accent-mark)",
  picked: "var(--ot-series-2)",
  lucky: "var(--ot-gain)",
  unlucky: "var(--ot-loss)",
};

export interface Named {
  readonly team: LuckTeamOut;
  readonly kind: Kind;
}

/** The lines drawn strong, luckiest first (at most four). Yours keeps its own color even when
 * it is the luckiest, and so does the one picked. */
export function strongLines(
  teams: readonly LuckTeamOut[],
  mine: number | null,
  picked: number | null,
): readonly Named[] {
  const ranked = teams.map((t) => t.team);
  const main = mainLines(ranked, mine, picked);
  return teams
    .filter((t) => main.has(t.team))
    .map((team) => ({
      team,
      kind:
        team.team === mine
          ? "mine"
          : team.team === picked
            ? "picked"
            : team.team === ranked[0]
              ? "lucky"
              : "unlucky",
    }));
}

/** The chart's scale: round values around zero that hold every line. */
function scaleOf(teams: readonly LuckTeamOut[]): {
  readonly ticks: readonly number[];
  readonly y: (value: number) => number;
} {
  const values = teams.flatMap((t) => t.byWeek);
  const top = Math.max(1, ...values);
  const bottom = Math.min(-1, ...values);
  const ticks = niceTicks(bottom, top, 4);
  const lo = Math.min(bottom, ...ticks);
  const hi = Math.max(top, ...ticks);
  return {
    ticks,
    y: (value) => PAD.top + ((hi - value) / (hi - lo)) * (HEIGHT - PAD.top - PAD.bottom),
  };
}

function Lines(props: {
  readonly luck: LuckOut;
  readonly strong: readonly Named[];
  readonly label: Label;
  readonly width: number;
}): JSX.Element {
  const { strong, width } = props;
  const { weeks, teams } = props.luck;
  const { ticks, y } = scaleOf(teams);
  const span = width - PAD.left - PAD.right;
  const x = (i: number): number =>
    PAD.left + (weeks.length <= 1 ? 0.5 : i / (weeks.length - 1)) * span;
  const path = (t: LuckTeamOut): string =>
    t.byWeek.map((v, i) => `${i === 0 ? "M" : "L"}${x(i).toFixed(1)} ${y(v).toFixed(1)}`).join(" ");
  const step = Math.max(1, Math.ceil(weeks.length / Math.max(2, Math.floor(width / 64))));
  const end = (t: LuckTeamOut): number => y(t.byWeek.at(-1) ?? 0);
  const labels = spreadLabels(
    strong.map(({ team }) => ({ team: team.team, y: end(team) })),
    13,
    HEIGHT - PAD.bottom,
  );
  const drawn = new Set(strong.map(({ team }) => team.team));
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
          <text key={week} class="otc-tick" x={x(i)} y={HEIGHT - 8} text-anchor="middle">
            {week}
          </text>
        ) : null,
      )}
      {teams
        .filter((t) => !drawn.has(t.team))
        .map((t) => (
          <path key={t.team} class="otl-line-other" d={path(t)} fill="none" />
        ))}
      {strong.map(({ team, kind }) => (
        <g key={team.team} class={`otl-luckline otl-luck-${kind}`}>
          <path d={path(team)} fill="none" />
          <circle cx={x(weeks.length - 1)} cy={end(team)} r={4} />
          <text x={width - PAD.right + 10} y={(labels.get(team.team) ?? end(team)) + 4}>
            {teamLetters(props.label(team.team))}
          </text>
        </g>
      ))}
    </>
  );
}

/** What the card says for one week: each strong line's luck by then. */
export function weekRows(strong: readonly Named[], label: Label, at: number): readonly ScrubRow[] {
  return strong.flatMap(({ team, kind }) => {
    const value = team.byWeek[at];
    if (value === undefined) return [];
    const plain = kind === "mine" || kind === "picked" ? kind : "other";
    const name = kind === "mine" ? "You" : label(team.team);
    return [{ team: team.team, name, value: signed(value), kind: plain }];
  });
}

/** The line at the marked week, with a dot in its own color on each strong line. */
function WeekMarks(props: {
  readonly luck: LuckOut;
  readonly strong: readonly Named[];
  readonly at: number;
  readonly width: number;
}): JSX.Element {
  const { luck, strong, at, width } = props;
  const { y } = scaleOf(luck.teams);
  const dots = strong.flatMap(({ team, kind }) => {
    const value = team.byWeek[at];
    if (value === undefined) return [];
    return [{ team: team.team, y: y(value), kind: "other" as const, colour: COLOURS[kind] }];
  });
  return (
    <ScrubLine
      x={weekX(at, luck.weeks.length, width, PAD)}
      top={PAD.top}
      bottom={HEIGHT - PAD.bottom}
      dots={dots}
    />
  );
}

/** The chart, the strong lines by name, and every team to tap. `teams` come luckiest first. */
export function LuckLines(props: {
  readonly luck: LuckOut;
  readonly label?: Label;
  readonly mine?: number | null;
}): JSX.Element {
  const { luck, mine = null } = props;
  const label = props.label ?? ((team: number) => plainLabel(undefined, team));
  const [picked, setPicked] = useState<number | null>(null);
  const best = luck.teams[0] as LuckTeamOut;
  const worst = luck.teams[luck.teams.length - 1] as LuckTeamOut;
  const strong = strongLines(luck.teams, mine, picked);
  const summary = `Cumulative luck by week. ${label(best.team)} ends at ${signed(best.luck)}, ${label(worst.team)} at ${signed(worst.luck)}.`;
  return (
    <>
      <ScrubFrame
        count={luck.weeks.length}
        sides={PAD}
        title={(at) => `Wins from luck after week ${luck.weeks[at] ?? ""}`}
        rows={(at) => weekRows(strong, label, at)}
      >
        {(at) => (
          <ChartBox height={HEIGHT} label={summary}>
            {(width) => (
              <>
                <Lines luck={luck} strong={strong} label={label} width={width} />
                {at !== null && <WeekMarks luck={luck} strong={strong} at={at} width={width} />}
              </>
            )}
          </ChartBox>
        )}
      </ScrubFrame>
      <LineLegend
        items={strong.map(({ team, kind }) => ({
          key: team.team,
          colour: COLOURS[kind],
          name: label(team.team),
          value: signed(team.luck),
        }))}
      />
      <p class="otl-note">
        The luckiest and unluckiest teams are named. Tap a team to see its line.
      </p>
      <div class="otl-luckpick" role="group" aria-label="Highlight a team">
        {luck.teams.map(({ team }) => (
          <button
            key={team}
            type="button"
            aria-pressed={picked === team}
            aria-label={label(team)}
            title={label(team)}
            onClick={() => setPicked(picked === team ? null : team)}
          >
            <TeamDisc team={team} name={label(team)} mine={team === mine} size="s" />
          </button>
        ))}
      </div>
    </>
  );
}
