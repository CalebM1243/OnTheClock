/** Lineup regret for your own team: what you left, where that puts you and the weeks it
 * cost you a win (issue #2304). */
import type { JSX } from "preact";

import type { RegretOut, RegretTeamOut } from "../core/api.gen";
import { TeamDisc } from "../site/TeamDisc";
import { plural } from "./plural";
import { seasonGames, type Result } from "./season-games";
import { Figure } from "./TeamRow";

type Label = (team: number) => string;

const SHOWN = 3;

function ordinal(n: number): string {
  const tail = n % 100;
  if (tail >= 11 && tail <= 13) return `${n}th`;
  return `${n}${["th", "st", "nd", "rd"][n % 10] ?? "th"}`;
}

/** "week 5", "weeks 5 and 11", "weeks 2, 5 and 11". */
function weekList(weeks: readonly number[]): string {
  if (weeks.length === 1) return `week ${weeks[0]}`;
  return `weeks ${weeks.slice(0, -1).join(", ")} and ${weeks[weeks.length - 1]}`;
}

/** Where `mine` stands among the teams; the fewest is praise, so it is said as praise. */
export function standingWords(teams: readonly RegretTeamOut[], mine: RegretTeamOut): string {
  const more = teams.filter((t) => t.regret > mine.regret).length;
  const fewer = teams.filter((t) => t.regret < mine.regret).length;
  if (teams.length > 1 && fewer === 0) return `You left the fewest of all ${teams.length} teams.`;
  if (more === 0) return `The most of all ${teams.length} teams.`;
  return `${ordinal(more + 1)} most of ${teams.length}.`;
}

export function costWords(mine: RegretTeamOut): string {
  const weeks = mine.weeks
    .filter((w) => w.lostWin)
    .map((w) => w.week)
    .sort((a, b) => a - b);
  if (weeks.length === 0) return "It never cost you a win.";
  return `Cost you ${plural(weeks.length, "win")}: ${weekList(weeks)}.`;
}

export function YourLead(props: {
  readonly regret: RegretOut;
  readonly mine: RegretTeamOut;
  readonly label: Label;
}): JSX.Element {
  const { regret, mine, label } = props;
  const worst = regret.teams[0];
  return (
    <>
      <div class="otl-half-team">
        <TeamDisc team={mine.team} name={label(mine.team)} size="l" />
        <span class="otl-team-words">
          <span class="otl-kicker">Your bench</span>
          <strong class="otl-team-name">{label(mine.team)}</strong>
        </span>
        <Figure under={`pts in ${plural(regret.weeks, "week")}`}>{mine.regret.toFixed(1)}</Figure>
      </div>
      <p class="otb-lead">
        {standingWords(regret.teams, mine)}
        {regret.opponentsKnown ? ` ${costWords(mine)}` : ""}
      </p>
      {worst !== undefined && worst.regret > mine.regret && (
        <p class="otb-lead">
          Left the most: {label(worst.team)}, {worst.regret.toFixed(1)} pts.
        </p>
      )}
    </>
  );
}

const WORD: Record<Result, string> = { W: "Won", L: "Lost", T: "Tied" };

/** Your three worst weeks, for when none is among the league's costliest. */
export function YourWeeks(props: {
  readonly regret: RegretOut;
  readonly mine: RegretTeamOut;
}): JSX.Element {
  const { regret, mine } = props;
  const results = new Map(
    (seasonGames(regret).get(mine.team) ?? []).map((g) => [g.week, g.result]),
  );
  const worst = [...mine.weeks]
    .filter((w) => w.regret >= 0.05)
    .sort((a, b) => b.regret - a.regret || a.week - b.week)
    .slice(0, SHOWN);
  if (worst.length === 0) return <p>Every lineup of yours was the best one.</p>;
  return (
    <ul class="otb-yours">
      {worst.map((w) => {
        const result = results.get(w.week);
        return (
          <li key={w.week}>
            <strong>Week {w.week}</strong>: {w.actual.toFixed(1)} of a best {w.best.toFixed(1)}.
            {result === undefined ? "" : ` ${WORD[result]}.`}
            {w.lostWin && <span class="otb-cost">Cost a win</span>}
          </li>
        );
      })}
    </ul>
  );
}
