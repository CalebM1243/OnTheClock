/**
 * The matchup at the top of This week (and of Lineup): who you play, what each side is
 * projected to score, and the chance to win as a bar. It shows only what is known: no
 * opponent, no odds (`noOdds`), a guillotine league or a knocked-out team each leave out
 * what they lack, and never print "null" or an empty bar.
 */
import type { ComponentChildren, JSX } from "preact";

import type { LineupLiveOut, LineupOut } from "../core/api.gen";
import { chance } from "./Lineup";

/** The sentence under the bar: the chance now, and once the lineup changes are made. */
/** "under 1%" opens a sentence here, so it starts with a capital. */
const opening = (value: number): string => {
  const words = chance(value);
  return words.charAt(0).toUpperCase() + words.slice(1);
};

/** The two sentences under the bar, and the first number in them (shown bold). */
export function oddsSentence(lineup: LineupOut, changes: number): string | null {
  const once =
    changes === 1
      ? "once you make the lineup change"
      : `once you make the ${changes} lineup changes`;
  const { survive } = lineup;
  if (survive) {
    if (survive.teamsLeft < 2) return null;
    return `${opening(survive.chanceSet)} to survive this week.${
      changes > 0 ? ` ${opening(survive.chanceBest)} ${once}.` : ""
    }`;
  }
  if (lineup.oddsSet === null || lineup.oddsBest === null) return null;
  return `${opening(lineup.oddsSet)} to win this week.${
    changes > 0 ? ` ${opening(lineup.oddsBest)} ${once}.` : ""
  }`;
}

/** Where the first number ends: "58%", "Under 1%". */
const leadLength = (sentence: string): number => sentence.indexOf("%") + 1;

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

function ChanceBar(props: {
  readonly bar: { readonly now: number; readonly best: number } | null;
}): JSX.Element | null {
  const { bar } = props;
  if (bar === null) return null;
  return (
    <div class="otl-chance" aria-hidden="true">
      <span class="otl-chance-now" style={{ width: `${(bar.now * 100).toFixed(1)}%` }} />
      {bar.best > bar.now && (
        <span
          class="otl-chance-gain"
          style={{ width: `${((bar.best - bar.now) * 100).toFixed(1)}%` }}
        />
      )}
    </div>
  );
}

/** The score so far, once games have started and it is known. */
function SoFar(props: { readonly live: LineupLiveOut }): JSX.Element | null {
  const { live } = props;
  if (!live.known) return null;
  return (
    <p class="otl-score">
      So far <strong>{live.points.toFixed(1)}</strong>
      {live.opponentPoints !== null && (
        <>
          {" "}
          to <strong>{live.opponentPoints.toFixed(1)}</strong>
        </>
      )}
    </p>
  );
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
  /** The Lineup tab's heading ("Week 16 lineup") in place of the small "Week 16" line. */
  readonly title?: string;
  /** The score so far is shown elsewhere (the Lineup tab words it with the age of the read). */
  readonly hideScore?: boolean;
  /** What else the odds leave out, said right under them. */
  readonly scope?: string;
  /** More lines that belong to the matchup: a gap in their lineup, a note about no odds. */
  readonly children?: ComponentChildren;
  /** Small, at the right end of the heading: costs no height. */
  readonly aside?: ComponentChildren;
}): JSX.Element {
  const { lineup, changes } = props;
  const out = lineup.best.length === 0;
  const bar = barChances(lineup);
  const sentence = oddsSentence(lineup, changes);
  const live = lineup.live;
  const showPoints = !out && lineup.startersKnown;
  return (
    <section
      class="ots-card otl-match"
      {...(props.title === undefined
        ? { "aria-label": `Week ${lineup.week} matchup` }
        : { "aria-labelledby": "otl-lineup-title" })}
    >
      {props.title === undefined ? (
        <p class="otl-match-week">Week {lineup.week}</p>
      ) : (
        <div class="otl-match-head">
          <h2 id="otl-lineup-title">{props.title}</h2>
          {props.aside}
        </div>
      )}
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
      <ChanceBar bar={bar} />
      {sentence !== null && (
        <p class="otl-odds-line">
          <strong>{sentence.slice(0, leadLength(sentence))}</strong>
          {sentence.slice(leadLength(sentence))}
        </p>
      )}
      {props.hideScore !== true && live !== undefined && <SoFar live={live} />}
      {props.scope !== undefined && props.scope !== "" && <p class="otl-note">{props.scope}</p>}
      {props.children}
    </section>
  );
}
