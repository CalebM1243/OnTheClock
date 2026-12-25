/**
 * The two players of a change or a close call, fact by fact (issue #1359). Only what the
 * Lineup answer already holds: no new number, weight or advice.
 */
import type { LineupPlayerOut, LineupSwapOut } from "../core/api.gen";
import { shownPoints } from "./counted";

export interface CompareRow {
  readonly label: string;
  /** Small words under the label. */
  readonly hint?: string;
  /** One for each player shown, "" where there is nothing to say of him. */
  readonly values: readonly string[];
  /** A small note under a player's value, "" for none. */
  readonly under?: readonly string[];
}

export interface Comparison {
  readonly players: readonly LineupPlayerOut[];
  readonly rows: readonly CompareRow[];
  /** The closing words, "" when the row above the table says it all. */
  readonly verdict: string;
}

export interface CompareOptions {
  /** A swap listed as a close call rather than a change to make. */
  readonly close: boolean;
  /** A kickoff in the reader's time zone, "" when unreadable. */
  readonly time: (at: string) => string;
}

/** Close calls within this many projected points are called a toss-up. */
const TOSS_UP = 1;

const points = (value: number): string => `${value.toFixed(1)} pts`;

function final(player: LineupPlayerOut): boolean {
  return typeof player.scored === "number" && player.low === player.high;
}

function projected(player: LineupPlayerOut): string {
  if (player.unrated === true)
    return typeof player.scored === "number" ? `${points(player.scored)} scored` : "Not rated";
  if (final(player)) return `${points(player.scored ?? 0)}, final`;
  const all = points(shownPoints(player));
  return typeof player.scored === "number" ? `${points(player.scored)} so far, ${all} in all` : all;
}

/** Why the number above is lower than his projection, "" when it isn't. */
function lower(player: LineupPlayerOut): string {
  if (player.counted === undefined || player.counted === null) return "";
  const reasons = [
    ...(player.injury === null ? [] : [player.injury]),
    ...(player.rain === true ? ["rain forecast"] : []),
  ];
  const full = player.injury === null ? "if dry" : "if he plays";
  return [...reasons, `${points(player.projected)} ${full}`].join(", ");
}

/** `low` and `high`: 1 week in 10 he scores less, and 1 in 10 more. */
function range(player: LineupPlayerOut): string {
  return final(player) || player.unrated === true
    ? ""
    : `${player.low.toFixed(0)} to ${player.high.toFixed(0)} pts`;
}

function kickoff(player: LineupPlayerOut, time: CompareOptions["time"]): string {
  const at = typeof player.kickoff === "string" ? time(player.kickoff) : "";
  if (player.locked !== true) return at;
  return at === "" ? "Locked" : `${at}, locked`;
}

/** Only what the row above doesn't already say: that a close call hardly matters. */
function verdict(swap: LineupSwapOut, options: CompareOptions): string {
  if (!options.close || swap.start === null || swap.sit === null) return "";
  if (Math.abs(swap.pointsChange) > TOSS_UP) return "";
  return "This is nearly a toss-up. Go with whom you like.";
}

export function compare(swap: LineupSwapOut, options: CompareOptions): Comparison {
  const players = [swap.start, swap.sit].filter((p): p is LineupPlayerOut => p !== null);
  const rows: CompareRow[] = [
    { label: "Projected", values: players.map(projected), under: players.map(lower) },
    { label: "Usual range", hint: "8 weeks in 10", values: players.map(range) },
    { label: "Kickoff", values: players.map((p) => kickoff(p, options.time)) },
  ].filter((row) => row.values.some((value) => value !== ""));
  return { players, rows, verdict: verdict(swap, options) };
}
