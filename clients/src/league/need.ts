/** What a side still needs to win once games are on and few are left (issue #2873). Counts
 * of the scores as they stand; nothing here is a forecast. */
import type { LineupNameOut, LineupOut, TeamScoreOut } from "../core/api.gen";
import { shortName } from "../core/short-name";

/** With more than this left on a side there is no one to name. */
export const FEW = 3;

/** A sentence in parts: words, and the players named between them. */
export type Said = readonly (string | readonly LineupNameOut[])[];

export interface Need {
  readonly said: Said;
  /** "He has scored that in 4 of 11 games this season." */
  readonly counted: string | null;
  /** The one man the sentence is about, for his face. */
  readonly one: LineupNameOut | null;
}

/** The smallest step the league's scores move in: 0.01 where any has hundredths. */
export function stepOf(scores: readonly number[]): number {
  const fine = scores.some((value) => Math.abs(value * 10 - Math.round(value * 10)) > 1e-6);
  return fine ? 0.01 : 0.1;
}

/** Under this gap the scores beside the sentence can read as level: the hundredths decide. */
const CLOSE = 0.1;

/** One decimal, as the scores beside it, rounded up so that it is always enough; two where
 * the hundredths decide. `gap` is what one side is short of the other. */
function shown(value: number, gap: number, step: number): string {
  if (step < 0.1 && gap < CLOSE - 1e-6) return value.toFixed(2);
  return (Math.ceil(value * 10 - 1e-6) / 10).toFixed(1);
}

/** What the side behind (or level) needs: the shortest step more wins. */
const over = (gap: number, step: number): string =>
  shown(Math.max(gap, 0) + step, Math.max(gap, 0), step);

const together = (side: readonly LineupNameOut[]): string => (side.length > 1 ? " together" : "");

interface Sides {
  /** My points less theirs. */
  readonly lead: number;
  readonly step: number;
  readonly mine: readonly LineupNameOut[];
  readonly theirs: readonly LineupNameOut[];
}

/** Only one side has players left. */
function oneSide({ lead, step, mine, theirs }: Sides): Said {
  const even = Math.abs(lead) < step / 2;
  if (mine.length > 0) {
    if (lead > 0 && !even) return ["You win unless you lose points."];
    return [`You need ${over(-lead, step)} from `, mine, `${together(mine)}.`];
  }
  if (lead < 0 && !even) return ["They win unless they lose points."];
  return [`They need ${over(lead, step)} from `, theirs, `${together(theirs)} to pass you.`];
}

/** Both sides have players left: what one has to make up on the other. */
function bothSides({ lead, step, mine, theirs }: Sides): Said {
  const single = mine.length === 1 && theirs.length === 1;
  if (lead <= step / 2) {
    const by = over(-lead, step);
    return single
      ? ["Your ", mine, " has to beat their ", theirs, ` by ${by}.`]
      : [`Yours need ${by} more than theirs from here.`];
  }
  const by = over(lead, step);
  return single
    ? ["Their ", theirs, " has to beat your ", mine, ` by ${by} to pass you.`]
    : [`Theirs need ${by} more than yours from here to pass you.`];
}

/** "He has scored that in …" for the one man left, when the server counted his games. */
function countedWords(one: LineupNameOut, gap: number, step: number): string | null {
  const { reached, games, scored } = one;
  if (reached === undefined || reached === null || !games) return null;
  const record = `${reached} of ${games} ${games === 1 ? "game" : "games"} this season`;
  if (!scored) return `He has scored that in ${record}.`;
  const whole = shown(scored + Math.max(gap, 0) + step, Math.max(gap, 0), step);
  return `That is a ${whole} game. He has had one in ${record}.`;
}

/** Whether games are on in a matchup of one week against one team, so that the scores say
 * who wins it: not before or after, not an old read, two weeks, guillotine or best ball. */
const oneWeek = (lineup: LineupOut): boolean => {
  const { live, survive, opponent, noOdds, bestBall } = lineup;
  if (!live?.known || live.unscored || live.ended) return false;
  return opponent !== null && noOdds === null && !survive && bestBall !== true;
};

/** A side's names, when few are left and all of them are named. */
const side = (
  names: readonly LineupNameOut[] | null | undefined,
  count: number,
): readonly LineupNameOut[] | null => {
  if (count === 0) return [];
  return count <= FEW && names?.length === count ? names : null;
};

/** Both sides' names and scores, where the matchup is one they can be said of. */
function sidesOf(lineup: LineupOut): Sides | null {
  const { live } = lineup;
  if (!oneWeek(lineup) || !live || live.opponentPoints === null) return null;
  if (live.opponentLeft === null || live.left + live.opponentLeft === 0) return null;
  const mine = side(live.leftNames, live.left);
  const theirs = side(live.opponentLeftNames, live.opponentLeft);
  if (mine === null || theirs === null) return null;
  const scored = [...mine, ...theirs].map((p) => p.scored ?? 0);
  const step = stepOf([live.points, live.opponentPoints, ...scored]);
  return { lead: live.points - live.opponentPoints, step, mine, theirs };
}

/** `open`: whether a starter's spot either side can still fill, which leaves who is left
 * unsettled; asked only of a matchup the scores could decide. */
export function needOf(lineup: LineupOut, open: (of: LineupOut) => boolean): Need | null {
  const sides = sidesOf(lineup);
  if (sides === null || open(lineup)) return null;
  const { lead, step, mine, theirs } = sides;
  const said = mine.length > 0 && theirs.length > 0 ? bothSides(sides) : oneSide(sides);
  const every = [...mine, ...theirs];
  const one = every.length === 1 ? (every[0] ?? null) : null;
  // His games are counted only where he is the one who has to do it.
  const does = one !== null && said.some((part) => typeof part !== "string");
  const counted = does ? countedWords(one, Math.abs(lead), step) : null;
  return { said, counted, one: does ? one : null };
}

/** A side with the numbers a sentence needs, at most one player of it left. */
type Counted = TeamScoreOut & { readonly points: number };

const counted = (side: TeamScoreOut): side is Counted =>
  side.points !== null && side.left !== null && side.left <= 1;

/** The same for one game on the TV, with nobody called "you"; `""` where there is nothing
 * to need. A game with no win chance lasts two weeks or counts best balls, so its scores
 * don't decide it. */
export function cardNeed(card: readonly TeamScoreOut[]): string {
  const [a, b] = card;
  if (a === undefined || b === undefined || a.chance === null) return "";
  if (!counted(a) || !counted(b)) return "";
  const gap = Math.abs(a.points - b.points);
  const step = stepOf([a.points, b.points]);
  // Level: whoever still has a player is the one to say it of.
  const first = gap < step / 2 ? Boolean(a.last) : a.points < b.points;
  const [behind, ahead] = first ? [a, b] : [b, a];
  if (!behind.last) return "";
  const mine = shortName(behind.last.name, behind.last.position);
  if (!ahead.last) return `${behind.name} need ${over(gap, step)} from ${mine}.`;
  const theirs = shortName(ahead.last.name, ahead.last.position);
  return `${mine} has to beat ${theirs} by ${over(gap, step)}.`;
}
