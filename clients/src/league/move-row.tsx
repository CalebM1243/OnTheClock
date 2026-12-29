/**
 * What a move says, on every tab that lists it: a lineup change, a spot to fix, a pickup or
 * a defense for the week. This week, Lineup and Waivers all build their rows here, so the
 * same advice reads the same wherever it stands (issue #1390).
 */
import { withNames, type Named } from "../player/Tap";
import type { JSX } from "preact";

import type {
  LineupHoleOut,
  LineupOut,
  LineupPlayerOut,
  LineupSwapOut,
  WaiverAdvice,
  WaiverMove,
  WaiverPlayer,
  WaiverStream,
} from "../core/api.gen";
import { clock, weekday } from "../core/clock";
import { statusWords } from "../core/injury-status";
import { Icon } from "../site/Icon";
import { seatName } from "./cover";
import { isOld } from "./age";
import { about, asShown, range, shownPoints } from "./counted";
import { ageText } from "./load";
import { limitText } from "./news-alerts";
import { orderText } from "./order";
import { Half, PlayerRow, type RowPlayer, type RowTag } from "./PlayerRow";
import { nextWeeks } from "./weeks";
import { ONE_MORE_SPOT } from "./after-drops";

const FAR_AHEAD_MS = 6 * 24 * 60 * 60 * 1000;

/** "Sun 12:00 PM" in the reader's time zone, "" when unreadable. With `now`, a time more
 * than 6 days ahead names its date too ("Sun, Sep 12, 12:00 PM"): a bare weekday that far
 * off would read as the nearer one. */
export function dayAndTime(at: string, now?: number): string {
  const when = new Date(at);
  if (Number.isNaN(when.getTime())) return "";
  const time = clock(when);
  if (now !== undefined && when.getTime() - now > FAR_AHEAD_MS) {
    const date = when.toLocaleDateString("en-US", {
      weekday: "short",
      month: "short",
      day: "numeric",
    });
    return `${date}, ${time}`;
  }
  return `${weekday(when)} ${time}`;
}

/** The first kickoff that locks one of these players, so the change must be made by then. */
export function deadline(players: readonly (LineupPlayerOut | null)[]): string | null {
  let first: string | null = null;
  for (const at of players.map((p) => p?.kickoff)) {
    if (typeof at !== "string" || dayAndTime(at) === "") continue;
    if (first === null || Date.parse(at) < Date.parse(first)) first = at;
  }
  return first;
}

/** By when a move must be made, as every tab words it. */
export const beforeText = (at: string): string => `Before ${dayAndTime(at, Date.now())}`;

export function swapPlayers(swap: LineupSwapOut): (LineupPlayerOut | null)[] {
  return [swap.start, swap.sit, ...swap.moves.map((move) => move.player)];
}

export type Goal = "win" | "survival";

export function goalOf(lineup: LineupOut): Goal {
  return lineup.survive ? "survival" : "win";
}

/** A change in the chance to win (or survive), in percentage points: "win chance +4%".
 * Under half a point says nothing about the choice, so only the week is said (issue #1530). */
export function chanceChange(value: number, goal: Goal = "win"): string {
  const percent = value * 100;
  if (Math.abs(percent) < 0.5) return "this week";
  const digits = Math.abs(percent) < 1 ? 1 : 0;
  return `${goal} chance ${percent > 0 ? "+" : "−"}${Math.abs(percent).toFixed(digits)}%`;
}

export const signed = (value: number): string =>
  `${value >= 0 ? "+" : "−"}${Math.abs(value).toFixed(1)} pts`;

/** One player in a move, and what to do with him. */
export interface Side {
  /** Null for a spot with nobody in it. */
  readonly player: RowPlayer | null;
  /** "Start Ann", "Drop Bob". */
  readonly text: string;
  /** What stands beside his team: "13.1 pts". */
  readonly note: string | null;
  /** Why he can't stay in his spot, where no injury tag says it. The short row shows this. */
  readonly why?: string | null;
}

export interface Move {
  readonly first: Side;
  readonly second: Side | null;
  /** What it is worth ("+3.4 pts"), or null where there is nothing to gain. */
  readonly points: string | null;
  /** What goes under the points: "win chance +1%", else "this week" or "next 4 weeks". */
  readonly span: string | null;
  readonly tags: readonly RowTag[];
  /** The first kickoff that locks someone in it. */
  readonly before: string | null;
  /** Small lines below: who else changes spots, what comes first. */
  readonly notes: readonly string[];
  /** Players the notes name who have no picture in the row. */
  readonly who?: readonly Named[];
}

/** A move as a row. `alone`: the row opens a tab, so only the pictures open their players. */
export function MoveRow(props: { readonly move: Move; readonly alone?: boolean }): JSX.Element {
  const { first, second, points, span, tags, before, notes } = props.move;
  const alone = props.alone === true;
  // Where the row opens a tab it is pressed as a whole, so its words stay words.
  const who = alone ? [] : (props.move.who ?? []);
  return (
    <PlayerRow
      first={<Half {...first} alone={alone} />}
      second={second === null ? null : <Half {...second} alone={alone} out />}
      points={points}
      span={span}
      tags={tags}
      by={[
        ...notes.map((note) => withNames(note, who)),
        before !== null && (
          <span class="otl-by-when">
            <Icon name="clock" size={14} /> {beforeText(before)}
          </span>
        ),
      ]}
    />
  );
}

const side = (text: string, player: RowPlayer | null, note: string | null = null): Side => ({
  text,
  player,
  note,
});

/** A lineup player with the number the advice counts him for, and his likely scores. */
function lineupSide(verb: string, player: LineupPlayerOut, ranges: boolean): Side {
  const usual = range(player);
  return side(
    `${verb} ${player.name}`,
    player,
    [about(player, true), ...(ranges ? [usual === "final" ? usual : `usually ${usual}`] : [])].join(
      ", ",
    ),
  );
}

/** "Move Cal to FLEX", one for each player who only changes spots. */
const spots = (swap: LineupSwapOut): string[] =>
  swap.moves.map((move) => `Move ${move.player.name} to ${move.slot.replace("_", " ")}`);

/** A change to the lineup: who goes in, who comes out, what it adds, and until when. */
export function lineupMove(
  swap: LineupSwapOut,
  goal: Goal,
  /** Show each player's likely scores, and no time to make it by: it is only a comparison. */
  compare = false,
): Move {
  const sides = [
    ...(swap.start === null ? [] : [lineupSide("Start", swap.start, compare)]),
    ...(swap.sit === null ? [] : [lineupSide("Sit", swap.sit, compare)]),
  ];
  const others = spots(swap);
  const lead = side(others.join(", "), swap.moves[0]?.player ?? null);
  return {
    first: sides[0] ?? lead,
    second: sides[1] ?? null,
    points: signed(swap.pointsChange),
    span: swap.oddsChange === null ? "this week" : chanceChange(swap.oddsChange, goal),
    tags: [],
    before: compare ? null : deadline(swapPlayers(swap)),
    notes: sides.length === 0 ? [] : others,
  };
}

/** The player who can't stay in his spot. His tag says why, unless he has no injury. */
function holeSide(hole: LineupHoleOut): Side {
  const { player, reason } = hole;
  const slot = seatName(hole.slot);
  if (player === null) return side(`Fill ${slot}: the spot is empty`, null);
  const why = reason === "no game or no points projected" ? "no points projected" : reason;
  const untold = why === player.injury ? null : why;
  return { ...side(`Fix ${slot}: ${player.name}`, player, untold), why: untold };
}

/** A spot whose player won't score: the one to start there, or the bare spot when nobody
 * on the bench can. */
export function holeMove(hole: LineupHoleOut, goal: Goal): Move {
  const spot = holeSide(hole);
  if (hole.fix === null) {
    return {
      first: spot,
      second: null,
      points: null,
      span: null,
      tags: [],
      before: null,
      notes: [],
    };
  }
  return {
    ...lineupMove({ ...hole.fix, sit: null }, goal),
    second: spot,
    before: deadline([hole.player, ...swapPlayers(hole.fix)]),
  };
}

/** How the added player can be had: the tag, and the whole sentence behind it. */
const HOW_TO_ADD = {
  now: (name: string) => ({ short: "Free now", full: `Add ${name} now` }),
  claim: (name: string) => ({ short: "On waivers", full: `Claim ${name}` }),
  no: (name: string) => ({ short: "Can't add today", full: `${name} can't be added today` }),
  unknown: (name: string) => ({
    short: "Check waivers",
    full: `Check that ${name} isn't on waivers`,
  }),
} as const;

/** Whether a free player can be added at once (none from an older answer, or when it
 * wasn't worked out). */
export function howToAdd(
  addable: WaiverMove["addable"] | undefined,
  name: string,
  /** When a claim for him runs, where the server knows. */
  runs?: string | null,
): RowTag[] {
  if (!addable) return [];
  const at = addable === "claim" && typeof runs === "string" ? dayAndTime(runs, Date.now()) : "";
  if (at === "") return [HOW_TO_ADD[addable](name)];
  return [{ short: `Runs ${at}`, full: `Claim ${name}: claims run ${at}` }];
}

/** Why a move's points all come later: a claim runs later, or the game has started. */
function fromNextWeek(move: WaiverMove): RowTag[] {
  if (!move.fromNextWeek) return [];
  const short = "From next week";
  if (move.addable === "claim" || move.addable === "no") return [{ short }];
  // A bye or no projection at all: nothing has started, there is just nothing this week.
  const why =
    move.add.projected === 0
      ? `nothing expected from ${move.add.name} this week`
      : `${move.add.name}'s game has started`;
  return [{ short, full: `${short} (${why})` }];
}

/** A warning about the league's position limit, none where there is none to give. */
export function limitTags(limit: number | null | undefined, player: WaiverPlayer): RowTag[] {
  const full = limitText(limit, player);
  return full === "" ? [] : [{ short: "Position limit", full }];
}

/** Sleeper's numbers this old are from before the last week of news. */
const OLD_PROJECTION_HOURS = 7 * 24;

export const oldNumbers = (player: WaiverPlayer, now: number): boolean =>
  isOld(player.updatedAt, now, OLD_PROJECTION_HOURS);

export function oldTags(player: WaiverPlayer, now: number): RowTag[] {
  if (!oldNumbers(player, now)) return [];
  const full = `Sleeper's projection for him: ${ageText(player.updatedAt, now)}`;
  return [{ short: "Old projection", full }];
}

const bidTags = (bid: number | null): RowTag[] => (bid === null ? [] : [{ short: `Bid $${bid}` }]);

/** The player to pick up: a claim where he can only be claimed. */
const addSide = (
  player: WaiverPlayer,
  addable: WaiverMove["addable"] | undefined,
  note: string | null = null,
): Side =>
  side(
    `${addable === "claim" ? "Claim" : "Add"} ${player.name}`,
    player,
    about(asShown(player)) ?? note,
  );

const aGame = (player: WaiverPlayer): string => `${player.perGame.toFixed(1)} a game`;
const weekPoints = (player: WaiverPlayer): number => shownPoints(asShown(player));
const thisWeek = (player: WaiverPlayer): string => `${weekPoints(player).toFixed(1)} this week`;

/** The number that shows why he is worth it, for him and for the player who makes way: what
 * each scores a game, or this week where that is what sets them apart. None where neither
 * does (the gain then comes from who is hurt or off), so a row never argues against itself. */
function whyNote(
  add: WaiverPlayer,
  out: WaiverPlayer | null,
): (player: WaiverPlayer) => string | null {
  if (add.perGame > 0 && (out === null || add.perGame > out.perGame)) return aGame;
  if (out !== null && weekPoints(add) > weekPoints(out)) return thisWeek;
  return () => null;
}

/** Why he is the one to add, where his points don't say it: the spot he fills, or the
 * better player at his position who is out. "" where neither is so. */
function reason(move: WaiverMove, advice: WaiverAdvice): string {
  const { add, drop, toIr, fills } = move;
  // The answer may name the hurt player he stands in for; his own row here says it too.
  const named = advice.alerts.find((a) => a.replacement?.add.playerId === add.playerId)?.player;
  const own = named !== undefined && [drop, toIr].some((p) => p?.playerId === named.playerId);
  if (named !== undefined) return own ? "" : outText(named);
  if (drop === null || add.perGame >= drop.perGame) return "";
  if (typeof fills === "string") return `Fills your empty ${fills} spot.`;
  const [out] = advice.roster
    .filter((p) => p.position === add.position && p.perGame > add.perGame && cannotPlay(p))
    .sort((a, b) => b.perGame - a.perGame);
  return out === undefined ? "" : outText(out);
}

/** Everyone a note may name, but for those whose picture the row already has. */
function unpictured(advice: WaiverAdvice, pictured: readonly (WaiverPlayer | null)[]) {
  const shown = new Set(pictured.map((p) => p?.playerId));
  // An answer kept from an older version can lack a list.
  const all = [...(advice.roster || []), ...(advice.alerts || []).map((a) => a.player)];
  return all.filter((p) => !shown.has(p.playerId));
}

const outText = (player: WaiverPlayer): string =>
  `Your ${player.position ?? "player"} ${player.name} is ${statusWords(player.injury)?.tag === "IR" ? "on IR" : "out"}.`;

const cannotPlay = (player: WaiverPlayer): boolean =>
  ["IR", "PUP", "Out", "Suspended"].includes(statusWords(player.injury)?.tag ?? "");

/** The weeks a pickup's points count: "next weeks" from a server that doesn't say. */
function weeksText(move: WaiverMove): string {
  const weeks = move.weeks ?? move.weeksLeft;
  return typeof weeks === "number" ? nextWeeks(weeks) : "next weeks";
}

/** A move worth less than this is called a small gain (the usual floor for a move). */
export const SMALL_GAIN = 6;

export function pickupMove(move: WaiverMove, advice: WaiverAdvice, now: number): Move {
  const { add, drop, toIr } = move;
  const order = orderText(move);
  const why = whyNote(add, drop);
  return {
    first: addSide(add, move.addable, why(add)),
    second:
      drop !== null
        ? side(`Drop ${drop.name}`, drop, why(drop))
        : toIr
          ? side(`Move ${toIr.name} to IR`, toIr)
          : side(advice.overRoster ? ONE_MORE_SPOT : "Into an open spot", null),
    points: `+${move.gain.toFixed(1)} pts`,
    span: advice.lastWeek === true ? "this week" : weeksText(move),
    tags: [
      ...bidTags(move.bid),
      ...howToAdd(move.addable, add.name, move.claimRuns),
      ...fromNextWeek(move),
      ...limitTags(move.overLimit, add),
      ...(advice.smallMoves && move.gain < SMALL_GAIN ? [{ short: "Small gain" }] : []),
      // The heading already says the numbers are old: no row need say it again.
      ...(isOld(advice.projectionsAt, now) ? [] : oldTags(add, now)),
    ],
    before: null,
    notes: [reason(move, advice), order].filter((note) => note !== ""),
    who: unpictured(advice, [add, drop, toIr]),
  };
}

/** A defense for this week alone: what swapping him in adds. His total and the current
 * one's come from the betting line in default scoring, not the numbers the roster shows, so
 * the row prints only the difference and the tab's notes give both (`lineTotals`). */
export function streamMove(stream: WaiverStream): Move {
  const { add, current, drop } = stream;
  // Each total is already rounded to a tenth: the difference is the one a reader works out.
  const gain = stream.addPoints - (current === null ? 0 : stream.currentPoints);
  return {
    first: addSide({ ...add, position: "DEF" }, stream.addable),
    second: drop === null ? null : side(`Drop ${drop.name}`, drop),
    points: signed(gain),
    span: "this week",
    tags: [
      ...bidTags(stream.bid),
      ...howToAdd(stream.addable, add.name, stream.claimRuns),
      ...(current === null ? [{ short: "DEF spot empty", full: "Your DEF spot is empty" }] : []),
      ...(stream.needsDrop
        ? [{ short: "Roster full", full: "Your roster is full, so drop someone to make room" }]
        : []),
    ],
    before: null,
    notes: [],
  };
}

/** The two totals behind a defense row: "Bears 11.6 pts, Buccaneers 8.5 pts". */
export function lineTotals(stream: WaiverStream): string {
  const { add, current } = stream;
  const added = `${add.name} ${stream.addPoints.toFixed(1)} pts`;
  if (current === null) return added;
  return `${added}, ${current.name} ${stream.currentPoints.toFixed(1)} pts`;
}
