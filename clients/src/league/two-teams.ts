/**
 * The rows of "Two teams" (issue #2278): each side's number, from the answer its own page
 * reads, and which of the two is ahead. A row stands only where both sides have a number.
 * It works out no advice. No browser globals.
 */
import type {
  OddsGameOut,
  PlayoffOdds,
  PowerRankings,
  RivalriesOut,
  StrengthsOut,
  TransactionCard,
} from "../core/api.gen";
import { percent } from "./oddsChart";
import { seasonGames } from "./season-games";
import { signed } from "./signed-wins";

/** What the page's answers hold; `null` while one is on its way or when it failed. */
export interface Answers {
  readonly card: TransactionCard | null;
  readonly power: PowerRankings | null;
  readonly strengths: StrengthsOut | null;
  readonly odds: PlayoffOdds | null;
  readonly rivalries: RivalriesOut | null;
}

export interface SideValue {
  readonly value: number;
  readonly text: string;
  /** The bar's length, 0 to 1: its share of the larger of the two. */
  readonly bar: number;
}

export type Ahead = "a" | "b" | "even" | "none";

export interface CompareRow {
  readonly label: string;
  readonly a: SideValue;
  readonly b: SideValue;
  /** "none": neither more nor less is better. */
  readonly ahead: Ahead;
}

interface Figure {
  readonly value: number;
  readonly text: string;
}

/** Which way is better. */
type Better = "more" | "less" | "neither";

/** Numbers closer than this share of the larger one are called even. */
const EVEN = 0.02;
const RECENT = 4;
/** Below this many weeks "the last four" says only what the average already does. */
const RECENT_FROM = 3;
export const POSITIONS = ["QB", "RB", "WR", "TE"] as const;

export function aheadOf(a: number, b: number, better: Better): Ahead {
  if (better === "neither") return "none";
  if (Math.abs(a - b) <= EVEN * Math.max(Math.abs(a), Math.abs(b))) return "even";
  return a > b === (better === "more") ? "a" : "b";
}

function row(
  label: string,
  better: Better,
  of: (team: number) => Figure | null,
  teams: readonly [number, number],
): CompareRow | null {
  const a = of(teams[0]);
  const b = of(teams[1]);
  if (a === null || b === null) return null;
  const most = Math.max(Math.abs(a.value), Math.abs(b.value));
  const side = (f: Figure): SideValue => ({
    ...f,
    bar: most === 0 ? 0 : Math.abs(f.value) / most,
  });
  return { label, a: side(a), b: side(b), ahead: aheadOf(a.value, b.value, better) };
}

const one = (value: number): Figure => ({ value, text: value.toFixed(1) });

/** "7-3" or "7-3-1", with the share of games won as the number compared. */
function recordOf(wins: number, losses: number, ties: number): Figure | null {
  const games = wins + losses + ties;
  if (games === 0) return null;
  const text = ties > 0 ? `${wins}-${losses}-${ties}` : `${wins}-${losses}`;
  return { value: (wins + ties / 2) / games, text };
}

const luckOf = (answers: Answers, team: number) =>
  answers.card?.luck?.teams.find((t) => t.team === team);

const pointsOf = (answers: Answers, team: number): number | undefined =>
  answers.power?.teams.find((t) => t.team === team)?.averagePoints;

function recentOf(answers: Answers, team: number): Figure | null {
  const weeks = answers.card?.regret?.teams.find((t) => t.team === team)?.weeks ?? [];
  if (weeks.length < RECENT_FROM) return null;
  const last = [...weeks].sort((a, b) => a.week - b.week).slice(-RECENT);
  return one(last.reduce((sum, week) => sum + week.actual, 0) / last.length);
}

function positionOf(answers: Answers, team: number, position: string): Figure | null {
  const found = answers.strengths?.teams
    .find((t) => t.team === team)
    ?.positions.find((p) => p.position === position);
  return found === undefined ? null : one(found.points);
}

const gamesLeft = (answers: Answers, team: number): readonly OddsGameOut[] =>
  answers.odds?.ahead.filter((game) => game.team === team) ?? [];

/** The average points a game of the teams still to be played. */
function scheduleOf(answers: Answers, team: number): Figure | null {
  const faced = gamesLeft(answers, team).map((game) => pointsOf(answers, game.opponent));
  const known = faced.filter((points) => points !== undefined);
  if (known.length === 0 || known.length < faced.length) return null;
  return one(known.reduce((sum, points) => sum + points, 0) / known.length);
}

function chanceOf(answers: Answers, team: number): Figure | null {
  const chance = answers.odds?.teams.find((t) => t.team === team)?.playoffs.at(-1);
  return chance === undefined
    ? null
    : { value: chance, text: percent(chance, answers.odds?.inSeason === false) };
}

type Spec = readonly [string, Better, (answers: Answers, team: number) => Figure | null];

const SCORING: readonly Spec[] = [
  [
    "Record",
    "more",
    (from, team) => {
      const t = luckOf(from, team);
      return t ? recordOf(t.wins, t.losses, t.ties) : null;
    },
  ],
  [
    "Points a game",
    "more",
    (from, team) => {
      const points = pointsOf(from, team);
      return points === undefined ? null : one(points);
    },
  ],
  ["Last four weeks", "more", recentOf],
  ...POSITIONS.map((position): Spec => [
    `${position} a week ahead`,
    "more",
    (from, team) => positionOf(from, team, position),
  ]),
  [
    "Against everyone",
    "more",
    (from, team) => {
      const t = luckOf(from, team);
      return t ? recordOf(t.allPlayWins, t.allPlayLosses, t.allPlayTies) : null;
    },
  ],
  [
    "Luck, in wins",
    "neither",
    (from, team) => {
      const t = luckOf(from, team);
      return t ? { value: t.luck, text: signed(t.luck) } : null;
    },
  ],
];

/** Rows about games against a set opponent: none in best ball or guillotine leagues. */
const SCHEDULE: readonly Spec[] = [
  [
    "Games left",
    "neither",
    (from, team) => {
      const left = gamesLeft(from, team).length;
      return left === 0 ? null : { value: left, text: String(left) };
    },
  ],
  ["Opponents left score", "less", scheduleOf],
];

const CHANCE: Spec = ["Playoff chance", "more", chanceOf];

export function compareRows(
  answers: Answers,
  teams: readonly [number, number],
  headToHead: boolean,
): readonly CompareRow[] {
  const specs = [...SCORING, ...(headToHead ? SCHEDULE : []), CHANCE];
  return specs.flatMap(
    ([label, better, of]) => row(label, better, (team) => of(answers, team), teams) ?? [],
  );
}

export interface Series {
  readonly winsA: number;
  readonly winsB: number;
  readonly ties: number;
}

/** The two teams' games against each other over the seasons read, `a`'s side first. */
export function seriesOf(rivalries: RivalriesOut | null, a: number, b: number): Series | null {
  const pair = rivalries?.pairs.find(
    (p) => (p.teamA === a && p.teamB === b) || (p.teamA === b && p.teamB === a),
  );
  if (pair === undefined || pair.winsA + pair.winsB + pair.ties === 0) return null;
  const flipped = pair.teamA === b;
  return {
    winsA: flipped ? pair.winsB : pair.winsA,
    winsB: flipped ? pair.winsA : pair.winsB,
    ties: pair.ties,
  };
}

/** Their newest game this season, `a`'s points first. */
export function lastMet(card: TransactionCard | null, a: number, b: number) {
  return (
    seasonGames(card?.regret)
      .get(a)
      ?.filter((game) => game.opponent === b)
      .at(-1) ?? null
  );
}

/** Every team any answer names, by number. */
export function teamsOf(answers: Answers): readonly number[] {
  const found = [
    ...(answers.card?.luck?.teams ?? []),
    ...(answers.power?.teams ?? []),
    ...(answers.strengths?.teams ?? []),
    ...(answers.odds?.teams ?? []),
  ].map((t) => t.team);
  return [...new Set(found)].sort((a, b) => a - b);
}

/** The two teams shown: those chosen where the league has them, else the person's own and
 * the first other. Never one team twice. */
export function pairOf(
  teams: readonly number[],
  mine: number | null,
  chosen: readonly [number | null, number | null],
): readonly [number, number] | null {
  const has = (team: number | null): team is number => team !== null && teams.includes(team);
  const [first, second] = chosen;
  const own = has(mine) && mine !== second ? mine : null;
  const a = has(first) ? first : (own ?? teams.find((t) => t !== second));
  const b = has(second) && second !== a ? second : teams.find((t) => t !== a);
  return a === undefined || b === undefined ? null : [a, b];
}
