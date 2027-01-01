/**
 * Two players' numbers side by side, as the player view already has them for each: nothing
 * is worked out here but an average and which of two numbers is the larger. No advice.
 */
import type { PlayerView } from "../core/api.gen";
import { nowOf, satOut } from "./now-words";
import { weeksOf, type Week } from "./WeekBars";

export interface CompareRow {
  readonly label: string;
  /** The first player's number and the second's, in words; "–" where there is none. */
  readonly a: string;
  readonly b: string;
  /** Whose is the better, where both have one and they differ. */
  readonly lead: "a" | "b" | null;
}

interface Cell {
  readonly words: string;
  /** What is compared; `null` when he has none. */
  readonly size: number | null;
}

const NONE: Cell = { words: "–", size: null };

const points = (value: number | null | undefined, after = ""): Cell =>
  value === null || value === undefined
    ? NONE
    : { words: `${value.toFixed(1)}${after}`, size: Math.round(value * 10) };

/** This week: what he has once his game is on, what is expected before. */
function thisWeek(view: PlayerView): Cell {
  const { ahead } = view;
  if (ahead === null) return NONE;
  const now = nowOf(view);
  if (now !== null && !satOut(view, now) && now.points !== null)
    return points(now.points, now.final ? "" : " so far");
  if (ahead.week === view.byeWeek) return { words: "Bye", size: 0 };
  return points(ahead.weeks.find((week) => week.week === ahead.week)?.points);
}

/** The games he has finished, oldest first. */
function finished(weeks: readonly Week[]): number[] {
  return weeks
    .filter((week) => !week.ahead && week.live !== true && week.points !== null)
    .map((week) => week.points ?? 0);
}

function lastGames(view: PlayerView, count: number): Cell {
  const last = finished(weeksOf(view)).slice(-count);
  if (last.length === 0) return NONE;
  return points(last.reduce((sum, value) => sum + value, 0) / last.length);
}

function best(view: PlayerView): Cell {
  const played = finished(weeksOf(view));
  return played.length === 0 ? NONE : points(Math.max(...played));
}

function rank(view: PlayerView): Cell {
  const { season } = view;
  if (season === null) return NONE;
  const position = view.ahead?.player.position ?? view.unrated?.position ?? "No. ";
  // A lower rank is the better one.
  return { words: `${position}${season.rank}`, size: -season.rank };
}

function row(label: string, a: Cell, b: Cell): CompareRow | null {
  if (a.size === null && b.size === null) return null;
  const differ = a.size !== null && b.size !== null && a.size !== b.size;
  const lead = !differ ? null : (a.size ?? 0) > (b.size ?? 0) ? "a" : "b";
  return { label, a: a.words, b: b.words, lead };
}

/** "Week 17", "Weeks 15–17": the weeks after this one, when both views count the same. */
function laterLabel(a: PlayerView, b: PlayerView): string {
  const view = a.ahead !== null ? a : b;
  const first = (view.ahead?.week ?? 0) + 1;
  const last = first + view.restWeeks - 1;
  if (view.ahead === null || view.restWeeks < 1) return "Later weeks";
  return first === last ? `Week ${first}` : `Weeks ${first}–${last}`;
}

/** Every row either of them has a number for, in the order the view tells them. */
export function compareRows(a: PlayerView, b: PlayerView): CompareRow[] {
  const sameRank = rank(a).words.replace(/\d+$/, "") === rank(b).words.replace(/\d+$/, "");
  const rows = [
    row("This week", thisWeek(a), thisWeek(b)),
    row(laterLabel(a, b), points(a.restPoints), points(b.restPoints)),
    row("A game this season", points(a.season?.perGame), points(b.season?.perGame)),
    row("Last 4 games", lastGames(a, 4), lastGames(b, 4)),
    row("Best game", best(a), best(b)),
    // RB11 against WR11 says nothing about who is ahead.
    sameRank
      ? row("Rank this season", rank(a), rank(b))
      : row(
          "Rank this season",
          { ...rank(a), size: rank(a).size === null ? null : 0 },
          {
            ...rank(b),
            size: rank(b).size === null ? null : 0,
          },
        ),
    row(
      "Games played",
      a.season === null ? NONE : { words: String(a.season.games), size: a.season.games },
      b.season === null ? NONE : { words: String(b.season.games), size: b.season.games },
    ),
  ];
  return rows.filter((one) => one !== null);
}

export interface PairWeek {
  readonly week: number;
  readonly a: Week | undefined;
  readonly b: Week | undefined;
}

/** Their weeks paired by number, oldest first, and the most either has in one. */
export function pairWeeks(a: PlayerView, b: PlayerView): { weeks: PairWeek[]; top: number } {
  const first = new Map(weeksOf(a).map((week) => [week.week, week]));
  const second = new Map(weeksOf(b).map((week) => [week.week, week]));
  const numbers = [...new Set([...first.keys(), ...second.keys()])].sort((x, y) => x - y);
  const weeks = numbers.map((week) => ({ week, a: first.get(week), b: second.get(week) }));
  const top = Math.max(1, ...weeks.flatMap((w) => [w.a?.points ?? 0, w.b?.points ?? 0]));
  return { weeks, top };
}
