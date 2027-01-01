/**
 * A practice draft in time: the count on the person's own turns, and the other teams'
 * picks shown one at a time (issue #3120). Everything here is plain values: the page
 * passes the time in, and what the server's board holds.
 *
 * The server makes every other team's pick at once, as it always did. `shown` says how
 * many of them the page has let the person see; a count is an end time, never ticks.
 */
import type { TextStore } from "../dashboard/remembered";

/** Why the time stands still. "sending": a pick is on its way, which is not said. */
export type Why = "you" | "away" | "offline" | "sending";

export interface ClockChoice {
  /** Time for a pick; null: no clock. */
  readonly seconds: number | null;
  /** The other teams' picks come one at a time, not all at once. */
  readonly oneAtATime: boolean;
}

/** One of the person's turns with the clock on. */
export interface Turn {
  readonly pickNo: number;
  readonly round: number;
  readonly seconds: number;
  /** The clock ran out, and a player was taken for them. */
  readonly out: boolean;
}

export interface Room extends ClockChoice {
  readonly draftId: string;
  /** The last pick the person has seen; every pick up to it is on the page. */
  readonly shown: number;
  /** The last pick on the server's board. */
  readonly real: number;
  /** The pick the count is for; null while there is none. */
  readonly turn: number | null;
  readonly leftMs: number;
  /** When it runs out (epoch ms); null while it stands still. */
  readonly endsAt: number | null;
  readonly paused: Why | null;
  /** The pick being made because the time ran out. */
  readonly out: number | null;
  /** The last one made so, until the person's next turn. */
  readonly taken: { readonly pickNo: number; readonly name: string } | null;
  readonly turns: readonly Turn[];
}

/** What the clock needs of the server's board. */
export interface BoardNow {
  readonly draftId: string;
  readonly real: number;
  /** The person's pick now, when it is their turn. */
  readonly yours: number | null;
  readonly teams: number;
  /** Their own picks, by number (kept players left out). */
  readonly mine: ReadonlyMap<number, string>;
  /** Picks a kept player has: nobody is waited for there. */
  readonly kept?: ReadonlySet<number>;
}

export const CLOCKS: readonly number[] = [30, 60, 90, 120];
export const NO_CLOCK: ClockChoice = { seconds: null, oneAtATime: false };
/** Seconds left at which the count changes color and says so (the live page's own). */
export const LOW_SECONDS = 10;
/** No look at the time for this long: the phone slept, or the page was held. */
export const ASLEEP_MS = 5_000;
const KEY = "ontheclock.practice.clock.v1";

/** A league's own time, when it is one to sit through: a slow draft's hours are not. */
export const usable = (seconds: number | null | undefined): number | null =>
  typeof seconds === "number" && seconds >= 10 && seconds <= 600 ? seconds : null;

/** How long a team takes over a pick: 1 to 3 seconds, the same each time it is looked at. */
export function paceMs(pickNo: number): number {
  const mixed = Math.imul(pickNo + 11, 2_654_435_761) >>> 0;
  return 1_000 + (mixed % 2_001);
}

/** The last pick to show once `shown` is: the person's own and kept players' come at once. */
function onward(shown: number, real: number, board: BoardNow): number {
  let at = shown;
  while (at < real && (board.mine.has(at + 1) || board.kept?.has(at + 1) === true)) at += 1;
  return at;
}

const start = (room: Room, turn: number, now: number, ms: number): Room => ({
  ...room,
  turn,
  leftMs: ms,
  endsAt: now + ms,
});

/** Starts the count when the person's turn is on the page and nothing holds it. */
function settled(room: Room, board: BoardNow, now: number): Room {
  if (room.seconds === null || room.paused !== null || room.shown < room.real) return room;
  if (board.yours === null) return room;
  if (room.turn === board.yours) {
    return room.endsAt === null ? { ...room, endsAt: now + room.leftMs } : room;
  }
  // Shown with the picks after it, where those are shown; else beside this turn.
  const taken = room.oneAtATime ? null : room.taken;
  return { ...start(room, board.yours, now, room.seconds * 1000), out: null, taken };
}

const stopped = { turn: null, leftMs: 0, endsAt: null } as const;

/** The time left, in milliseconds. */
export const leftOf = (room: Room, now: number): number =>
  Math.max(0, room.endsAt === null ? room.leftMs : room.endsAt - now);

/** The count as whole seconds, as a clock shows it. */
export const secondsOf = (ms: number): number => Math.ceil(ms / 1000);

/** The turn just ended by a pick, as the report counts it. */
function counted(room: Room, board: BoardNow, now: number): Room {
  const { turn, seconds } = room;
  if (turn === null || seconds === null || !board.mine.has(turn)) return room;
  const used = seconds - leftOf(room, now) / 1000;
  const out = room.out === turn;
  return {
    ...room,
    taken: out ? { pickNo: turn, name: board.mine.get(turn) ?? "" } : null,
    turns: [
      ...room.turns.filter((t) => t.pickNo !== turn),
      { pickNo: turn, round: Math.ceil(turn / board.teams), seconds: Math.round(used), out },
    ],
  };
}

/** The server's board has changed: a pick of the person's, with the others' after it, or
 * one taken back. */
export function boardCame(room: Room, board: BoardNow, now: number): Room {
  if (board.real === room.real) return settled(room, board, now);
  if (board.real < room.real) {
    // Taken back: the turn is played again, with all its time.
    const again: Room = {
      ...room,
      ...stopped,
      real: board.real,
      shown: Math.min(room.shown, board.real),
      paused: room.paused === "away" || room.paused === "offline" ? room.paused : null,
      out: null,
      taken: null,
      turns: room.turns.filter((t) => t.pickNo <= board.real),
    };
    return settled(again, board, now);
  }
  const done = counted(room, board, now);
  // Picking goes on with the draft: only a page that was left stays as it is.
  const paused = done.paused === "away" || done.paused === "offline" ? done.paused : null;
  const shown = room.oneAtATime ? onward(room.shown, board.real, board) : board.real;
  const next = { ...done, ...stopped, out: null, real: board.real, shown, paused };
  return settled(next, board, now);
}

/** The next team's pick comes on the page. */
export function showNext(room: Room, board: BoardNow, now: number): Room {
  if (room.paused !== null || room.shown >= room.real) return room;
  const shown = onward(room.shown + 1, room.real, board);
  return settled({ ...room, shown }, board, now);
}

/** "Skip to my turn": the rest at once. */
export function showAll(room: Room, board: BoardNow, now: number): Room {
  return settled({ ...room, shown: room.real, paused: null }, board, now);
}

/** Holds the time. `at`: when the time was last looked at, for a page that slept. */
export function hold(room: Room, why: Why, at: number): Room {
  if (room.paused !== null && (room.paused !== "sending" || why === "sending")) return room;
  return { ...room, paused: why, leftMs: leftOf(room, at), endsAt: null };
}

export function goOn(room: Room, board: BoardNow, now: number): Room {
  return room.paused === null ? room : settled({ ...room, paused: null, out: null }, board, now);
}

/** Someone else has the wheel ("Finish for me"): everything shown, nothing counted. */
export function letGo(room: Room): Room {
  return { ...room, ...stopped, shown: room.real, paused: null, out: null };
}

/** The time is up: the page now takes a player for the person. */
export const ranOut = (room: Room, now: number): boolean =>
  room.turn !== null && room.paused === null && room.endsAt !== null && now >= room.endsAt;

/** A look at the time. After a gap no page has while it is on the screen, the draft waits
 * with what was left before it: a phone that slept never makes a pick. */
export function look(room: Room, before: number, now: number): Room {
  const asleep = now - before > ASLEEP_MS;
  return asleep && room.paused === null ? hold(room, "away", before) : room;
}

/** Said in the report after a draft with a clock. */
export function clockReport(turns: readonly Turn[]): string | null {
  if (turns.length === 0) return null;
  const all = turns.map((t) => t.seconds);
  const average = Math.round(all.reduce((sum, n) => sum + n, 0) / all.length);
  const out = turns.filter((t) => t.out).map((t) => t.round);
  const s = (n: number): string => `${n} ${n === 1 ? "second" : "seconds"}`;
  const used = `You used ${s(average)} a pick on average, ${Math.max(...all)} at most.`;
  const times = out.length === 1 ? "once" : out.length === 2 ? "twice" : `${out.length} times`;
  const list = [out.slice(0, -1).join(", "), out.at(-1)]
    .filter((part) => part !== "")
    .join(" and ");
  return out.length === 0
    ? `${used} The clock never ran out.`
    : `${used} The clock ran out ${times}, in ${out.length === 1 ? "round" : "rounds"} ${list}.`;
}

// ---------------------------------------------------------------- kept in this browser

interface Kept extends ClockChoice {
  /** The draft it is on for, as it stood. */
  readonly room?: Room;
  /** That draft has just been started: nobody has left it yet. */
  readonly fresh?: boolean;
}

const isNumber = (v: unknown): v is number => typeof v === "number" && Number.isFinite(v);

function roomIn(v: unknown): Room | undefined {
  if (typeof v !== "object" || v === null) return undefined;
  const r = v as Record<string, unknown>;
  const fine =
    typeof r.draftId === "string" &&
    [r.shown, r.real, r.leftMs].every(isNumber) &&
    (r.seconds === null || isNumber(r.seconds)) &&
    (r.turn === null || isNumber(r.turn)) &&
    Array.isArray(r.turns);
  return fine ? (v as Room) : undefined;
}

function load(storage: TextStore): Kept {
  try {
    const v = JSON.parse(storage.getItem(KEY) ?? "null") as Record<string, unknown> | null;
    const room = roomIn(v?.room);
    return {
      seconds: usable(isNumber(v?.seconds) ? v.seconds : null),
      oneAtATime: v?.oneAtATime === true,
      ...(room === undefined ? {} : { room, fresh: v?.fresh === true }),
    };
  } catch {
    return NO_CLOCK;
  }
}

function save(storage: TextStore, kept: Kept): void {
  try {
    storage.setItem(KEY, JSON.stringify(kept));
  } catch {
    // Full or blocked storage: the draft goes on, a reload has no clock.
  }
}

export function loadClock(storage: TextStore): ClockChoice {
  const { seconds, oneAtATime } = load(storage);
  return { seconds, oneAtATime };
}

export function saveClock(storage: TextStore, choice: ClockChoice): void {
  save(storage, { ...load(storage), ...choice });
}

/** A new draft starts with the clock as chosen; its first picks are still to be shown,
 * unless it goes on from a board the person has seen. */
export function bindClock(storage: TextStore, board: BoardNow): void {
  const choice = loadClock(storage);
  if (choice.seconds === null && !choice.oneAtATime) {
    save(storage, choice);
    return;
  }
  const seen = board.mine.size > 0 || !choice.oneAtATime;
  save(storage, { ...choice, fresh: true, room: freshRoom(choice, board, seen ? board.real : 0) });
}

const freshRoom = (choice: ClockChoice, board: BoardNow, shown: number): Room => ({
  ...choice,
  ...stopped,
  draftId: board.draftId,
  shown,
  real: board.real,
  paused: null,
  out: null,
  taken: null,
  turns: [],
});

export function keepRoom(storage: TextStore, room: Room): void {
  save(storage, { ...loadClock(storage), room });
}

/** The clock of the draft on the page; null: it has none. One found with anything under
 * way was left (a reload, a closed tab), so it waits for the person. */
export function openRoom(storage: TextStore, board: BoardNow, now: number): Room | null {
  const { room, fresh } = load(storage);
  if (room === undefined || room.draftId !== board.draftId) return null;
  if (fresh === true && room.real === board.real) return settled(room, board, now);
  const over = board.yours === null && room.shown >= board.real;
  if (room.real !== board.real) {
    // The board moved on elsewhere: its picks are shown, this turn has all its time.
    const at = { ...room, ...stopped, out: null, real: board.real, shown: board.real };
    return { ...at, paused: board.yours === null ? null : "away" };
  }
  return { ...room, endsAt: null, out: null, paused: over ? null : "away" };
}
