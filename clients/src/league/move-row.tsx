/**
 * What a move says, on every tab that lists it: a lineup change, a spot to fix, a pickup or
 * a defense for the week. This week, Lineup and Waivers all build their rows here, so the
 * same advice reads the same wherever it stands (issue #1390).
 */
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
import { statusWords } from "../core/injury-status";
import { Icon } from "../site/Icon";
import { isOld } from "./age";
import { about, range } from "./counted";
import { ageText } from "./load";
import { limitText } from "./news-alerts";
import { orderText } from "./order";
import { Half, PlayerRow, type RowPlayer, type RowTag } from "./PlayerRow";

const FAR_AHEAD_MS = 6 * 24 * 60 * 60 * 1000;

/** "Sun 12:00 PM" in the reader's time zone, "" when unreadable. With `now`, a time more
 * than 6 days ahead names its date too ("Sun, Sep 12, 12:00 PM"): a bare weekday that far
 * off would read as the nearer one. */
export function dayAndTime(at: string, now?: number): string {
  const when = new Date(at);
  if (Number.isNaN(when.getTime())) return "";
  const time = when.toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" });
  if (now !== undefined && when.getTime() - now > FAR_AHEAD_MS) {
    const date = when.toLocaleDateString("en-US", {
      weekday: "short",
      month: "short",
      day: "numeric",
    });
    return `${date}, ${time}`;
  }
  const day = when.toLocaleDateString("en-US", { weekday: "short" });
  return `${day} ${time}`;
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

const signed = (value: number): string =>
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
  /** What goes under the points: "win chance +1%", else "this week" or "next weeks". */
  readonly span: string | null;
  readonly tags: readonly RowTag[];
  /** The first kickoff that locks someone in it. */
  readonly before: string | null;
  /** Small lines below: who else changes spots, what comes first. */
  readonly notes: readonly string[];
}

/** A move as a row. */
export function MoveRow(props: { readonly move: Move }): JSX.Element {
  const { first, second, points, span, tags, before, notes } = props.move;
  return (
    <PlayerRow
      first={<Half {...first} />}
      second={second === null ? null : <Half {...second} out />}
      points={points}
      span={span}
      tags={tags}
      by={[
        ...notes,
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
  const { player, slot, reason } = hole;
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
export function howToAdd(addable: WaiverMove["addable"] | undefined, name: string): RowTag[] {
  return addable ? [HOW_TO_ADD[addable](name)] : [];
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
const addSide = (player: WaiverPlayer, addable: WaiverMove["addable"] | undefined): Side =>
  side(`${addable === "claim" ? "Claim" : "Add"} ${player.name}`, player, about(player));

/** How long a pickup's points hold. */
function weeksText(weeks: number | null | undefined, lastWeek: boolean): string {
  if (lastWeek) return "this week";
  if (typeof weeks !== "number") return "next weeks";
  return weeks === 1 ? "this week" : `over ${weeks} weeks`;
}

const outText = (player: WaiverPlayer): string =>
  `Your ${player.position ?? "player"} ${player.name} is ${statusWords(player.injury)?.tag === "IR" ? "on IR" : "out"}.`;

/** The hurt player a pickup stands in for, where the answer names one; "" where the row
 * already shows him leaving. */
function standsFor(move: WaiverMove, advice: WaiverAdvice): string {
  const { add, drop, toIr } = move;
  const hurt = advice.alerts.find(
    (a) =>
      (a.action === "sit" || a.action === "replace") &&
      a.replacement?.add.playerId === add.playerId,
  )?.player;
  const leaves = hurt !== undefined && [drop, toIr].some((p) => p?.playerId === hurt.playerId);
  return hurt === undefined || leaves ? "" : outText(hurt);
}

/** A move worth less than this is called a small gain (the usual floor for a move). */
const SMALL_GAIN = 6;

export function pickupMove(move: WaiverMove, advice: WaiverAdvice, now: number): Move {
  const { add, drop, toIr } = move;
  return {
    first: addSide(add, move.addable),
    second:
      drop !== null
        ? side(`Drop ${drop.name}`, drop)
        : toIr
          ? side(`Move ${toIr.name} to IR`, toIr)
          : side("Into an open spot", null),
    points: `+${move.gain.toFixed(1)} pts`,
    span: weeksText(move.weeksLeft, advice.lastWeek === true),
    tags: [
      ...bidTags(move.bid),
      ...howToAdd(move.addable, add.name),
      ...fromNextWeek(move),
      ...limitTags(move.overLimit, add),
      ...(advice.smallMoves && move.gain < SMALL_GAIN ? [{ short: "Small gain" }] : []),
      // The heading already says the numbers are old: no row need say it again.
      ...(isOld(advice.projectionsAt, now) ? [] : oldTags(add, now)),
    ],
    before: null,
    notes: [standsFor(move, advice), orderText(move)].filter(Boolean),
  };
}

/** A defense for this week alone. */
export function streamMove(stream: WaiverStream): Move {
  const { add, current, drop } = stream;
  // The defense he replaces is usually the one to drop: its points then sit beside its name.
  const same = drop !== null && current?.playerId === drop.playerId;
  const now = `${stream.currentPoints.toFixed(1)} pts`;
  return {
    first: addSide({ ...add, position: "DEF" }, stream.addable),
    second: drop === null ? null : side(`Drop ${drop.name}`, drop, same ? now : null),
    points: `${stream.addPoints.toFixed(1)} pts`,
    span: "this week",
    tags: [
      ...bidTags(stream.bid),
      ...howToAdd(stream.addable, add.name),
      ...(current === null ? [{ short: "DEF spot empty", full: "Your DEF spot is empty" }] : []),
      ...(stream.needsDrop
        ? [{ short: "Roster full", full: "Your roster is full, so drop someone to make room" }]
        : []),
    ],
    before: null,
    notes: current === null || same ? [] : [`${current.name} projects ${now}`],
  };
}
