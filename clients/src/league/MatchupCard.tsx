/**
 * The matchup at the top of This week (and of Lineup): who you play, what each side is
 * projected to score, and the chance to win as a bar. It shows only what is known: no
 * opponent, no odds (`noOdds`), a guillotine league or a knocked-out team each leave out
 * what they lack, and never print "null" or an empty bar.
 */
import type { JSX } from "preact";

import type { LineupOut } from "../core/api.gen";
import { chance } from "./Lineup";

/** The sentence under the bar: the chance now, and once the lineup changes are made. */
export function oddsSentence(lineup: LineupOut, changes: number): string | null {
  const once =
    changes === 1
      ? "once you make the lineup change"
      : `once you make the ${changes} lineup changes`;
  const { survive } = lineup;
  if (survive) {
    if (survive.teamsLeft < 2) return null;
    return `${chance(survive.chanceSet)} to survive this week.${
      changes > 0 ? ` ${chance(survive.chanceBest)} ${once}.` : ""
    }`;
  }
  if (lineup.oddsSet === null || lineup.oddsBest === null) return null;
  return `${chance(lineup.oddsSet)} to win this week.${
    changes > 0 ? ` ${chance(lineup.oddsBest)} ${once}.` : ""
  }`;
}

/** The two chances the bar draws: now, and with the changes made (never lower than now). */
export function barChances(lineup: LineupOut): { now: number; best: number } | null {
  const { survive } = lineup;
  const [now, best] = survive
    ? survive.teamsLeft < 2
      ? [null, null]
      : [survive.chanceSet, survive.chanceBest]
    : [lineup.oddsSet, lineup.oddsBest];
  if (now === null || best === null) return null;
  const clamp = (v: number): number => Math.min(1, Math.max(0, v));
  return { now: clamp(now), best: Math.max(clamp(now), clamp(best)) };
}

function Side(props: {
  readonly name: string;
  readonly points: number | null;
  readonly you?: boolean;
}): JSX.Element {
  return (
    <div class="otl-mside" data-you={props.you === true}>
      <span class="otl-mside-name">{props.name}</span>
      {props.points !== null && <span class="otl-mside-pts">{props.points.toFixed(1)}</span>}
    </div>
  );
}

export function MatchupCard(props: {
  readonly lineup: LineupOut;
  readonly changes: number;
}): JSX.Element {
  const { lineup, changes } = props;
  const out = lineup.best.length === 0;
  const bar = barChances(lineup);
  const sentence = oddsSentence(lineup, changes);
  const live = lineup.live;
  const showPoints = !out && lineup.startersKnown;
  return (
    <section class="ots-card otl-match" aria-label={`Week ${lineup.week} matchup`}>
      <p class="otl-match-week">Week {lineup.week}</p>
      <div class="otl-msides">
        <Side name={lineup.team} points={showPoints ? lineup.pointsSet : null} you />
        {lineup.opponent !== null && (
          <>
            <span class="otl-vs" aria-hidden="true">
              vs
            </span>
            <Side name={lineup.opponent} points={showPoints ? lineup.opponentPoints : null} />
          </>
        )}
      </div>
      {bar !== null && (
        <div class="otl-chance" aria-hidden="true">
          <span class="otl-chance-now" style={{ width: `${(bar.now * 100).toFixed(1)}%` }} />
          {bar.best > bar.now && (
            <span
              class="otl-chance-gain"
              style={{ width: `${((bar.best - bar.now) * 100).toFixed(1)}%` }}
            />
          )}
        </div>
      )}
      {sentence !== null && (
        <p class="otl-odds-line">
          <strong>{sentence.slice(0, sentence.indexOf(" "))}</strong>
          {sentence.slice(sentence.indexOf(" "))}
        </p>
      )}
      {live?.known === true && (
        <p class="otl-score">
          So far <strong>{live.points.toFixed(1)}</strong>
          {live.opponentPoints !== null && (
            <>
              {" "}
              to <strong>{live.opponentPoints.toFixed(1)}</strong>
            </>
          )}
        </p>
      )}
    </section>
  );
}
