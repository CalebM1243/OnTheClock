/** Who is it?: how a guess stands against the answer, the clues, the tally and the lines
 * that are shared. Nothing here touches the page. */
import type { PuzzleAnswer, PuzzlePlayer } from "../core/api.gen";
import { over, TRIES, type Games } from "./today";

export interface Squares {
  readonly position: boolean;
  readonly club: boolean;
  readonly years: boolean;
  /** The answer's best season against the guess's. */
  readonly best: "higher" | "lower" | "same";
}

export function compare(guess: PuzzlePlayer, answer: PuzzlePlayer): Squares {
  return {
    position: guess.position === answer.position,
    club: guess.clubs.some((club) => answer.clubs.includes(club)),
    years: guess.years.some((year) => answer.years.includes(year)),
    best: answer.best > guess.best ? "higher" : answer.best < guess.best ? "lower" : "same",
  };
}

/** Each square as words: color never carries it alone. */
export function words(squares: Squares): readonly (readonly [string, boolean])[] {
  return [
    [squares.position ? "Same position" : "Other position", squares.position],
    [squares.club ? "A club in common" : "No club in common", squares.club],
    [squares.years ? "Seasons overlap" : "No season overlap", squares.years],
    [
      squares.best === "same" ? "Same best season" : `Answer's best was ${squares.best}`,
      squares.best === "same",
    ],
  ];
}

const SUFFIX = /^(jr|sr|ii|iii|iv|v)\.?$/i;

export function lastInitial(name: string): string {
  const parts = name.split(/\s+/).filter((part) => part !== "" && !SUFFIX.test(part));
  return (parts[parts.length - 1]?.[0] ?? "?").toUpperCase();
}

export type Clue =
  | { readonly kind: "text"; readonly text: string }
  | { readonly kind: "seasons"; readonly seasons: PuzzleAnswer["seasons"] };

/** The clues after the first, one more for each wrong guess. */
export function clues(answer: PuzzleAnswer, wrong: number): readonly Clue[] {
  const all: readonly Clue[] = [
    { kind: "text", text: `That season was ${answer.bestYear}.` },
    { kind: "text", text: `He played it for ${answer.bestClub ?? "a club not on record"}.` },
    { kind: "seasons", seasons: answer.seasons.filter((s) => s.year !== answer.bestYear) },
    {
      kind: "text",
      text: `He was among the best 24 at his position in ${answer.top} seasons.`,
    },
    { kind: "text", text: `His last name starts with ${lastInitial(answer.name)}.` },
  ];
  return all.slice(0, Math.max(0, wrong));
}

export interface Tally {
  readonly played: number;
  readonly won: number;
  readonly streak: number;
  /** Games won on the first guess, the second and so on. */
  readonly spread: readonly number[];
}

/** Days won one after another, up to today; a day not yet finished doesn't end it. */
function streakOf(games: Games, today: number): number {
  let day = over(games[String(today)]) ? today : today - 1;
  let streak = 0;
  while (games[String(day)]?.won === true) {
    streak += 1;
    day -= 1;
  }
  return streak;
}

export function tally(games: Games, today: number): Tally {
  const done = Object.values(games).filter((game) => over(game));
  const spread = Array.from(
    { length: TRIES },
    (_, i) => done.filter((game) => game.won && game.guesses.length === i + 1).length,
  );
  return {
    played: done.length,
    won: done.filter((game) => game.won).length,
    streak: streakOf(games, today),
    spread,
  };
}

/** "14 March", from the server's "2027-03-14". */
export function dayName(date: string): string {
  return new Date(`${date}T12:00:00Z`).toLocaleDateString("en-GB", {
    day: "numeric",
    month: "long",
    timeZone: "UTC",
  });
}

const mark = (yes: boolean): string => (yes ? "🟩" : "⬛");

/** A few lines to paste, without his name. */
export function shareText(
  date: string,
  guesses: readonly PuzzlePlayer[],
  answer: PuzzlePlayer,
): string {
  const at = guesses.findIndex((guess) => guess.playerId === answer.playerId);
  const rows = guesses.map((guess) => {
    const s = compare(guess, answer);
    const best = s.best === "same" ? "🟩" : s.best === "higher" ? "🔼" : "🔽";
    return `${mark(s.position)}${mark(s.club)}${mark(s.years)}${best}`;
  });
  return [`Who is it? ${dayName(date)}: ${at < 0 ? "X" : at + 1} of ${TRIES}`, ...rows].join("\n");
}

const plain = (text: string): string =>
  text
    .normalize("NFD")
    .replace(/[^a-z0-9 ]/gi, "")
    .toLowerCase();

/** Names holding what was typed, those starting a word with it first; at most `most`. */
export function matching(
  players: readonly PuzzlePlayer[],
  typed: string,
  taken: readonly string[],
  most = 8,
): readonly PuzzlePlayer[] {
  const wanted = plain(typed).trim();
  if (wanted.length < 2) return [];
  const rank = (name: string): number => (` ${plain(name)}`.includes(` ${wanted}`) ? 0 : 1);
  return players
    .filter((p) => !taken.includes(p.playerId) && plain(p.name).includes(wanted))
    .sort((a, b) => rank(a.name) - rank(b.name) || b.best - a.best)
    .slice(0, most);
}

export function span(years: readonly number[]): string {
  const first = years[0];
  const last = years[years.length - 1];
  return first === last ? String(first) : `${first} to ${last}`;
}
