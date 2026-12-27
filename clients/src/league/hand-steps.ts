/**
 * The moves to make on ESPN or Sleeper, in an order that can be followed one by one, and what
 * the lineup read afterwards says of each (issue #2003). Nothing here asks or changes
 * anything: it reads two answers the pages already have.
 */
import type {
  LineupOut,
  LineupPlayerOut,
  LineupSwapOut,
  WaiverAdvice,
  WaiverMove,
  WaiverStream,
} from "../core/api.gen";
import { seatName, slotTakes } from "./cover";
import type { Platform } from "./load";

interface Seat {
  readonly slot: string;
  player: LineupPlayerOut | null;
}

export interface LineupStep {
  /** `null`: the seats couldn't be worked out, so it says who starts and who sits. */
  readonly slot: string | null;
  readonly player: LineupPlayerOut;
  /** Who is in that spot when this step is reached. */
  readonly out: LineupPlayerOut | null;
}

/** One line of the sheet. `claim`: nothing more to do, waivers decide. */
export interface Line {
  readonly id: string;
  readonly text: string;
  readonly note?: string | undefined;
  readonly state: "todo" | "done" | "gone" | "claim";
  /** Who the line is about, for "his game has started". */
  readonly who: string;
}

/** My seats as they are set: the server leaves them out once they are the best lineup. */
function seatsOf(lineup: LineupOut): Seat[] {
  return (lineup.setSeats ?? lineup.best).map(({ slot, player }) => ({ slot, player }));
}

/** Who sits where, to tell whether anything at all was moved. */
export function seating(lineup: LineupOut): string {
  return seatsOf(lineup)
    .map((s) => `${s.slot}:${s.player?.playerId ?? ""}`)
    .sort()
    .join();
}

interface Swap {
  readonly start: LineupPlayerOut;
  readonly sit: LineupPlayerOut | null;
  /** The spot it fills, when it fills one. */
  readonly slot: string | null;
  readonly hints: LineupSwapOut["moves"];
}

function swapsOf(lineup: LineupOut): Swap[] {
  const fixes = lineup.holes.flatMap((hole) =>
    hole.fix?.start
      ? [
          {
            start: hole.fix.start,
            sit: hole.fix.sit ?? hole.player,
            slot: hole.slot,
            fix: hole.fix,
          },
        ]
      : [],
  );
  const changes = lineup.changes.flatMap((swap) =>
    swap.start ? [{ start: swap.start, sit: swap.sit, slot: null, fix: swap }] : [],
  );
  return [...fixes, ...changes].map(({ start, sit, slot, fix }) => ({
    start,
    sit,
    slot,
    hints: fix.moves,
  }));
}

/** The spot the one sitting leaves; with nobody sitting, any empty one, the named first. */
function freed(seats: readonly Seat[], swap: Swap): number[] {
  if (swap.sit !== null) {
    const at = seats.findIndex((s) => s.player?.playerId === swap.sit?.playerId);
    if (at >= 0) return [at];
  }
  const empty = seats.flatMap((s, i) => (s.player === null ? [i] : []));
  const named = (i: number): number => (seats[i]?.slot === swap.slot ? 0 : 1);
  return empty.sort((a, b) => named(a) - named(b));
}

/** Who may move into the spot: the server's own moves first, then anyone free to. */
function movers(seats: readonly Seat[], into: Seat, swap: Swap): number[] {
  const hinted = (s: Seat): number =>
    swap.hints.some((m) => m.slot === into.slot && m.player.playerId === s.player?.playerId)
      ? 0
      : 1;
  return seats
    .map((s, i) => ({ s, i }))
    .filter(
      ({ s }) =>
        s !== into &&
        s.player !== null &&
        s.player.locked !== true &&
        slotTakes(into.slot, s.player.position),
    )
    .sort((a, b) => hinted(a.s) - hinted(b.s))
    .map(({ i }) => i);
}

/** The shortest chain of spots from the freed one to one the newcomer can take: each spot's
 * next is where its new occupant comes from. `null`: there is none. */
function chain(seats: readonly Seat[], from: number, swap: Swap): number[] | null {
  const before = new Map<number, number>();
  const queue = [from];
  for (const at of queue) {
    const seat = seats[at] as Seat;
    if (slotTakes(seat.slot, swap.start.position)) {
      const path = [at];
      for (let i = before.get(at); i !== undefined; i = before.get(i)) path.unshift(i);
      return path;
    }
    for (const next of movers(seats, seat, swap)) {
      if (next !== from && !before.has(next)) {
        before.set(next, at);
        queue.push(next);
      }
    }
  }
  return null;
}

/** The steps of one swap, each a bench player into a spot, applied to `seats`: the newcomer
 * into the far end of the chain, then each one he sent to the bench into the spot before. */
function apply(seats: Seat[], swap: Swap): LineupStep[] | null {
  for (const from of freed(seats, swap)) {
    const path = chain(seats, from, swap);
    if (path === null) continue;
    let comer: LineupPlayerOut = swap.start;
    return [...path].reverse().map((at) => {
      const seat = seats[at] as Seat;
      const step = { slot: seat.slot, player: comer, out: seat.player };
      seat.player = comer;
      comer = step.out as LineupPlayerOut;
      return step;
    });
  }
  return null;
}

/** Every swap the page lists, holes first, a swap that needs another first after it. */
export function planLineup(lineup: LineupOut): LineupStep[] {
  const seats = seatsOf(lineup);
  const pending = swapsOf(lineup);
  const steps: LineupStep[] = [];
  while (pending.length > 0) {
    let at = 0;
    let made: LineupStep[] | null = null;
    for (; at < pending.length; at += 1) {
      made = apply(seats, pending[at] as Swap);
      if (made !== null) break;
    }
    if (made === null) break;
    pending.splice(at, 1);
    steps.push(...made);
  }
  const unplaced = pending.map((s) => ({ slot: null, player: s.start, out: s.sit }));
  return [...steps, ...unplaced];
}

export function stepText(step: LineupStep, platform: Platform): string {
  if (step.slot === null) {
    return `Start ${step.player.name}${step.out ? `, sit ${step.out.name}` : ""}`;
  }
  const slot = seatName(step.slot);
  return platform === "sleeper"
    ? `Tap ${slot}, choose ${step.player.name}`
    : `Move ${step.player.name} to ${slot}`;
}

function started(player: LineupPlayerOut | null, now: number): boolean {
  if (player === null) return false;
  return player.locked === true || Date.parse(player.kickoff ?? "") <= now;
}

/** The server has nothing left to change. */
function nothingLeft(lineup: LineupOut): boolean {
  return lineup.changes.length === 0 && lineup.holes.every((hole) => hole.fix === null);
}

/** Whether the lineup now shows the step made. */
function seen(step: LineupStep, lineup: LineupOut, before: string): boolean {
  const seats = seatsOf(lineup);
  const holds = (id: string, slot: string | null): boolean =>
    seats.some((s) => s.player?.playerId === id && (slot === null || s.slot === slot));
  if (holds(step.player.playerId, step.slot)) {
    return step.slot !== null || step.out === null || !holds(step.out.playerId, null);
  }
  // Seated another way than listed, and the advice is content with it: it counts.
  return nothingLeft(lineup) && seating(lineup) !== before && holds(step.player.playerId, null);
}

/** Each step as the sheet shows it. `done` holds what was seen before, and gains what is
 * seen now: a move once seen stays ticked. */
export function lineupLines(
  steps: readonly LineupStep[],
  platform: Platform,
  now: { readonly lineup: LineupOut; readonly before: string; readonly at: number },
  done: Set<string>,
): Line[] {
  return steps.map((step) => {
    const id = `${step.slot ?? ""}:${step.player.playerId}`;
    if (seen(step, now.lineup, now.before)) done.add(id);
    const gone = !done.has(id) && (started(step.player, now.at) || started(step.out, now.at));
    return {
      id,
      text: stepText(step, platform),
      note: step.out ? `in place of ${step.out.name}` : "the spot is empty",
      state: done.has(id) ? "done" : gone ? "gone" : "todo",
      who: started(step.player, now.at) ? step.player.name : (step.out?.name ?? step.player.name),
    };
  });
}

export type Pickup = WaiverMove | WaiverStream;

export function pickupText(move: Pickup, platform: Platform): string {
  const claim = move.addable === "claim";
  const bid = move.bid === null ? "" : `, bid $${move.bid}`;
  const add = `${claim ? "Claim" : "Add"} ${move.add.name}`;
  const drop = move.drop === null ? "" : `, drop ${move.drop.name}`;
  if ("toIr" in move && move.toIr !== null && move.drop === null) {
    const where = platform === "sleeper" ? "IR" : "injured reserve";
    return `Move ${move.toIr.name} to ${where}, then ${claim ? "claim" : "add"} ${move.add.name}${bid}`;
  }
  return `${add}${drop}${bid}`;
}

/** The pickups as the sheet shows them: ticked once the team holds the player. */
export function pickupLines(
  moves: readonly Pickup[],
  platform: Platform,
  advice: WaiverAdvice,
  done: Set<string>,
): Line[] {
  return moves.map((move) => {
    const id = move.add.playerId;
    if (advice.roster.some((p) => p.playerId === id)) done.add(id);
    const state = done.has(id) ? "done" : move.addable === "claim" ? "claim" : "todo";
    return {
      id,
      text: pickupText(move, platform),
      note: state === "claim" ? "Claim: we'll know when waivers run" : undefined,
      state,
      who: move.add.name,
    };
  });
}

/** Where the check stands: not looked yet, looking, or looked for the last time. */
export type Looking = "before" | "checking" | "looked";

/** What the sheet says of the lines, "" while there is nothing to say. */
export function handWords(
  lines: readonly Line[],
  it: {
    readonly looking: Looking;
    /** The lineup or team is not as it was when the sheet opened. */
    readonly moved: boolean;
    /** The advice has something the sheet doesn't list. */
    readonly more: boolean;
    readonly platform: Platform;
    readonly what: "lineup" | "team";
  },
): string {
  const todo = lines.filter((l) => l.state === "todo");
  const gone = lines.filter((l) => l.state === "gone").map(goneWords);
  const done = lines.filter((l) => l.state === "done").length;
  const claims = lines.some((l) => l.state === "claim");
  return [...gone, mainWords(it, { todo, done, gone: gone.length, claims })]
    .filter(Boolean)
    .join(" ");
}

const goneWords = (line: Line): string => `${line.who}'s game has started, so that move is gone.`;

function mainWords(
  it: Parameters<typeof handWords>[1],
  count: {
    readonly todo: readonly Line[];
    readonly done: number;
    readonly gone: number;
    readonly claims: boolean;
  },
): string {
  const { todo, done, gone, claims } = count;
  if (todo.length === 0) {
    if (claims) return "Claim: we'll know when waivers run.";
    if (gone > 0) return "";
    return it.more
      ? "Done. There is new advice on the page."
      : `All set. Your ${it.what} matches the advice.`;
  }
  if (done > 0) return `${todo.length} left: ${todo.map((l) => l.text).join("; ")}.`;
  if (it.moved) return `Your ${it.what} changed. The new advice is on the page.`;
  if (it.platform === "espn") return it.looking === "before" ? "" : "Checked at the next read.";
  if (it.looking === "looked") return "Sleeper doesn't show a change yet.";
  return it.looking === "checking" ? `Checking your ${it.what}…` : "";
}
