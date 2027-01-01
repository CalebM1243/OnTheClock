/**
 * What a matchup says in words: where the week stands, who is ahead, the chance to win, who
 * is left to play and the result. For the card at the top of This week (MatchupCard.tsx) and
 * for search, which answers "who do I play" with the same sentences.
 */
import type { LineupLiveOut, LineupNameOut, LineupOut } from "../core/api.gen";
import { shortName } from "../core/short-name";
import { aimWords, isSettled } from "./guillotine-week";
import { chance } from "./lineup-words";
import { dayAndTime } from "./move-row";
import { roundResult } from "./playoff-week";

/** The sentence under the bar: the chance now, and once the lineup changes are made. */
/** "under 1%" opens a sentence here, so it starts with a capital. */
const opening = (value: number): string => {
  const words = chance(value);
  return words.charAt(0).toUpperCase() + words.slice(1);
};

/** The chance with the lineup changes made, in words; `null` when there is nothing to make
 * or the words would be the ones already said (issue #1530). */
export function changedChance(lineup: LineupOut, changes: number): string | null {
  const { survive } = lineup;
  const set = survive ? survive.chanceSet : lineup.oddsSet;
  const best = survive ? survive.chanceBest : lineup.oddsBest;
  if (changes === 0 || set === null || best === null) return null;
  return chance(best) === chance(set) ? null : opening(best);
}

/** The two sentences under the bar, and the first number in them (shown bold). `pickup`: a
 * spot nobody on the bench fits has a pickup listed, which the second chance leaves out. */
export function oddsSentence(lineup: LineupOut, changes: number, pickup = false): string | null {
  const once =
    changes === 1
      ? "once you make the lineup change"
      : `once you make the ${changes} lineup changes`;
  const changed = changedChance(lineup, changes);
  const more = changed === null ? "" : ` ${changed} ${once}${pickup ? ", before any pickup" : ""}.`;
  const { survive } = lineup;
  if (survive) {
    if (survive.teamsLeft < 2 || isSettled(survive)) return null;
    return `${opening(survive.chanceSet)} to ${aimWords(survive)}.${more}`;
  }
  if (lineup.oddsSet === null || lineup.oddsBest === null) return null;
  return `${opening(lineup.oddsSet)} to win this week.${more}`;
}

/** Where the first number ends: "58%", "Under 1%". */

/** The two chances the bar draws: now, and with the changes made (never lower than now). */
export function barChances(lineup: LineupOut): { now: number; best: number } | null {
  const { survive } = lineup;
  const [now, best] = survive
    ? survive.teamsLeft < 2 || isSettled(survive)
      ? [null, null]
      : [survive.chanceSet, survive.chanceBest]
    : [lineup.oddsSet, lineup.oddsBest];
  if (now === null || best === null) return null;
  const clamp = (v: number): number => Math.min(1, Math.max(0, v));
  return { now: clamp(now), best: Math.max(clamp(now), clamp(best)) };
}

/** Whether either side can still replace a starter who was ruled out, though nobody set is
 * left to play. Yours: his game is still to come (the server drops him from `holes` at his
 * kickoff). Theirs: a bench player who hasn't started fits (`oddsIfTheyFix`). */
export const canStillFill = (lineup: LineupOut): boolean =>
  lineup.oddsIfTheyFix !== null ||
  lineup.holes.some((hole) => typeof hole.player?.kickoff === "string");

/** Where the week stands: "before" (nothing scored, or not known), "live" (games under way),
 * "read" (scores as of an older ESPN read) or "final" (nobody on either side left to play, or to
 * replace). */
export type Stage = "before" | "live" | "read" | "final";

export function stageOf(lineup: LineupOut): Stage {
  const { live, survive } = lineup;
  if (survive && isSettled(survive)) return "final";
  if (live === undefined || live === null || !live.known) return "before";
  if (live.unscored || live.ended) return "read";
  if (lineup.opponent === null || live.left !== 0 || live.opponentLeft !== 0) return "live";
  if (canStillFill(lineup)) return "live";
  // A matchup that has an opponent but no odds lasts two weeks, and these are one week's
  // scores: nobody has won yet.
  return lineup.noOdds === null ? "final" : "read";
}

/** The chance shown counts their empty spot as staying empty, so say what filling it does.
 * The server works that out with your own changes made, so it is set beside the chance with
 * them, and says so (issue #1625); "" when nobody has a gap, or filling it changes no word. */
export function gapLine(lineup: LineupOut, changes: number): string {
  const { survive } = lineup;
  if (survive && (survive.teamsLeft < 2 || isSettled(survive))) return "";
  const best = survive ? survive.chanceBest : lineup.oddsBest;
  const filled = survive ? survive.chanceIfTheyFix : lineup.oddsIfTheyFix;
  if (best === null || filled === null || chance(filled) === chance(best)) return "";
  if (changes > 0) {
    return `${opening(filled)} if ${survive ? "every lineup is" : "both lineups are"} fixed.`;
  }
  return `${opening(filled)} if ${survive ? "rivals fill their gaps" : "they fill their gap"}.`;
}

/** "You won by 5.8." once nobody is left to play; null before, or without their score. */
export function resultText(lineup: LineupOut): string | null {
  const { live } = lineup;
  if (stageOf(lineup) !== "final" || !live || live.opponentPoints === null) return null;
  const margin = live.points - live.opponentPoints;
  if (Math.abs(margin) < 0.005) return "You tied.";
  // Two digits when one would read "by 0.0".
  const by = Math.abs(margin).toFixed(Math.abs(margin) < 0.05 ? 2 : 1);
  return `You ${margin > 0 ? "won" : "lost"} by ${by}.`;
}

/** With more than this to play on a side, the line counts them instead of naming them. */
const NAMED = 3;

/** "J. Williams, J. Bates", or `null` when there are too many or they aren't all named. */
function named(side: readonly LineupNameOut[] | undefined, count: number): string | null {
  if (count > NAMED || side?.length !== count) return null;
  // A name stays on one line: "J." alone at the end of one reads as a slip.
  return side
    .map(({ name, position }) => shortName(name, position).replaceAll(" ", "\u00a0"))
    .join(", ");
}

/** A sentence's full stop, which "Jr." brings with it. */
const stopped = (words: string): string => (words.endsWith(".") ? words : `${words}.`);

/** {@link leftLine} by name, for the last few of both sides; `null` where counts say it. */
function namesLine(live: LineupLiveOut): string | null {
  const theirCount = live.opponentLeft;
  const yours = named(live.leftNames, live.left);
  const theirs = theirCount === null ? "" : named(live.opponentLeftNames, theirCount);
  if (yours === null || theirs === null) return null;
  if (theirCount === null) return stopped(`Still to play: ${yours}`);
  if (theirCount === 0) return stopped(`They are done. Still to play: ${yours}`);
  if (live.left > 0) return `${stopped(`Still to play: ${yours}`)} ${stopped(`Theirs: ${theirs}`)}`;
  return `You are done. ${stopped(`Theirs still to play: ${theirs}`)}`;
}

/** How much football each side still has, from the real game clocks: "Minutes left: 142
 * yours, 300 theirs." Four players in the fourth quarter are not four who haven't kicked
 * off, and the count alone can't say so. `null` when the server sent no minutes (a clock
 * it couldn't read, an ESPN league), or nobody has any. */
export function minutesLine(live: LineupLiveOut): string | null {
  const mine = live.minutesLeft ?? 0;
  const theirs = live.opponentMinutesLeft ?? 0;
  if (live.minutesLeft === undefined && live.left > 0) return null;
  if (live.opponentMinutesLeft === undefined && Boolean(live.opponentLeft)) return null;
  if (mine > 0 && theirs > 0) return `Minutes left: ${mine} yours, ${theirs} theirs.`;
  const only = Math.max(mine, theirs);
  return only > 0 ? `${only} ${only === 1 ? "minute" : "minutes"} left.` : null;
}

/** The counts where the names don't say it. With both sides still playing the minutes
 * stand beside each count, "4 of yours (142 min) and 5 of theirs (300 min) left."; `end`
 * is the minutes as their own sentence for every other line. */
function countLine(lineup: LineupOut, live: LineupLiveOut, end: string): string {
  const yours = `${live.left} of yours`;
  if (live.opponentLeft === null) return `${yours} left.${end}`;
  if (live.opponentLeft === 0) return `They are done. ${yours} left.${end}`;
  if (live.left === 0 && lineup.best.every(({ player }) => player === null))
    return `Nobody is in your lineup. ${live.opponentLeft} of theirs left.${end}`;
  if (live.left === 0) return `You are done. ${live.opponentLeft} of theirs left.${end}`;
  const { minutesLeft: mine, opponentMinutesLeft: theirs } = live;
  return mine && theirs
    ? `${yours} (${mine} min) and ${live.opponentLeft} of theirs (${theirs} min) left.`
    : `${yours} and ${live.opponentLeft} of theirs left.`;
}

/** What a game that hasn't begun has to play. */
const GAME_MINUTES = 60;

/** One line on a phone, and beside how the chance has moved: the men, "9 of yours, 8 of
 * theirs left", and the minutes once somebody's game is on, when the men alone no longer say
 * it: "3 of yours (97 min), 4 of theirs (180 min) left". `null` where only the long line
 * will do. */
function briefLine(live: LineupLiveOut): string | null {
  const { left, opponentLeft } = live;
  if (namesLine(live) !== null || !opponentLeft || left === 0) return null;
  const { minutesLeft: mine, opponentMinutesLeft: theirs } = live;
  const begun = mine && theirs && mine + theirs < (left + opponentLeft) * GAME_MINUTES;
  return begun
    ? `${left} of yours (${mine} min), ${opponentLeft} of theirs (${theirs} min) left`
    : `${left} of yours, ${opponentLeft} of theirs left`;
}

/** Who still has some of his game to play: their names once few are left, else "8 of yours and
 * 8 of theirs left", with the minutes of play that is; "" when nobody has, or before games
 * start. `short`: beside how the chance has moved. `phone`: a narrow page, where the line
 * shares its row with a link. */
export function leftLine(lineup: LineupOut, short = false, phone = false): string {
  const { live } = lineup;
  if (!live || (live.left === 0 && !live.opponentLeft)) return "";
  const brief = short || phone ? briefLine(live) : null;
  if (brief !== null) return brief;
  const minutes = minutesLine(live);
  const end = minutes === null ? "" : ` ${minutes}`;
  const names = namesLine(live);
  return names === null ? countLine(lineup, live, end) : `${names}${end}`;
}

/** Who is ahead while games are on: "You lead by 1.8". `null` without both scores, or before
 * anybody has one. */
export function leadOf(lineup: LineupOut): { words: string; ahead: boolean | null } | null {
  const { live, opponent } = lineup;
  if (stageOf(lineup) !== "live" || opponent === null || !live) return null;
  const theirs = live.opponentPoints;
  if (theirs === null || (live.points === 0 && theirs === 0)) return null;
  // Between the scores as shown: 60.04 and 59.96 both read 60.0.
  const shown = (points: number): number => Number(points.toFixed(1));
  const by = shown(live.points) - shown(theirs);
  if (Math.abs(by) < 0.05) return { words: "Tied", ahead: null };
  return by > 0
    ? { words: `You lead by ${by.toFixed(1)}`, ahead: true }
    : { words: `Behind by ${(-by).toFixed(1)}`, ahead: false };
}

/** The result with what it means in the playoffs. The title and second place lead it, the
 * way on ("You're through to the final.") follows. */
export function withRound(lineup: LineupOut, result: string): string {
  const won = result.startsWith("You won");
  const round = result === "You tied." ? null : roundResult(lineup, won);
  if (round === null) return result;
  return lineup.playoffs?.round === "final"
    ? `${round} ${result.replace(/^You w/, "W").replace(/^You l/, "L")}`
    : `${result} ${round}`;
}

export interface SideNumber {
  /** The big number: the score once there is one, else the projection. */
  readonly points: number | null;
  readonly under: string | null;
}

/** Both sides' numbers: scores once games have started, projections before. */
export function sideNumbers(
  lineup: LineupOut,
  stage: Stage,
): { readonly mine: SideNumber; readonly theirs: SideNumber } {
  const { live } = lineup;
  const projected = lineup.best.length > 0 && lineup.startersKnown;
  const scored = stage === "before" ? null : (live ?? null);
  const under = (points: number | null): string | null =>
    scored === null
      ? "projected"
      : stage === "final" || !projected || points === null
        ? null
        : `projected ${points.toFixed(1)}`;
  const side = (score: number | null | undefined, points: number | null): SideNumber => ({
    points: scored === null ? (projected ? points : null) : (score ?? null),
    under: under(points),
  });
  return {
    mine: side(live?.points, lineup.pointsSet),
    theirs: side(live?.opponentPoints, lineup.opponentPoints),
  };
}

/** The tag's few words. With no score known the card's big numbers are projections, so they
 * aren't called scores. */
function oldWords(known: boolean, read: string): string {
  if (read === "") return known ? "Older scores" : "Older read";
  return known ? `Scores from ${read}` : `Last read ${read}`;
}

/** Once games have begun or ended since ESPN was read: "Scores from Sun 11:22 AM", or "Last
 * read Sat 7:20 PM" when nobody had scored by then, and the whole sentence for it; `null` while
 * the scores are current. */
export function oldScores(lineup: LineupOut): { words: string; said: string } | null {
  const { live } = lineup;
  if (!live || (!live.unscored && !live.ended) || stageOf(lineup) === "final") return null;
  const read = live.asOf === null ? "" : dayAndTime(live.asOf);
  return {
    words: oldWords(live.known, read),
    said:
      `Games have ${live.unscored ? "started" : "ended"} since ESPN was read` +
      `${read === "" ? "" : ` (${read})`}, so ${live.unscored ? "their" : "their final"} scores ` +
      "aren't counted. Open the league on ESPN on your computer to see them.",
  };
}

/** An ESPN league between two reads of ESPN: the scores are our own count from the week's live
 * stats, and the page says so. The tag's few words and the whole sentence; `null` when the
 * scores are the league's own. */
export function ourCount(lineup: LineupOut): { words: string; said: string } | null {
  const since = lineup.live?.countedSince;
  if (typeof since !== "string" || stageOf(lineup) === "before") return null;
  const read = dayAndTime(since);
  return {
    words: "Our count",
    said:
      `Scores since ESPN was read (${read}) are our own count from the live stats, in your ` +
      "league's scoring. ESPN's numbers replace them the next time the league is open on " +
      "ESPN on your computer. A stat correction can make the two differ for a moment.",
  };
}
